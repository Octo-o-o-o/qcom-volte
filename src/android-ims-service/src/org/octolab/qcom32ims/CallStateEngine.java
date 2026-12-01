package org.octolab.qcom32ims;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Pure-Java call-session & MMTEL routing state machine bridging QCRIL imsIF DriverCall
 * events to Android 11 ImsCallSessionImplBase / MmTelFeature semantics.
 *
 * Verified against stock Passport org.codeaurora.ims.ImsCallSessionImpl,
 * org.codeaurora.ims.ImsSenderRxr, org.codeaurora.ims.ImsServiceClassTracker,
 * and LineageOS 18.1 com.android.ims.ImsCall / ImsPhoneConnection.
 */
public final class CallStateEngine {

    // Mirrors ImsCallSessionImplBase.State constants without importing android.*
    public static final int SESSION_STATE_INVALID = -1;
    public static final int SESSION_STATE_IDLE = 0;
    public static final int SESSION_STATE_INITIATED = 1;
    public static final int SESSION_STATE_NEGOTIATING = 2;
    public static final int SESSION_STATE_ESTABLISHING = 3;
    public static final int SESSION_STATE_ESTABLISHED = 4;
    public static final int SESSION_STATE_RENEGOTIATING = 5;
    public static final int SESSION_STATE_REESTABLISHING = 6;
    public static final int SESSION_STATE_TERMINATING = 7;
    public static final int SESSION_STATE_TERMINATED = 8;

    // Mirrors MmTelFeature.PROCESS_CALL_IMS / PROCESS_CALL_CSFB
    public static final int PROCESS_CALL_IMS = 0;
    public static final int PROCESS_CALL_CSFB = 1;

    private static final Set<String> KNOWN_EMERGENCY_NUMBERS = new HashSet<>(Arrays.asList(
            "110", "112", "119", "120", "122", "911", "999", "000", "08", "118"
    ));

    public interface SessionCallbacks {
        void onCallProfileUpdated(
                String number,
                int numberPresentation,
                String name,
                int namePresentation,
                int audioQuality,
                int audioDirection,
                boolean isMultiparty);
        void onProgressing(int audioQuality, int audioDirection);
        void onInitiated(int audioQuality); // Maps to ImsCallSessionListener.callSessionInitiated (= callSessionStarted)
        void onInitiatedFailed(int imsReasonCode, int vendorExtraCode, String message);
        void onTerminated(int imsReasonCode, int vendorExtraCode, String message);
        void onHeld();
        void onHoldFailed(int imsReasonCode, int vendorExtraCode, String message);
        void onHoldReceived();
        void onResumed();
        void onResumeFailed(int imsReasonCode, int vendorExtraCode, String message);
        void onResumeReceived();
        void onMultipartyStateChanged(boolean isMultiparty);
        void onSuppServiceReceived(RilImsWire.SuppSvcInfo info);
    }

    public interface IncomingCallSink {
        void onIncomingCallCreated(SessionHandle handle, boolean isCallWaiting);
    }

    public final class SessionHandle {
        private final String initialId;
        private volatile long startedAtMonoMs;
        private volatile long terminatingAtMonoMs;
        private volatile long rejectedAtMonoMs;
        private volatile boolean hangupRetrySent;
        private volatile int callIndex; // 0 while pending QMI_VOICE allocation, 1..255 once bound
        private volatile int sessionState = SESSION_STATE_IDLE;
        private volatile Integer lastDriverState;
        private volatile boolean isMt;
        private volatile boolean isMpty;
        private volatile boolean driverMetadataApplied;
        private volatile int audioQuality = RilImsWire.AUDIO_QUALITY_AMR_WB;
        private volatile boolean playLocalRingback;
        private volatile boolean locallyTerminating;
        private volatile boolean locallyRejected;
        private volatile boolean cancelPendingOnBind;
        private volatile boolean pendingHoldRequest;
        private volatile boolean pendingResumeRequest;
        private volatile boolean frameworkStartSignaled;
        private volatile int rejectVendorCause = RilImsWire.CALL_FAIL_USER_REJECT;
        private volatile boolean terminalNotified;
        private int terminalImsReason;
        private int terminalVendorExtra;
        private String terminalMessage = "";
        private boolean terminalWasStartFailed;
        private volatile String peerNumber = "";
        private volatile int numberPresentation = RilImsWire.RIL_CLIP_ALLOWED;
        private volatile String peerName = "";
        private volatile int namePresentation = RilImsWire.RIL_CLIP_ALLOWED;
        private volatile SessionCallbacks callbacks;

        private SessionHandle(String initialId, boolean isMt) {
            this.initialId = initialId;
            this.isMt = isMt;
        }

        public void setCallbacks(SessionCallbacks callbacks) {
            boolean replayTerminal = false;
            boolean wasStartFailed = false;
            int reason = 0;
            int extra = 0;
            String msg = "";
            synchronized (this) {
                this.callbacks = callbacks;
                if (callbacks != null && this.terminalNotified) {
                    replayTerminal = true;
                    wasStartFailed = this.terminalWasStartFailed;
                    reason = this.terminalImsReason;
                    extra = this.terminalVendorExtra;
                    msg = this.terminalMessage;
                }
            }
            if (replayTerminal) {
                if (wasStartFailed) {
                    callbacks.onInitiatedFailed(reason, extra, msg);
                } else {
                    callbacks.onTerminated(reason, extra, msg);
                }
            }
        }

