package org.octolab.qcom32ims;

import android.os.Bundle;
import android.os.Handler;
import android.os.Message;
import android.telephony.TelephonyManager;
import android.telephony.ims.ImsCallProfile;
import android.telephony.ims.ImsCallSessionListener;
import android.telephony.ims.ImsReasonInfo;
import android.telephony.ims.ImsStreamMediaProfile;
import android.telephony.ims.ImsSuppServiceNotification;
import android.telephony.ims.stub.ImsCallSessionImplBase;
import java.util.Objects;
import java.util.concurrent.TimeUnit;

/**
 * Android 11 ImsCallSessionImplBase adapter wrapping a CallStateEngine.SessionHandle.
 *
 * Maps QCRIL CLIP presentation values (0..3) via CallStateEngine.SessionHandle.getNumberOir() /
 * getNameOir() -> ImsCallProfile.OIR_* (1..4) so LineageOS 18.1 ImsPhoneConnection
 * (ImsCallProfile.OIRToPresentation) resolves incoming Caller ID as PRESENTATION_ALLOWED (1).
 */
public final class Qcom32CallSession extends ImsCallSessionImplBase {
    // Grace delay for early MT remote disconnect racing with ImsManager.takeCall() ->
    // ImsCall.setListener(mImsCallListener) -> ImsPhoneCallTracker.addConnection().
    private static final long EARLY_MT_TERMINATE_GRACE_MS = 250L;

    private final CallStateEngine.SessionHandle handle;
    private final Handler mainHandler;
    private final ImsCallProfile callProfile;
    private final ImsCallProfile localCallProfile;
    private final ImsCallProfile remoteCallProfile;
    private final Object profileLock = new Object();
    private final Object listenerLock = new Object();
    private volatile ImsCallSessionListener sessionListener;
    private long listenerAttachedMonoMs = -1L;
    private boolean terminalPending;
    private boolean terminalPendingWasStartFailed;
    private ImsReasonInfo terminalPendingReason;
    private boolean terminalGraceScheduled;
    private boolean terminalDelivered;
    private volatile boolean closed;

    private static long monotonicTimeMs() {
        return TimeUnit.NANOSECONDS.toMillis(System.nanoTime());
    }

    Qcom32CallSession(
            CallStateEngine.SessionHandle handle,
            ImsCallProfile initialProfile,
            Handler mainHandler) {
        this.handle = handle;
        this.mainHandler = mainHandler;
        this.callProfile = initialProfile != null
                ? initialProfile
                : buildDefaultVoiceProfile(ImsCallProfile.SERVICE_TYPE_NORMAL, ImsCallProfile.CALL_TYPE_VOICE);
        this.callProfile.setCallExtraInt(
                ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);
        this.localCallProfile = buildDefaultVoiceProfile(
                ImsCallProfile.SERVICE_TYPE_NORMAL, ImsCallProfile.CALL_TYPE_VOICE);
        this.remoteCallProfile = buildDefaultVoiceProfile(
                ImsCallProfile.SERVICE_TYPE_NORMAL, ImsCallProfile.CALL_TYPE_VOICE);

        syncProfileMetadataFromHandle(
                handle.getAudioQuality(),
                ImsStreamMediaProfile.DIRECTION_SEND_RECEIVE);
        this.handle.setCallbacks(new CallbackBridge());
    }

    static ImsCallProfile buildDefaultVoiceProfile(int serviceType, int callType) {
        ImsStreamMediaProfile media = buildAudioMediaProfile(
                ImsStreamMediaProfile.AUDIO_QUALITY_AMR_WB,
                ImsStreamMediaProfile.DIRECTION_SEND_RECEIVE);
        ImsCallProfile p = new ImsCallProfile(serviceType, callType, new Bundle(), media);
        p.setCallExtraInt(ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);
        return p;
    }

    static ImsStreamMediaProfile buildAudioMediaProfile(int audioQuality, int audioDirection) {
        return new ImsStreamMediaProfile(
                audioQuality,
                audioDirection,
                ImsStreamMediaProfile.VIDEO_QUALITY_NONE,
                ImsStreamMediaProfile.DIRECTION_INVALID,
                ImsStreamMediaProfile.RTT_MODE_DISABLED);
    }

    private void syncProfileMetadataFromHandle(int audioQuality, int audioDirection) {
        synchronized (profileLock) {
            if (handle.isIncoming() || handle.hasDriverMetadata()) {
                String num = handle.getPeerNumber() != null ? handle.getPeerNumber() : "";
                int numOir = handle.getNumberOir();
                String cna = handle.getPeerName() != null ? handle.getPeerName() : "";
                int nameOir = handle.getNameOir();

                if (!num.isEmpty()) {
                    callProfile.setCallExtra(ImsCallProfile.EXTRA_OI, num);
                    remoteCallProfile.setCallExtra(ImsCallProfile.EXTRA_OI, num);
                }
                callProfile.setCallExtraInt(ImsCallProfile.EXTRA_OIR, numOir);
                remoteCallProfile.setCallExtraInt(ImsCallProfile.EXTRA_OIR, numOir);

                callProfile.setCallExtra(ImsCallProfile.EXTRA_CNA, cna);
                remoteCallProfile.setCallExtra(ImsCallProfile.EXTRA_CNA, cna);
                callProfile.setCallExtraInt(ImsCallProfile.EXTRA_CNAP, nameOir);
                remoteCallProfile.setCallExtraInt(ImsCallProfile.EXTRA_CNAP, nameOir);
            }

            callProfile.setCallExtraInt(
                    ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);
            localCallProfile.setCallExtraInt(
                    ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);
            remoteCallProfile.setCallExtraInt(
                    ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);

            ImsStreamMediaProfile media = buildAudioMediaProfile(audioQuality, audioDirection);
            if (callProfile.getMediaProfile() != null) {
                callProfile.getMediaProfile().copyFrom(media);
            }
            if (localCallProfile.getMediaProfile() != null) {
                localCallProfile.getMediaProfile().copyFrom(media);
            }
            if (remoteCallProfile.getMediaProfile() != null) {
                remoteCallProfile.getMediaProfile().copyFrom(media);
            }
        }
    }

    private void dispatchTerminalToListener(boolean startFailed, ImsReasonInfo reason) {
        final ImsCallSessionListener target;
        final long deferMs;
        synchronized (listenerLock) {
            if (closed || terminalDelivered) {
                return;
            }
            ImsCallSessionListener l = sessionListener;
            if (l == null) {
                terminalPending = true;
                terminalPendingWasStartFailed = startFailed;
                terminalPendingReason = reason;
                return;
            }
            if (handle.isIncoming() && !handle.isLocallyEnded() && listenerAttachedMonoMs >= 0L) {
                long elapsed = monotonicTimeMs() - listenerAttachedMonoMs;
                if (elapsed < EARLY_MT_TERMINATE_GRACE_MS) {
                    terminalPending = true;
                    terminalPendingWasStartFailed = startFailed;
                    terminalPendingReason = reason;
                    if (!terminalGraceScheduled) {
                        terminalGraceScheduled = true;
                        deferMs = Math.max(1L, EARLY_MT_TERMINATE_GRACE_MS - elapsed);
                    } else {
                        deferMs = 0L;
                    }
                    target = null;
                } else {
                    deferMs = 0L;
                    terminalDelivered = true;
                    terminalPending = false;
                    terminalGraceScheduled = false;
                    target = l;
                }
            } else {
                deferMs = 0L;
                terminalDelivered = true;
                terminalPending = false;
                terminalGraceScheduled = false;
                target = l;
            }
        }
        if (target == null) {
            if (deferMs > 0L) {
                mainHandler.postDelayed(() -> dispatchPendingTerminalAfterGrace(), deferMs);
            }
            return;
        }
        deliverTerminalSafely(target, startFailed, reason);
    }

    private void dispatchPendingTerminalAfterGrace() {
        final ImsCallSessionListener target;
        final boolean startFailed;
        final ImsReasonInfo reason;
        synchronized (listenerLock) {
            terminalGraceScheduled = false;
            if (closed || terminalDelivered || !terminalPending) {
                return;
            }
            ImsCallSessionListener l = sessionListener;
            if (l == null) {
                return;
            }
            terminalDelivered = true;
            terminalPending = false;
            target = l;
            startFailed = terminalPendingWasStartFailed;
            reason = terminalPendingReason;
        }
        if (reason != null) {
            deliverTerminalSafely(target, startFailed, reason);
        }
    }

    private static void deliverTerminalSafely(
            ImsCallSessionListener target, boolean startFailed, ImsReasonInfo reason) {
        try {
            if (startFailed) {
                target.callSessionInitiatedFailed(reason);
            } else {
                target.callSessionTerminated(reason);
            }
        } catch (Exception ignored) { }
    }