        public boolean isTerminatedOrInvalid() {
            int st = sessionState;
            return terminalNotified || st == SESSION_STATE_TERMINATED || st == SESSION_STATE_INVALID;
        }

        public boolean isLocallyEnded() {
            return locallyRejected || locallyTerminating;
        }

        public String getCallId() {
            int idx = callIndex;
            return idx > 0 ? Integer.toString(idx) : initialId;
        }

        public int getCallIndex() {
            return callIndex;
        }

        public int getSessionState() {
            return sessionState;
        }

        public boolean isIncoming() {
            return isMt;
        }

        public boolean hasDriverMetadata() {
            return driverMetadataApplied;
        }

        public boolean isInCall() {
            Integer ds = lastDriverState;
            if (ds == null || sessionState == SESSION_STATE_TERMINATED || sessionState == SESSION_STATE_INVALID) {
                return false;
            }
            return ds != RilImsWire.CALL_STATE_END;
        }

        public boolean isMultiparty() {
            return isMpty;
        }

        public String getPeerNumber() {
            return peerNumber;
        }

        public int getNumberPresentation() {
            return numberPresentation;
        }

        public int getNumberOir() {
            return RilImsWire.clipToOir(numberPresentation, peerNumber, true);
        }

        public String getPeerName() {
            return peerName;
        }

        public int getNamePresentation() {
            return namePresentation;
        }

        public int getNameOir() {
            return RilImsWire.clipToOir(namePresentation, peerName, false);
        }

        public int getAudioQuality() {
            return audioQuality;
        }

        public void startOutgoing(String rawCallee, int clirMode, int callDomain) {
            if (sessionState != SESSION_STATE_IDLE || isTerminatedOrInvalid()) return;
            String normalized = RilImsWire.normalizeDialAddress(rawCallee);
            if (normalized.isEmpty()) {
                notifyStartFailedOnce(this, RilImsWire.IMS_REASON_LOCAL_ILLEGAL_ARGUMENT, 0, "empty_callee");
                return;
            }
            this.peerNumber = normalized;
            this.startedAtMonoMs = monotonicTimeMs();
            this.sessionState = SESSION_STATE_INITIATED;
            synchronized (lock) {
                if (!pendingMoSessions.contains(this)) {
                    pendingMoSessions.add(this);
                }
            }
            rilClient.sendDial(normalized, clirMode, callDomain, resp -> {
                if (resp.error != 0) {
                    handleDialCommandFailure(this, resp.error);
                }
            });
        }

        public void acceptIncoming() {
            if (isTerminatedOrInvalid() || locallyRejected || locallyTerminating) return;
            sessionState = SESSION_STATE_ESTABLISHING;
            rilClient.sendAnswer(resp -> {
                if (resp.error != 0) {
                    terminateSessionWithFailCauseLookup(this, resp.error, false);
                }
            });
        }

        public void rejectIncoming(int imsReason) {
            if (isTerminatedOrInvalid() || locallyRejected) return;
            long nowMono = monotonicTimeMs();
            locallyRejected = true;
            locallyTerminating = true;
            if (terminatingAtMonoMs == 0L) {
                terminatingAtMonoMs = nowMono;
            }
            rejectedAtMonoMs = nowMono;
            sessionState = SESSION_STATE_TERMINATING;
            int idx = callIndex;
            int vendorReject = mapRejectReasonToVendorCause(imsReason);
            this.rejectVendorCause = vendorReject;
            if (idx > 0) {
                synchronized (lock) {
                    rejectedCallIndices.put(idx, this);
                }
                rilClient.sendHangup(idx, true, vendorReject, resp -> {
                    if (resp.error != 0) {
                        synchronized (lock) {
                            rejectedCallIndices.remove(idx, this);
                        }
                    }
                    notifyRejectComplete(this);
                });
            } else {
                notifyRejectComplete(this);
            }
        }

        public void terminate(int imsReason) {
            if (isTerminatedOrInvalid() || locallyRejected || locallyTerminating) return;
            long nowMono = monotonicTimeMs();
            int prevState = sessionState;
            locallyTerminating = true;
            if (terminatingAtMonoMs == 0L) {
                terminatingAtMonoMs = nowMono;
            }
            sessionState = SESSION_STATE_TERMINATING;
            int idx = callIndex;
            if (idx > 0) {
                rilClient.sendHangup(idx, false, 0, resp -> {
                    // Normal path: immediate requestCallSync() after HANGUP observes END or call removal.
                    // If HANGUP failed and the session is no longer live on the backend, ensure cleanup.
                    if (resp.error != 0 && !rilClient.isConnected()) {
                        notifyTerminalForCurrentPhase(
                                this, RilImsWire.IMS_REASON_USER_TERMINATED, resp.error, "hangup_disconnected");
                    }
                });
            } else if (prevState == SESSION_STATE_IDLE) {
                // Session was never started via startOutgoing(); never emit REQ_8 onto unrelated active calls.
                synchronized (lock) {
                    pendingMoSessions.remove(this);
                }
                notifyStartFailedOnce(
                        this, RilImsWire.IMS_REASON_USER_TERMINATED, 0, "terminated_before_start");
            } else {
                cancelPendingOnBind = true;
                recentCancelledMoMonoMs = nowMono;
                rilClient.sendHangupForegroundResumeBackground(resp -> {
                    synchronized (lock) {
                        pendingMoSessions.remove(this);
                    }
                    notifyTerminalForCurrentPhase(
                            this, RilImsWire.IMS_REASON_USER_TERMINATED, 0, "cancelled_before_bind");
                });
            }
        }