    @Override
    public void setListener(ImsCallSessionListener listener) {
        final boolean scheduleReplay;
        final long replayDelayMs;
        synchronized (listenerLock) {
            this.sessionListener = listener;
            if (listener != null && listenerAttachedMonoMs < 0L) {
                listenerAttachedMonoMs = monotonicTimeMs();
            }
            if (!closed && listener != null && terminalPending && !terminalDelivered && !terminalGraceScheduled) {
                terminalGraceScheduled = true;
                scheduleReplay = true;
                replayDelayMs = (handle.isIncoming() && !handle.isLocallyEnded())
                        ? EARLY_MT_TERMINATE_GRACE_MS
                        : 0L;
            } else {
                scheduleReplay = false;
                replayDelayMs = 0L;
            }
        }
        if (scheduleReplay) {
            if (replayDelayMs > 0L) {
                mainHandler.postDelayed(this::dispatchPendingTerminalAfterGrace, replayDelayMs);
            } else {
                mainHandler.post(this::dispatchPendingTerminalAfterGrace);
            }
        }
    }

    @Override
    public void close() {
        synchronized (listenerLock) {
            closed = true;
            sessionListener = null;
            terminalPending = false;
            terminalPendingReason = null;
            terminalGraceScheduled = false;
        }
        handle.close();
    }

    @Override
    public String getCallId() {
        return handle.getCallId();
    }

    private static ImsCallProfile copyProfileLocked(ImsCallProfile src) {
        ImsStreamMediaProfile srcMedia = src.getMediaProfile();
        ImsStreamMediaProfile mediaCopy = srcMedia != null
                ? buildAudioMediaProfile(srcMedia.getAudioQuality(), srcMedia.getAudioDirection())
                : buildAudioMediaProfile(
                        ImsStreamMediaProfile.AUDIO_QUALITY_AMR_WB,
                        ImsStreamMediaProfile.DIRECTION_SEND_RECEIVE);
        Bundle srcExtras = src.getCallExtras();
        Bundle extrasCopy = srcExtras != null ? new Bundle(srcExtras) : new Bundle();
        ImsCallProfile copy = new ImsCallProfile(src.getServiceType(), src.getCallType(), extrasCopy, mediaCopy);
        copy.setCallRestrictCause(src.getRestrictCause());
        return copy;
    }

    @Override
    public ImsCallProfile getCallProfile() {
        synchronized (profileLock) {
            return copyProfileLocked(callProfile);
        }
    }

    @Override
    public ImsCallProfile getLocalCallProfile() {
        synchronized (profileLock) {
            return copyProfileLocked(localCallProfile);
        }
    }

    @Override
    public ImsCallProfile getRemoteCallProfile() {
        synchronized (profileLock) {
            return copyProfileLocked(remoteCallProfile);
        }
    }

    @Override
    public String getProperty(String name) {
        if (name == null) return null;
        synchronized (profileLock) {
            return callProfile.getCallExtra(name);
        }
    }

    @Override
    public int getState() {
        return handle.getSessionState();
    }

    @Override
    public boolean isInCall() {
        return handle.isInCall();
    }

    @Override
    public boolean isMultiparty() {
        return handle.isMultiparty();
    }

    @Override
    public void start(String callee, ImsCallProfile profile) {
        int serviceType;
        int oir;
        int domain;
        synchronized (profileLock) {
            if (profile != null) {
                callProfile.updateCallType(profile);
                callProfile.updateCallExtras(profile);
                if (profile.getMediaProfile() != null && callProfile.getMediaProfile() != null) {
                    callProfile.getMediaProfile().copyFrom(profile.getMediaProfile());
                }
            }
            callProfile.setCallExtraInt(
                    ImsCallProfile.EXTRA_CALL_NETWORK_TYPE, TelephonyManager.NETWORK_TYPE_LTE);
            serviceType = profile != null ? profile.getServiceType() : callProfile.getServiceType();
            oir = callProfile.getCallExtraInt(ImsCallProfile.EXTRA_OIR, ImsCallProfile.OIR_DEFAULT);
            domain = callProfile.getCallExtraInt("call_domain", RilImsWire.IMS_CALL_DOMAIN_PS);
        }
        if (serviceType == ImsCallProfile.SERVICE_TYPE_EMERGENCY) {
            // Defense-in-depth: never attempt unsupported eIMS dialing; instruct framework to CSFB immediately.
            ImsReasonInfo csRetry = new ImsReasonInfo(
                    ImsReasonInfo.CODE_LOCAL_CALL_CS_RETRY_REQUIRED, 0, "emergency_csfb_required");
            mainHandler.post(() -> dispatchTerminalToListener(true, csRetry));
            return;
        }
        int clir = 0;
        if (oir == ImsCallProfile.OIR_PRESENTATION_RESTRICTED) {
            clir = 1;
        } else if (oir == ImsCallProfile.OIR_PRESENTATION_NOT_RESTRICTED) {
            clir = 2;
        }
        handle.startOutgoing(callee, clir, domain);
    }

    @Override
    public void accept(int callType, ImsStreamMediaProfile profile) {
        synchronized (profileLock) {
            if (profile != null && callProfile.getMediaProfile() != null) {
                callProfile.getMediaProfile().copyFrom(profile);
            }
        }
        handle.acceptIncoming();
    }

    @Override
    public void reject(int reason) {
        handle.rejectIncoming(reason);
    }

    @Override
    public void terminate(int reason) {
        handle.terminate(reason);
    }

    @Override
    public void hold(ImsStreamMediaProfile profile) {
        handle.hold();
    }

    @Override
    public void resume(ImsStreamMediaProfile profile) {
        handle.resume();
    }

    @Override
    public void merge() {
        mainHandler.post(() -> {
            ImsCallSessionListener l = activeListenerOrNull();
            if (l != null) {
                try {
                    l.callSessionMergeFailed(new ImsReasonInfo(
                            ImsReasonInfo.CODE_LOCAL_INTERNAL_ERROR, 0, "conference_merge_unsupported"));
                } catch (Exception ignored) { }
            }
        });
    }

    @Override
    public void update(int callType, ImsStreamMediaProfile profile) {
        mainHandler.post(() -> {
            ImsCallSessionListener l = activeListenerOrNull();
            if (l != null) {
                try {
                    l.callSessionUpdateFailed(new ImsReasonInfo(
                            ImsReasonInfo.CODE_LOCAL_INTERNAL_ERROR, 0, "call_modify_unsupported"));
                } catch (Exception ignored) { }
            }
        });
    }

    @Override
    public void extendToConference(String[] participants) {
        mainHandler.post(() -> {
            ImsCallSessionListener l = activeListenerOrNull();
            if (l != null) {
                try {
                    l.callSessionConferenceExtendFailed(new ImsReasonInfo(
                            ImsReasonInfo.CODE_LOCAL_INTERNAL_ERROR, 0, "conference_extend_unsupported"));
                } catch (Exception ignored) { }
            }
        });
    }

    @Override
    public void inviteParticipants(String[] participants) {
        mainHandler.post(() -> {
            ImsCallSessionListener l = activeListenerOrNull();
            if (l != null) {
                try {
                    l.callSessionInviteParticipantsRequestFailed(new ImsReasonInfo(
                            ImsReasonInfo.CODE_LOCAL_INTERNAL_ERROR, 0, "conference_invite_unsupported"));
                } catch (Exception ignored) { }
            }
        });
    }

    @Override
    public void removeParticipants(String[] participants) {
        mainHandler.post(() -> {
            ImsCallSessionListener l = activeListenerOrNull();
            if (l != null) {
                try {
                    l.callSessionRemoveParticipantsRequestFailed(new ImsReasonInfo(
                            ImsReasonInfo.CODE_LOCAL_INTERNAL_ERROR, 0, "conference_remove_unsupported"));
                } catch (Exception ignored) { }
            }
        });
    }

    @Override
    public void sendDtmf(char c, Message result) {
        handle.sendDtmf(c, () -> completeDtmfMessage(result));
    }

    @Override
    public void startDtmf(char c) {
        handle.startDtmf(c);
    }

    @Override
    public void stopDtmf() {
        handle.stopDtmf();
    }

    private static void completeDtmfMessage(Message result) {
        if (result == null) return;
        try {
            if (result.replyTo != null) {
                Message reply = Message.obtain();
                reply.what = result.what;
                reply.arg1 = result.arg1;
                reply.arg2 = result.arg2;
                result.replyTo.send(reply);
            } else if (result.getTarget() != null) {
                result.sendToTarget();
            }
        } catch (Exception ignored) { }
    }

    private ImsCallSessionListener activeListenerOrNull() {
        synchronized (listenerLock) {
            if (closed || terminalDelivered || terminalPending) return null;
            return sessionListener;
        }
    }