        public void hold() {
            int idx = callIndex;
            if (idx <= 0 || isTerminatedOrInvalid() || sessionState != SESSION_STATE_ESTABLISHED) {
                SessionCallbacks cb = callbacks;
                if (cb != null && !isTerminatedOrInvalid()) {
                    cb.onHoldFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, 0, "not_established");
                }
                return;
            }
            Integer ds = lastDriverState;
            if (ds != null && ds == RilImsWire.CALL_STATE_HOLDING) {
                SessionCallbacks cb = callbacks;
                if (cb != null) {
                    cb.onHeld();
                }
                return;
            }
            pendingHoldRequest = true;
            pendingResumeRequest = false;
            rilClient.sendHold(idx, resp -> {
                if (resp.error != 0) {
                    pendingHoldRequest = false;
                    if (!isTerminatedOrInvalid()) {
                        SessionCallbacks cb = callbacks;
                        if (cb != null) {
                            cb.onHoldFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, resp.error, "hold_ril_err");
                        }
                    }
                }
            });
        }

        public void resume() {
            int idx = callIndex;
            if (idx <= 0 || isTerminatedOrInvalid() || sessionState != SESSION_STATE_ESTABLISHED) {
                SessionCallbacks cb = callbacks;
                if (cb != null && !isTerminatedOrInvalid()) {
                    cb.onResumeFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, 0, "not_established");
                }
                return;
            }
            Integer ds = lastDriverState;
            if (ds != null && ds == RilImsWire.CALL_STATE_ACTIVE) {
                SessionCallbacks cb = callbacks;
                if (cb != null) {
                    cb.onResumed();
                }
                return;
            }
            pendingResumeRequest = true;
            pendingHoldRequest = false;
            rilClient.sendResume(idx, resp -> {
                if (resp.error != 0) {
                    pendingResumeRequest = false;
                    if (!isTerminatedOrInvalid()) {
                        SessionCallbacks cb = callbacks;
                        if (cb != null) {
                            cb.onResumeFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, resp.error, "resume_ril_err");
                        }
                    }
                }
            });
        }

        public void sendDtmf(char digit, Runnable onComplete) {
            if (isTerminatedOrInvalid()) {
                if (onComplete != null) onComplete.run();
                return;
            }
            rilClient.sendDtmf(digit, false, resp -> {
                if (onComplete != null) onComplete.run();
            });
        }

        public void startDtmf(char digit) {
            if (isTerminatedOrInvalid()) return;
            rilClient.sendDtmf(digit, true, null);
        }

        public void stopDtmf() {
            if (isTerminatedOrInvalid()) return;
            rilClient.sendStopDtmf(null);
        }

        public void close() {
            synchronized (lock) {
                pendingMoSessions.remove(this);
                if (callIndex > 0) {
                    SessionHandle cur = boundSessions.get(callIndex);
                    if (cur == this) {
                        boundSessions.remove(callIndex);
                    }
                }
            }
            sessionState = SESSION_STATE_INVALID;
            callbacks = null;
        }
    }

    private final Object lock = new Object();
    private final RilImsCoreClient rilClient;
    private final IncomingCallSink incomingSink;
    private final AtomicInteger pendingSeq = new AtomicInteger(1);
    private final List<SessionHandle> pendingMoSessions = new ArrayList<>();
    private final Map<Integer, SessionHandle> boundSessions = new HashMap<>();
    private final Map<Integer, SessionHandle> rejectedCallIndices = new HashMap<>();

    private volatile boolean frameworkEnabled = true;
    private volatile boolean voiceCapabilityConfigured = true;
    private volatile int regState = RilImsWire.REG_STATE_NOT_REGISTERED;
    private volatile boolean modemVoiceEnabledOnLte;
    private volatile boolean playLocalRingbackFlag;
    private volatile long recentCancelledMoMonoMs = -1L;

    private volatile long pendingMoTimeoutMs = 3000L;
    private volatile long pendingMoHardTimeoutMs = 6000L;
    private volatile long hangupRetryDelayMs = 2500L;
    private volatile long hangupForceTerminateMs = 6000L;
    private volatile long rejectedIndexExpiryMs = 15000L;

    public CallStateEngine(RilImsCoreClient rilClient, IncomingCallSink incomingSink) {
        this.rilClient = rilClient;
        this.incomingSink = incomingSink;
    }

    void setTimeoutsForTest(
            long pendingMoTimeoutMs,
            long pendingMoHardTimeoutMs,
            long hangupRetryDelayMs,
            long hangupForceTerminateMs,
            long rejectedIndexExpiryMs) {
        this.pendingMoTimeoutMs = Math.max(10L, pendingMoTimeoutMs);
        this.pendingMoHardTimeoutMs = Math.max(10L, pendingMoHardTimeoutMs);
        this.hangupRetryDelayMs = Math.max(10L, hangupRetryDelayMs);
        this.hangupForceTerminateMs = Math.max(20L, hangupForceTerminateMs);
        this.rejectedIndexExpiryMs = Math.max(20L, rejectedIndexExpiryMs);
    }

    private static long monotonicTimeMs() {
        return TimeUnit.NANOSECONDS.toMillis(System.nanoTime());
    }

    private static int mapRejectReasonToVendorCause(int imsReason) {
        if (imsReason == RilImsWire.IMS_REASON_SIP_BUSY) {
            return RilImsWire.CALL_FAIL_USER_BUSY;
        }
        if (imsReason == RilImsWire.IMS_REASON_LOW_BATTERY) {
            return RilImsWire.CALL_FAIL_LOW_BATTERY;
        }
        if (imsReason == RilImsWire.IMS_REASON_BLACKLISTED_CALL_ID) {
            return RilImsWire.CALL_FAIL_BLACKLISTED_CALL_ID;
        }
        return RilImsWire.CALL_FAIL_USER_REJECT;
    }

    public SessionHandle createOutgoingSession() {
        return new SessionHandle("mo-pending-" + pendingSeq.getAndIncrement(), false);
    }

    public void setFrameworkEnabled(boolean enabled) {
        this.frameworkEnabled = enabled;
    }

    public boolean isFrameworkEnabled() {
        return frameworkEnabled;
    }

    public void setVoiceCapabilityConfigured(boolean enabled) {
        this.voiceCapabilityConfigured = enabled;
    }

    public boolean isVoiceCapabilityConfigured() {
        return voiceCapabilityConfigured;
    }

    public void updateModemRegistrationAndCapability(int regState, boolean voiceEnabledOnLte) {
        this.regState = regState;
        this.modemVoiceEnabledOnLte = voiceEnabledOnLte;
    }

    public boolean isVoiceImsReady() {
        return frameworkEnabled
                && voiceCapabilityConfigured
                && regState == RilImsWire.REG_STATE_REGISTERED
                && modemVoiceEnabledOnLte;
    }

    public int shouldProcessCall(String[] numbers, boolean platformDetectedEmergency) {
        if (platformDetectedEmergency) {
            return PROCESS_CALL_CSFB;
        }
        if (numbers == null || numbers.length == 0) {
            return PROCESS_CALL_CSFB;
        }
        for (String raw : numbers) {
            if (raw == null) continue;
            String clean = RilImsWire.normalizeDialAddress(raw);
            if (clean.isEmpty()) return PROCESS_CALL_CSFB;
            String emergencyCandidate = clean;
            if (clean.regionMatches(true, 0, "sip:", 0, 4) || clean.regionMatches(true, 0, "sips:", 0, 5)) {
                int start = clean.indexOf(':') + 1;
                int at = clean.indexOf('@', start);
                int semi = clean.indexOf(';', start);
                int end = clean.length();
                if (at >= 0 && at < end) end = at;
                if (semi >= 0 && semi < end) end = semi;
                emergencyCandidate = clean.substring(start, end).trim();
            }
            if (KNOWN_EMERGENCY_NUMBERS.contains(emergencyCandidate)) {
                return PROCESS_CALL_CSFB;
            }
            // Route USSD / supplementary service MMI strings over CSFB since getUt() is null
            if ((clean.startsWith("*") || clean.startsWith("#")) && clean.endsWith("#")) {
                return PROCESS_CALL_CSFB;
            }
        }
        return isVoiceImsReady() ? PROCESS_CALL_IMS : PROCESS_CALL_CSFB;
    }

    public boolean hasLiveCalls() {
        synchronized (lock) {
            return !pendingMoSessions.isEmpty() || !boundSessions.isEmpty() || !rejectedCallIndices.isEmpty();
        }
    }

    public int getActiveSessionCount() {
        synchronized (lock) {
            return pendingMoSessions.size() + boundSessions.size();
        }
    }

    public void onBackendDisconnected() {
        terminateAllActiveSessions(RilImsWire.IMS_REASON_LOCAL_IMS_SERVICE_DOWN, 1, "backend_disconnected");
    }

    public void onRadioUnavailable(int radioState) {
        terminateAllActiveSessions(
                RilImsWire.IMS_REASON_LOCAL_IMS_SERVICE_DOWN, radioState, "radio_unavailable_" + radioState);
    }

    private void terminateAllActiveSessions(int imsReason, int extra, String msg) {
        List<SessionHandle> toFailStart = new ArrayList<>();
        List<SessionHandle> toTerminate = new ArrayList<>();
        synchronized (lock) {
            toFailStart.addAll(pendingMoSessions);
            pendingMoSessions.clear();
            toTerminate.addAll(boundSessions.values());
            boundSessions.clear();
            rejectedCallIndices.clear();
        }
        for (SessionHandle s : toFailStart) {
            notifyTerminalForCurrentPhase(s, imsReason, extra, msg);
        }
        for (SessionHandle s : toTerminate) {
            notifyTerminalForCurrentPhase(s, imsReason, extra, msg);
        }
    }

    public void onCallSyncError(int rilError) {
        List<SessionHandle> terminatingToFinish = new ArrayList<>();
        long nowMono = monotonicTimeMs();
        synchronized (lock) {
            Iterator<Map.Entry<Integer, SessionHandle>> it = boundSessions.entrySet().iterator();
            while (it.hasNext()) {
                Map.Entry<Integer, SessionHandle> e = it.next();
                SessionHandle s = e.getValue();
                if (s.locallyRejected || s.locallyTerminating) {
                    it.remove();
                    s.rejectedAtMonoMs = nowMono;
                    rejectedCallIndices.put(e.getKey(), s);
                    terminatingToFinish.add(s);
                }
            }
        }
        for (SessionHandle s : terminatingToFinish) {
            if (s.locallyRejected) {
                notifyRejectComplete(s);
            } else {
                notifyTerminalForCurrentPhase(
                        s, RilImsWire.IMS_REASON_USER_TERMINATED, rilError, "call_sync_err_after_hangup");
            }
        }
    }

    public void onSafetyTick() {
        long nowMono = monotonicTimeMs();
        List<SessionHandle> expiredPending = new ArrayList<>();
        List<SessionHandle> hangupRetries = new ArrayList<>();
        List<SessionHandle> forcedTerminations = new ArrayList<>();
        synchronized (lock) {
            Iterator<Map.Entry<Integer, SessionHandle>> rit = rejectedCallIndices.entrySet().iterator();
            while (rit.hasNext()) {
                SessionHandle r = rit.next().getValue();
                if (r.rejectedAtMonoMs > 0L && (nowMono - r.rejectedAtMonoMs) >= rejectedIndexExpiryMs) {
                    rit.remove();
                }
            }
            Iterator<SessionHandle> pit = pendingMoSessions.iterator();
            while (pit.hasNext()) {
                SessionHandle p = pit.next();
                if (p.startedAtMonoMs > 0L && (nowMono - p.startedAtMonoMs) >= pendingMoHardTimeoutMs) {
                    expiredPending.add(p);
                    pit.remove();
                }
            }
            Iterator<Map.Entry<Integer, SessionHandle>> bit = boundSessions.entrySet().iterator();
            while (bit.hasNext()) {
                Map.Entry<Integer, SessionHandle> e = bit.next();
                SessionHandle s = e.getValue();
                if (s.isTerminatedOrInvalid()) {
                    bit.remove();
                    continue;
                }
                if ((s.locallyRejected || s.locallyTerminating) && s.terminatingAtMonoMs > 0L) {
                    long elapsed = nowMono - s.terminatingAtMonoMs;
                    if (elapsed >= hangupForceTerminateMs) {
                        bit.remove();
                        s.rejectedAtMonoMs = nowMono;
                        rejectedCallIndices.put(e.getKey(), s);
                        forcedTerminations.add(s);
                    } else if (!s.locallyRejected && !s.hangupRetrySent
                            && elapsed >= hangupRetryDelayMs && s.callIndex > 0) {
                        s.hangupRetrySent = true;
                        hangupRetries.add(s);
                    }
                }
            }
        }
        for (SessionHandle s : hangupRetries) {
            rilClient.sendHangup(s.callIndex, false, 0, null);
        }
        for (SessionHandle stale : expiredPending) {
            if (rilClient.isConnected()) {
                terminateSessionWithFailCauseLookup(stale, 0, false);
            } else {
                notifyStartFailedOnce(stale, RilImsWire.IMS_REASON_LOCAL_IMS_SERVICE_DOWN, 1, "pending_mo_timeout");
            }
        }
        for (SessionHandle stuck : forcedTerminations) {
            if (stuck.locallyRejected) {
                notifyRejectComplete(stuck);
            } else {
                notifyTerminalForCurrentPhase(
                        stuck, RilImsWire.IMS_REASON_USER_TERMINATED, 0, "local_hangup_timeout");
            }
        }
    }

    public void onRingbackTone(boolean playLocalTone) {
        playLocalRingbackFlag = playLocalTone;
        List<SessionHandle> snapshot;
        synchronized (lock) {
            snapshot = new ArrayList<>(boundSessions.values());
        }
        for (SessionHandle s : snapshot) {
            s.playLocalRingback = playLocalTone;
            Integer ds = s.lastDriverState;
            if (!s.isMt && ds != null && ds == RilImsWire.CALL_STATE_ALERTING) {
                int dir = playLocalTone ? RilImsWire.DIRECTION_INACTIVE : RilImsWire.DIRECTION_SEND_RECEIVE;
                SessionCallbacks cb = s.callbacks;
                if (cb != null) {
                    s.frameworkStartSignaled = true;
                    cb.onProgressing(s.audioQuality, dir);
                }
            }
        }
    }

    public void onSuppSvcNotification(RilImsWire.SuppSvcInfo info) {
        if (info == null) return;
        SessionHandle target = null;
        synchronized (lock) {
            if (info.connId > 0) {
                target = boundSessions.get(info.connId);
            }
            if (target == null && boundSessions.size() == 1) {
                target = boundSessions.values().iterator().next();
            }
        }
        if (target == null) return;
        SessionCallbacks cb = target.callbacks;
        if (cb == null) return;
        cb.onSuppServiceReceived(info);
        // Per 3GPP TS 27.007, codes 2 (remote hold) and 3 (remote retrieve) apply ONLY to MT (+CSSU, type == 1).
        // Under MO (+CSSI, type == 0), code 2 is CALL_IS_WAITING and code 3 is CUG_CALL.
        if (info.notificationType == 1) {
            if (info.code == 2) {
                cb.onHoldReceived();
            } else if (info.code == 3) {
                cb.onResumeReceived();
            }
        }
    }

    public void onCallListSnapshot(List<RilImsWire.DriverCall> calls, boolean authoritativeSolicited) {
        Set<Integer> seenLiveIndices = new HashSet<>();
        List<SessionHandle> replacedSessions = new ArrayList<>();
        List<SessionHandle> vanishedSessions = new ArrayList<>();
        List<Integer> orphanedMoIndicesToHangup = new ArrayList<>();
        long nowMono = monotonicTimeMs();

        for (RilImsWire.DriverCall dc : calls) {
            SessionHandle session = null;
            boolean newlyCreatedIncoming = false;
            boolean cancelledPending = false;

            synchronized (lock) {
                session = boundSessions.get(dc.index);
                if (session != null && isReplacedSessionForDriverCall(session, dc, !pendingMoSessions.isEmpty())) {
                    boundSessions.remove(dc.index, session);
                    if (!session.isTerminatedOrInvalid()) {
                        replacedSessions.add(session);
                    }
                    session = null;
                }
                if (session == null && !dc.isMt && dc.state != RilImsWire.CALL_STATE_END && !pendingMoSessions.isEmpty()) {
                    session = pendingMoSessions.remove(0);
                    session.callIndex = dc.index;
                    session.playLocalRingback = playLocalRingbackFlag;
                    boundSessions.put(dc.index, session);
                    cancelledPending = session.cancelPendingOnBind;
                } else if (session == null && !dc.isMt
                        && (dc.state == RilImsWire.CALL_STATE_DIALING || dc.state == RilImsWire.CALL_STATE_ALERTING)
                        && pendingMoSessions.isEmpty()
                        && recentCancelledMoMonoMs > 0L
                        && (nowMono - recentCancelledMoMonoMs) <= 10000L) {
                    orphanedMoIndicesToHangup.add(dc.index);
                } else if (session == null && dc.isMt
                        && (dc.state == RilImsWire.CALL_STATE_INCOMING || dc.state == RilImsWire.CALL_STATE_WAITING)) {
                    SessionHandle rejected = rejectedCallIndices.get(dc.index);
                    if (rejected != null && !rejected.peerNumber.isEmpty() && !dc.number.isEmpty()
                            && !rejected.peerNumber.equals(dc.number)) {
                        rejectedCallIndices.remove(dc.index, rejected);
                        rejected = null;
                    }
                    if (rejected == null) {
                        session = new SessionHandle(Integer.toString(dc.index), true);
                        session.callIndex = dc.index;
                        session.sessionState = SESSION_STATE_ESTABLISHING;
                        applyDriverCallMetadata(session, dc);
                        session.lastDriverState = dc.state;
                        boundSessions.put(dc.index, session);
                        newlyCreatedIncoming = true;
                    }
                }
                if (dc.state != RilImsWire.CALL_STATE_END) {
                    seenLiveIndices.add(dc.index);
                } else {
                    boundSessions.remove(dc.index);
                    rejectedCallIndices.remove(dc.index);
                }
            }

            if (newlyCreatedIncoming && session != null) {
                boolean isWaiting = (dc.state == RilImsWire.CALL_STATE_WAITING);
                incomingSink.onIncomingCallCreated(session, isWaiting);
                continue;
            }

            if (session != null) {
                if (cancelledPending) {
                    rilClient.sendHangup(dc.index, false, 0, null);
                }
                if ((!session.locallyRejected && !session.locallyTerminating)
                        || dc.state == RilImsWire.CALL_STATE_END) {
                    applyDriverCallTransition(session, dc, authoritativeSolicited);
                }
            }
        }

        for (int orphanIdx : orphanedMoIndicesToHangup) {
            rilClient.sendHangup(orphanIdx, false, 0, null);
        }
        for (SessionHandle replaced : replacedSessions) {
            terminateVanishedSession(replaced);
        }

        if (authoritativeSolicited) {
            List<SessionHandle> timedOutPending = new ArrayList<>();
            synchronized (lock) {
                // HANGUP acknowledgement can precede the modem removing the rejected call.
                rejectedCallIndices.keySet().retainAll(seenLiveIndices);
                Iterator<Map.Entry<Integer, SessionHandle>> it = boundSessions.entrySet().iterator();
                while (it.hasNext()) {
                    Map.Entry<Integer, SessionHandle> e = it.next();
                    if (!seenLiveIndices.contains(e.getKey())) {
                        vanishedSessions.add(e.getValue());
                        it.remove();
                    }
                }
                if (!pendingMoSessions.isEmpty()) {
                    Iterator<SessionHandle> pit = pendingMoSessions.iterator();
                    while (pit.hasNext()) {
                        SessionHandle p = pit.next();
                        if (p.startedAtMonoMs > 0L && (nowMono - p.startedAtMonoMs) >= pendingMoTimeoutMs) {
                            timedOutPending.add(p);
                            pit.remove();
                        }
                    }
                }
            }
            for (SessionHandle stale : timedOutPending) {
                terminateSessionWithFailCauseLookup(stale, 0, false);
            }
            for (SessionHandle vanished : vanishedSessions) {
                terminateVanishedSession(vanished);
            }
        }
    }

    private static boolean isReplacedSessionForDriverCall(
            SessionHandle session, RilImsWire.DriverCall dc, boolean hasPendingMo) {
        if (session.isTerminatedOrInvalid()) {
            return true;
        }
        if (dc.state == RilImsWire.CALL_STATE_END) {
            return false;
        }
        if (session.isMt != dc.isMt) {
            return true;
        }
        if (dc.isMt && (dc.state == RilImsWire.CALL_STATE_INCOMING || dc.state == RilImsWire.CALL_STATE_WAITING)) {
            Integer prevState = session.lastDriverState;
            if (prevState != null && (prevState == RilImsWire.CALL_STATE_ACTIVE
                    || prevState == RilImsWire.CALL_STATE_HOLDING)) {
                return true;
            }
            if (session.locallyTerminating && !session.peerNumber.isEmpty() && !dc.number.isEmpty()
                    && !session.peerNumber.equals(dc.number)) {
                return true;
            }
        }
        if (!dc.isMt && dc.state == RilImsWire.CALL_STATE_DIALING) {
            Integer prevState = session.lastDriverState;
            if (prevState != null && (prevState == RilImsWire.CALL_STATE_ACTIVE
                    || prevState == RilImsWire.CALL_STATE_HOLDING
                    || prevState == RilImsWire.CALL_STATE_ALERTING)) {
                return true;
            }
            if (session.locallyTerminating) {
                if (hasPendingMo) {
                    return true;
                }
                if (!session.peerNumber.isEmpty() && !dc.number.isEmpty()
                        && !session.peerNumber.equals(dc.number)) {
                    return true;
                }
            }
        }
        return false;
    }

    private void terminateVanishedSession(SessionHandle vanished) {
        if (vanished.locallyRejected) {
            notifyRejectComplete(vanished);
        } else if (vanished.locallyTerminating) {
            notifyTerminalForCurrentPhase(vanished, RilImsWire.IMS_REASON_USER_TERMINATED, 0, "local_hangup");
        } else {
            terminateSessionWithFailCauseLookup(vanished, 0, false);
        }
    }

    private void applyDriverCallMetadata(SessionHandle s, RilImsWire.DriverCall dc) {
        if (!dc.number.isEmpty()) {
            s.peerNumber = dc.number;
            s.numberPresentation = dc.numberPresentation;
        } else if (s.peerNumber.isEmpty() || dc.numberPresentation != RilImsWire.RIL_CLIP_ALLOWED) {
            s.numberPresentation = dc.numberPresentation;
        }
        if (!dc.name.isEmpty()) {
            s.peerName = dc.name;
            s.namePresentation = dc.namePresentation;
        } else if (s.peerName.isEmpty() || dc.namePresentation != RilImsWire.RIL_CLIP_ALLOWED) {
            s.namePresentation = dc.namePresentation;
        }
        s.audioQuality = dc.audioQualityFromExtras();
        s.driverMetadataApplied = true;
    }

    private void applyDriverCallTransition(SessionHandle s, RilImsWire.DriverCall dc, boolean authoritativeSolicited) {
        Integer prev = s.lastDriverState;
        boolean prevMpty = s.isMpty;
        applyDriverCallMetadata(s, dc);
        s.isMpty = dc.isMpty;
        s.lastDriverState = dc.state;

        int audioDir;
        if (dc.state == RilImsWire.CALL_STATE_HOLDING
                || (!s.isMt && dc.state == RilImsWire.CALL_STATE_ALERTING && s.playLocalRingback)) {
            audioDir = RilImsWire.DIRECTION_INACTIVE;
        } else {
            audioDir = RilImsWire.DIRECTION_SEND_RECEIVE;
        }

        switch (dc.state) {
            case RilImsWire.CALL_STATE_DIALING:
                s.sessionState = SESSION_STATE_INITIATED;
                break;
            case RilImsWire.CALL_STATE_ALERTING:
                s.sessionState = SESSION_STATE_NEGOTIATING;
                break;
            case RilImsWire.CALL_STATE_ACTIVE:
            case RilImsWire.CALL_STATE_HOLDING:
                s.sessionState = SESSION_STATE_ESTABLISHED;
                break;
            case RilImsWire.CALL_STATE_INCOMING:
            case RilImsWire.CALL_STATE_WAITING:
                s.sessionState = SESSION_STATE_ESTABLISHING;
                break;
            default:
                break;
        }

        SessionCallbacks cb = s.callbacks;
        if (cb != null && dc.state != RilImsWire.CALL_STATE_END) {
            cb.onCallProfileUpdated(
                    s.peerNumber,
                    s.numberPresentation,
                    s.peerName,
                    s.namePresentation,
                    s.audioQuality,
                    audioDir,
                    s.isMpty);
            if (prev != null && prevMpty != s.isMpty) {
                cb.onMultipartyStateChanged(s.isMpty);
            }
        }

        switch (dc.state) {
            case RilImsWire.CALL_STATE_DIALING: {
                if (prev == null && cb != null) {
                    s.frameworkStartSignaled = true;
                    cb.onProgressing(s.audioQuality, RilImsWire.DIRECTION_SEND_RECEIVE);
                }
                break;
            }
            case RilImsWire.CALL_STATE_ALERTING: {
                if ((prev == null || prev != RilImsWire.CALL_STATE_ALERTING) && cb != null) {
                    s.frameworkStartSignaled = true;
                    cb.onProgressing(s.audioQuality, audioDir);
                }
                break;
            }
            case RilImsWire.CALL_STATE_ACTIVE: {
                s.pendingResumeRequest = false;
                if (cb != null) {
                    if (prev != null && prev == RilImsWire.CALL_STATE_HOLDING) {
                        cb.onResumed();
                    } else if (prev == null || prev != RilImsWire.CALL_STATE_ACTIVE) {
                        s.frameworkStartSignaled = true;
                        cb.onInitiated(s.audioQuality);
                    } else if (authoritativeSolicited && s.pendingHoldRequest) {
                        s.pendingHoldRequest = false;
                        cb.onHoldFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, 0, "hold_no_transition");
                    }
                }
                break;
            }
            case RilImsWire.CALL_STATE_HOLDING: {
                s.pendingHoldRequest = false;
                if (cb != null) {
                    if (prev == null || prev != RilImsWire.CALL_STATE_HOLDING) {
                        cb.onHeld();
                    } else if (authoritativeSolicited && s.pendingResumeRequest) {
                        s.pendingResumeRequest = false;
                        cb.onResumeFailed(RilImsWire.IMS_REASON_LOCAL_INTERNAL_ERROR, 0, "resume_no_transition");
                    }
                }
                break;
            }
            case RilImsWire.CALL_STATE_INCOMING:
            case RilImsWire.CALL_STATE_WAITING: {
                break;
            }
            case RilImsWire.CALL_STATE_END: {
                if (s.locallyRejected) {
                    notifyRejectComplete(s);
                } else if (s.locallyTerminating) {
                    notifyTerminalForCurrentPhase(s, RilImsWire.IMS_REASON_USER_TERMINATED, 0, "local_hangup");
                } else if (dc.failCause != null) {
                    int mapped = RilImsWire.mapFailCauseToImsReason(dc.failCause, 0, false);
                    notifyTerminalForCurrentPhase(s, mapped, dc.failCause, "call_end_cause_" + dc.failCause);
                } else {
                    terminateSessionWithFailCauseLookup(s, 0, false);
                }
                break;
            }
            default:
                break;
        }
    }

    private void handleDialCommandFailure(SessionHandle s, int rilError) {
        synchronized (lock) {
            pendingMoSessions.remove(s);
        }
        terminateSessionWithFailCauseLookup(s, rilError, false);
    }

    private boolean shouldReportAsStartFailure(SessionHandle s) {
        return !s.isMt && !s.frameworkStartSignaled;
    }

    private void notifyTerminalForCurrentPhase(SessionHandle s, int imsReason, int extra, String msg) {
        if (shouldReportAsStartFailure(s)) {
            notifyStartFailedOnce(s, imsReason, extra, msg);
        } else {
            notifyTerminatedOnce(s, imsReason, extra, msg);
        }
    }

    private void terminateSessionWithFailCauseLookup(
            SessionHandle s, int rilError, boolean locallyTerminated) {
        rilClient.queryLastCallFailCause((vendorCause, failQueryErr) -> {
            int mapped = RilImsWire.mapFailCauseToImsReason(vendorCause, rilError, locallyTerminated);
            int extra = vendorCause != null ? vendorCause : rilError;
            String msg = String.format(Locale.ROOT, "rilErr=%d,vendorCause=%s", rilError, String.valueOf(vendorCause));
            notifyTerminalForCurrentPhase(s, mapped, extra, msg);
        });
    }

    private void notifyRejectComplete(SessionHandle s) {
        synchronized (lock) {
            if (s.callIndex > 0) boundSessions.remove(s.callIndex, s);
        }
        int vendorCause = s.rejectVendorCause > 0 ? s.rejectVendorCause : RilImsWire.CALL_FAIL_USER_REJECT;
        // Android 11/12 ImsPhoneCallTracker.onCallStartFailed() only disconnects when mPendingMO != null
        // (always null for MT calls). Incoming rejections must fire callSessionTerminated so
        // ImsPhoneCallTracker.onCallTerminated() maps 143 -> DisconnectCause.INCOMING_REJECTED (16),
        // detaches mRingingCall, and transitions Telephony/Telecom back to IDLE.
        notifyTerminatedOnce(s, RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE, vendorCause, "user_rejected");
    }

    private void notifyStartFailedOnce(SessionHandle s, int imsReason, int extra, String msg) {
        SessionCallbacks cb;
        synchronized (s) {
            if (s.terminalNotified) return;
            s.terminalNotified = true;
            s.sessionState = SESSION_STATE_TERMINATED;
            s.terminalWasStartFailed = true;
            s.terminalImsReason = imsReason;
            s.terminalVendorExtra = extra;
            s.terminalMessage = msg == null ? "" : msg;
            cb = s.callbacks;
        }
        synchronized (lock) {
            pendingMoSessions.remove(s);
            if (s.callIndex > 0) {
                boundSessions.remove(s.callIndex, s);
            }
        }
        if (cb != null) {
            cb.onInitiatedFailed(imsReason, extra, msg);
        }
    }

    private void notifyTerminatedOnce(SessionHandle s, int imsReason, int extra, String msg) {
        SessionCallbacks cb;
        synchronized (s) {
            if (s.terminalNotified) return;
            s.terminalNotified = true;
            s.sessionState = SESSION_STATE_TERMINATED;
            s.terminalWasStartFailed = false;
            s.terminalImsReason = imsReason;
            s.terminalVendorExtra = extra;
            s.terminalMessage = msg == null ? "" : msg;
            cb = s.callbacks;
        }
        synchronized (lock) {
            pendingMoSessions.remove(s);
            if (s.callIndex > 0) {
                boundSessions.remove(s.callIndex, s);
            }
        }
        if (cb != null) {
            cb.onTerminated(imsReason, extra, msg);
        }
    }
}