    private final class CallbackBridge implements CallStateEngine.SessionCallbacks {
        @Override
        public void onCallProfileUpdated(
                String number,
                int numberPresentation,
                String name,
                int namePresentation,
                int audioQuality,
                int audioDirection,
                boolean isMultiparty) {
            mainHandler.post(() -> {
                if (closed) return;
                boolean callerIdChanged;
                boolean qualityChanged;
                ImsCallProfile snapshot = null;
                synchronized (profileLock) {
                    String prevOi = callProfile.getCallExtra(ImsCallProfile.EXTRA_OI);
                    int prevOir = callProfile.getCallExtraInt(ImsCallProfile.EXTRA_OIR, -1);
                    String prevCna = callProfile.getCallExtra(ImsCallProfile.EXTRA_CNA);
                    int prevCnap = callProfile.getCallExtraInt(ImsCallProfile.EXTRA_CNAP, -1);
                    int prevQuality = callProfile.getMediaProfile() != null
                            ? callProfile.getMediaProfile().getAudioQuality()
                            : -1;

                    syncProfileMetadataFromHandle(audioQuality, audioDirection);

                    String newOi = callProfile.getCallExtra(ImsCallProfile.EXTRA_OI);
                    int newOir = callProfile.getCallExtraInt(ImsCallProfile.EXTRA_OIR, -1);
                    String newCna = callProfile.getCallExtra(ImsCallProfile.EXTRA_CNA);
                    int newCnap = callProfile.getCallExtraInt(ImsCallProfile.EXTRA_CNAP, -1);

                    callerIdChanged = !Objects.equals(prevOi, newOi)
                            || prevOir != newOir
                            || !Objects.equals(prevCna, newCna)
                            || prevCnap != newCnap;
                    qualityChanged = (prevQuality != audioQuality);
                    snapshot = copyProfileLocked(callProfile);
                }

                int st = handle.getSessionState();
                boolean liveState = (st == CallStateEngine.SESSION_STATE_INITIATED
                        || st == CallStateEngine.SESSION_STATE_NEGOTIATING
                        || st == CallStateEngine.SESSION_STATE_ESTABLISHING
                        || st == CallStateEngine.SESSION_STATE_ESTABLISHED);

                if (liveState && (callerIdChanged || (st == CallStateEngine.SESSION_STATE_ESTABLISHED && qualityChanged))) {
                    ImsCallSessionListener l = activeListenerOrNull();
                    if (l != null) {
                        try {
                            l.callSessionUpdated(snapshot);
                        } catch (Exception ignored) { }
                    }
                }
            });
        }

        @Override
        public void onProgressing(int audioQuality, int audioDirection) {
            mainHandler.post(() -> {
                if (closed) return;
                syncProfileMetadataFromHandle(audioQuality, audioDirection);
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionProgressing(buildAudioMediaProfile(audioQuality, audioDirection));
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onInitiated(int audioQuality) {
            mainHandler.post(() -> {
                if (closed) return;
                syncProfileMetadataFromHandle(audioQuality, ImsStreamMediaProfile.DIRECTION_SEND_RECEIVE);
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionInitiated(getCallProfile());
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onInitiatedFailed(int imsReasonCode, int vendorExtraCode, String message) {
            ImsReasonInfo reason = new ImsReasonInfo(imsReasonCode, vendorExtraCode, message);
            mainHandler.post(() -> dispatchTerminalToListener(true, reason));
        }

        @Override
        public void onTerminated(int imsReasonCode, int vendorExtraCode, String message) {
            ImsReasonInfo reason = new ImsReasonInfo(imsReasonCode, vendorExtraCode, message);
            mainHandler.post(() -> dispatchTerminalToListener(false, reason));
        }

        @Override
        public void onHeld() {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionHeld(getCallProfile());
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onHoldFailed(int imsReasonCode, int vendorExtraCode, String message) {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionHoldFailed(new ImsReasonInfo(imsReasonCode, vendorExtraCode, message));
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onHoldReceived() {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionHoldReceived(getCallProfile());
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onResumed() {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionResumed(getCallProfile());
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onResumeFailed(int imsReasonCode, int vendorExtraCode, String message) {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionResumeFailed(new ImsReasonInfo(imsReasonCode, vendorExtraCode, message));
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onResumeReceived() {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionResumeReceived(getCallProfile());
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onMultipartyStateChanged(boolean isMultiparty) {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null) {
                    try {
                        l.callSessionMultipartyStateChanged(isMultiparty);
                    } catch (Exception ignored) { }
                }
            });
        }

        @Override
        public void onSuppServiceReceived(RilImsWire.SuppSvcInfo info) {
            mainHandler.post(() -> {
                ImsCallSessionListener l = activeListenerOrNull();
                if (l != null && info != null) {
                    String[] hist = (info.historyInfo == null || info.historyInfo.isEmpty())
                            ? new String[0]
                            : new String[] { info.historyInfo };
                    try {
                        l.callSessionSuppServiceReceived(new ImsSuppServiceNotification(
                                info.notificationType,
                                info.code,
                                info.index,
                                info.type,
                                info.number,
                                hist));
                    } catch (Exception ignored) { }
                }
            });
        }
    }
}
