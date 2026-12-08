package org.octolab.qcom32ims;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.SocketTimeoutException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import org.passport.imsbridge.legacy.CallObservation;
import org.passport.imsbridge.legacy.LegacyCommands;
import org.passport.imsbridge.legacy.LegacyFrameCodec;
import org.passport.imsbridge.legacy.RegistrationObservation;
import org.passport.imsbridge.legacy.ServiceStatusObservation;

/**
 * Pure-Java JDK-17 host qualification suite for Qcom32VolteIms v2.16.
 *
 * Exercises the exact production bytecode of RilImsWire, RilImsCoreClient, CallStateEngine,
 * QmiProbeSummaryParser, and VolteStatusNotificationLogic; cross-checks wire frames byte-for-byte
 * against frozen org.passport.imsbridge.legacy codecs; and covers call-lifecycle regressions.
 */
public final class Qcom32VolteImsHostTest {
    private static int assertions = 0;

    private static void check(boolean cond, String msg) {
        assertions++;
        if (!cond) {
            throw new AssertionError("Assertion failed (#" + assertions + "): " + msg);
        }
    }

    private static void checkBytesEqual(byte[] actual, byte[] expected, String label) {
        assertions++;
        if (!Arrays.equals(actual, expected)) {
            throw new AssertionError(label + " byte mismatch: actual=" + Arrays.toString(actual)
                    + " expected=" + Arrays.toString(expected));
        }
    }

    public static void main(String[] args) throws Exception {
        testWireParityWithFrozenLegacyCodec();
        testCallerIdClipToOirAndToaCodec();
        testCoreClientUnsolCoalescingAndReconnect();
        testCallStateEngineLifecycles();
        testQmiProbeSummaryParserAndZeroPiiSanitizer();
        testStatusNotificationStateMachine();
        testV214HardeningRegressions();
        testV215RealWireRadioStateTen();
        testImsI18nCatalog();
        System.out.println("PASS; assertions=" + assertions + "; forbidden_26_30=0");
    }

    private static void testWireParityWithFrozenLegacyCodec() throws Exception {
        // 1. Query frame byte-for-byte parity (1, 29, 6)
        for (int id : new int[] { 1, 29, 6 }) {
            int tok = 0x12345678 + id;
            byte[] ours = RilImsWire.encodeEmptyRequest(tok, id);
            byte[] frozen = LegacyFrameCodec.encodeQuery(tok, id);
            checkBytesEqual(ours, frozen, "query_" + id);

            LegacyFrameCodec.Frame lf = LegacyFrameCodec.read(new ByteArrayInputStream(ours));
            RilImsWire.Frame rf = RilImsWire.decodeFrame(ours);
            check(lf.token == tok && rf.token == tok, "token match");
            check(lf.id == id && rf.id == id, "id match");
            check(lf.type == 1 && rf.type == RilImsWire.MSG_TYPE_REQUEST, "type match");
            check(lf.error == 0 && rf.error == 0, "error match");
            check(rf.payloadLength() == 0, "empty payload");
        }

        // 2. Dial, Answer, Hangup (normal & reject 502), Hold, Resume, DTMF, StopDTMF parity
        checkBytesEqual(
                RilImsWire.encodeDial(42, "+86 186-0000-1234", 0, RilImsWire.IMS_CALL_DOMAIN_PS),
                LegacyCommands.dial(42, "+861860" + "0001234", 2, 0),
                "dial_ps_clir0");
        checkBytesEqual(
                RilImsWire.encodeDial(43, "tel:10010", 1, RilImsWire.IMS_CALL_DOMAIN_PS),
                LegacyCommands.dial(43, "10010", 2, 1),
                "dial_tel_uri_clir1");
        checkBytesEqual(
                RilImsWire.encodeAnswer(44),
                LegacyCommands.answer(44),
                "answer");
        checkBytesEqual(
                RilImsWire.encodeHangup(45, 1, false, 0),
                LegacyCommands.hangup(45, 1, false),
                "hangup_normal");
        checkBytesEqual(
                RilImsWire.encodeHangup(46, 2, true, RilImsWire.CALL_FAIL_USER_REJECT),
                LegacyCommands.hangup(46, 2, true),
                "hangup_reject_502");
        checkBytesEqual(
                RilImsWire.encodeHold(47, 1),
                LegacyCommands.hold(47, 1),
                "hold");
        checkBytesEqual(
                RilImsWire.encodeResume(48, 1),
                LegacyCommands.resume(48, 1),
                "resume");
        for (char d : new char[] { '0', '9', '*', '#', 'A' }) {
            checkBytesEqual(
                    RilImsWire.encodeDtmf(50 + d, Character.toLowerCase(d), false),
                    LegacyCommands.dtmf(50 + d, d, false),
                    "dtmf_burst_" + d);
            checkBytesEqual(
                    RilImsWire.encodeDtmf(60 + d, d, true),
                    LegacyCommands.dtmf(60 + d, d, true),
                    "dtmf_start_" + d);
        }
        checkBytesEqual(
                RilImsWire.encodeStopDtmf(99),
                LegacyCommands.stopDtmf(99),
                "dtmf_stop");

        // 3. Registration & ServiceStatus decoding parity (RP32 Stage 6A LTE VoLTE shape)
        byte[] regBytes = new RilImsWire.ProtoWriter()
                .varint(1, RilImsWire.REG_STATE_REGISTERED)
                .fixed32(2, 0)
                .toByteArray();
        RegistrationObservation frozenReg = RegistrationObservation.decodePayload(regBytes);
        RilImsWire.RegObservation ourReg = RilImsWire.decodeRegistration(regBytes);
        check(frozenReg.state == RegistrationObservation.State.REGISTERED && ourReg.isRegistered(), "reg=1");

        byte[] svcBytes = buildStage6aVoiceLteServicePayload();
        ServiceStatusObservation frozenSvc = ServiceStatusObservation.decodePayload(svcBytes);
        RilImsWire.ServiceStatusSnapshot ourSvc = RilImsWire.decodeServiceStatusList(svcBytes);
        check(frozenSvc.services.size() == 1 && ourSvc.services.size() == 1, "svc count=1");
        check(ourSvc.isVoiceEnabledOnLte(), "voice enabled on LTE");
        check(ourSvc.anyRegisteredAccess(), "anyRegisteredAccess");

        // 4. CallList decoding parity with AMR-WB & EVS-WB extras
        byte[] callListBytes = buildCallListPayload(
                buildSingleCallProto(1, RilImsWire.CALL_STATE_ACTIVE, false, "10010", "Codec=AMR_WB", null));
        CallObservation frozenCalls = CallObservation.decodePayload(callListBytes);
        List<RilImsWire.DriverCall> ourCalls = RilImsWire.decodeCallList(callListBytes);
        check(frozenCalls.calls.size() == 1 && ourCalls.size() == 1, "1 call");
        check(ourCalls.get(0).index == 1 && ourCalls.get(0).state == RilImsWire.CALL_STATE_ACTIVE, "active idx 1");
        check(ourCalls.get(0).audioQualityFromExtras() == RilImsWire.AUDIO_QUALITY_AMR_WB, "AMR_WB mapped");
        check(RilImsWire.mapCodecToAudioQuality("EVS_WB") == RilImsWire.AUDIO_QUALITY_EVS_WB, "EVS_WB mapped");

        // 5. PII redaction check
        String redacted = RilImsWire.redactPii("imsi=4600112" + "34567890 msisdn=+861861" + "2345678 mcc=460 rat=14");
        check(!redacted.contains("4600112" + "34567890") && !redacted.contains("861861" + "2345678"), "PII stripped");
        check(redacted.contains("mcc=460") && redacted.contains("rat=14"), "short codes preserved");
    }

    private static void testCallerIdClipToOirAndToaCodec() throws Exception {
        // 1. Exact DriverCall.presentationFromCLIP(0..3) parity
        check(RilImsWire.clipToAndroidPresentation(RilImsWire.RIL_CLIP_ALLOWED)
                == RilImsWire.ANDROID_PRESENTATION_ALLOWED, "CLIP 0 -> PRESENTATION_ALLOWED (1)");
        check(RilImsWire.clipToAndroidPresentation(RilImsWire.RIL_CLIP_RESTRICTED)
                == RilImsWire.ANDROID_PRESENTATION_RESTRICTED, "CLIP 1 -> PRESENTATION_RESTRICTED (2)");
        check(RilImsWire.clipToAndroidPresentation(RilImsWire.RIL_CLIP_UNKNOWN)
                == RilImsWire.ANDROID_PRESENTATION_UNKNOWN, "CLIP 2 -> PRESENTATION_UNKNOWN (3)");
        check(RilImsWire.clipToAndroidPresentation(RilImsWire.RIL_CLIP_PAYPHONE)
                == RilImsWire.ANDROID_PRESENTATION_PAYPHONE, "CLIP 3 -> PRESENTATION_PAYPHONE (4)");
        check(RilImsWire.clipToAndroidPresentation(99)
                == RilImsWire.ANDROID_PRESENTATION_UNKNOWN, "CLIP invalid -> PRESENTATION_UNKNOWN (3)");

        // 2. Exact CLIP -> ImsCallProfile.OIR_* mapping (verified against ImsPhoneConnection.OIRToPresentation)
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_ALLOWED, "18612" + "345678", true)
                == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                "CLIP 0 + non-empty number -> OIR_PRESENTATION_NOT_RESTRICTED (2)");
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_ALLOWED, "", true)
                == RilImsWire.OIR_PRESENTATION_UNKNOWN,
                "CLIP 0 + empty number -> OIR_PRESENTATION_UNKNOWN (3)");
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_ALLOWED, "", false)
                == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                "CLIP 0 + empty CNAP -> OIR_PRESENTATION_NOT_RESTRICTED (2)");
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_RESTRICTED, "", true)
                == RilImsWire.OIR_PRESENTATION_RESTRICTED,
                "CLIP 1 -> OIR_PRESENTATION_RESTRICTED (1)");
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_UNKNOWN, "18612" + "345678", true)
                == RilImsWire.OIR_PRESENTATION_UNKNOWN,
                "CLIP 2 -> OIR_PRESENTATION_UNKNOWN (3)");
        check(RilImsWire.clipToOir(RilImsWire.RIL_CLIP_PAYPHONE, "18612" + "345678", true)
                == RilImsWire.OIR_PRESENTATION_PAYPHONE,
                "CLIP 3 -> OIR_PRESENTATION_PAYPHONE (4)");

        // 3. PhoneNumberUtils.stringFromStringAndTOA parity
        check(("+861861" + "2345678").equals(RilImsWire.formatNumberWithToa("861861" + "2345678", RilImsWire.TOA_INTERNATIONAL)),
                "TOA 145 prepends '+'");
        check(("+861861" + "2345678").equals(RilImsWire.formatNumberWithToa("+861861" + "2345678", RilImsWire.TOA_INTERNATIONAL)),
                "TOA 145 preserves existing '+'");
        check(("18612" + "345678").equals(RilImsWire.formatNumberWithToa("18612" + "345678", RilImsWire.TOA_UNKNOWN)),
                "TOA 129 keeps national digits");
        check(("sip:186" + "@" + "ims.example").equals(RilImsWire.formatNumberWithToa("sip:186" + "@" + "ims.example", RilImsWire.TOA_INTERNATIONAL)),
                "TOA 145 never corrupts URI");
        check("".equals(RilImsWire.formatNumberWithToa("", RilImsWire.TOA_INTERNATIONAL)),
                "TOA 145 empty stays empty");

        // 4. Wire protobuf decoding of field 3 (toa), field 9 (number), field 10 (np), field 11 (name), field 12 (cp)
        byte[] intlMtBytes = buildCallListPayload(
                buildSingleCallProtoFull(
                        1, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_INTERNATIONAL,
                        true, "861860" + "0009999", RilImsWire.RIL_CLIP_ALLOWED,
                        "China Unicom", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
        CallObservation frozenObs = CallObservation.decodePayload(intlMtBytes);
        List<RilImsWire.DriverCall> decoded = RilImsWire.decodeCallList(intlMtBytes);
        check(frozenObs.calls.size() == 1 && decoded.size() == 1, "decoded 1 MT call");
        check(frozenObs.calls.get(0).toa != null && frozenObs.calls.get(0).toa == 145, "frozen codec sees toa=145");
        RilImsWire.DriverCall dc = decoded.get(0);
        check(dc.toa == RilImsWire.TOA_INTERNATIONAL, "RilImsWire decoded toa=145");
        check(("+861860" + "0009999").equals(dc.number), "RilImsWire formatted +86 number from toa=145");
        check(dc.numberPresentation == RilImsWire.RIL_CLIP_ALLOWED, "np=0");
        check("China Unicom".equals(dc.name), "cna decoded");
        check(dc.namePresentation == RilImsWire.RIL_CLIP_ALLOWED, "cp=0");
    }

    private static void testCoreClientUnsolCoalescingAndReconnect() throws Exception {
        List<FakeRildServer> servers = new CopyOnWriteArrayList<>();
        AtomicInteger connectAttempt = new AtomicInteger(0);
        CountDownLatch firstReady = new CountDownLatch(1);
        CountDownLatch disconnectedOnce = new CountDownLatch(1);
        CountDownLatch reconnectedReady = new CountDownLatch(1);
        AtomicBoolean liveCalls = new AtomicBoolean();
        List<List<RilImsWire.DriverCall>> callSnapshots = new CopyOnWriteArrayList<>();

        RilImsCoreClient.TransportFactory factory = () -> {
            int attempt = connectAttempt.incrementAndGet();
            if (attempt == 1) {
                // Attempt 1: wrong UID (2000) -> must be rejected immediately
                FakeRildServer bad = new FakeRildServer(2000, 400);
                servers.add(bad);
                return bad.transport();
            }
            int pid = (attempt == 2) ? 523 : 987;
            FakeRildServer srv = new FakeRildServer(1001, pid);
            // Delay REQ_6 slightly on server #1 so 3 rapid UNSOL 201 pokes coalesce
            srv.req6DelayMs = (attempt == 2) ? 90L : 0L;
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_DIALING, false, "10010", "Codec=AMR_WB", null));
            servers.add(srv);
            srv.start();
            return srv.transport();
        };

        RilImsCoreClient client = new RilImsCoreClient(
                factory,
                new RilImsCoreClient.Listener() {
                    @Override
                    public void onBackendConnectionChanged(boolean connected, int peerPid) {
                        if (!connected && firstReady.getCount() == 0) {
                            disconnectedOnce.countDown();
                        }
                    }

                    @Override
                    public void onRegistrationAndCapabilityChanged(
                            int regState, boolean voiceEnabledOnLte, String serviceSummary) {
                        if (regState == RilImsWire.REG_STATE_REGISTERED && voiceEnabledOnLte) {
                            if (firstReady.getCount() > 0) {
                                firstReady.countDown();
                            } else if (disconnectedOnce.getCount() == 0) {
                                reconnectedReady.countDown();
                            }
                        }
                    }

                    @Override
                    public void onCallListSnapshot(List<RilImsWire.DriverCall> calls, boolean authoritativeSolicited) {
                        callSnapshots.add(calls);
                    }

                    @Override
                    public void onRingbackTone(boolean playLocalTone) { }

                    @Override
                    public void onSuppSvcNotification(RilImsWire.SuppSvcInfo info) { }

                    @Override
                    public boolean hasLiveCalls() {
                        return liveCalls.get();
                    }

                    @Override
                    public void onDiagnosticLog(String redactedEvent) { }
                },
                500L,
                10000L,
                500L,
                60L);

        client.start();
        try {
            check(firstReady.await(5, TimeUnit.SECONDS), "first server REGISTERED+LTE ready");
            check(client.getLastPeerPid() == 523, "bound to pid 523 after rejecting uid 2000");

            FakeRildServer srv1 = servers.get(1);
            awaitCond(() -> srv1.clientAwaitTimeoutMs > 5000,
                    "healthy idle reader blocks until its registration deadline");
            int req6BeforeDial = srv1.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS);
            srv1.dropDialReply = true;
            liveCalls.set(true);
            check(client.sendDial("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS, ignored -> { }) >= 0,
                    "dial request sent during long idle wait");
            awaitCond(() -> srv1.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS) > req6BeforeDial,
                    "call safety poll wakes the idle reader without a dial reply");
            liveCalls.set(false);
            srv1.dropDialReply = false;
            awaitCond(() -> srv1.clientAwaitTimeoutMs > 5000,
                    "reader returns to long deadline after call work ends");

            int baseReq6 = srv1.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS);
            // Burst 3 back-to-back 0-byte UNSOL 201 pokes
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            Thread.sleep(320L);
            int deltaReq6 = srv1.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS) - baseReq6;
            check(deltaReq6 >= 1 && deltaReq6 <= 2, "3 UNSOL_201 coalesced into 1..2 REQ_6, got " + deltaReq6);
            check(!callSnapshots.isEmpty() && callSnapshots.get(callSnapshots.size() - 1).size() == 1,
                    "0-byte UNSOL_201 never misinterpreted as empty call list");

            // Burst 4 back-to-back UNSOL 204/210 pokes -> coalesced into <= 2 REQ_1/REQ_29 pairs
            int baseReq1 = srv1.countRequest(RilImsWire.REQ_IMS_REGISTRATION_STATE);
            int baseReq29 = srv1.countRequest(RilImsWire.REQ_QUERY_SERVICE_STATUS);
            srv1.req1DelayMs = 70L;
            byte[] regUp = new RilImsWire.ProtoWriter().varint(1, RilImsWire.REG_STATE_REGISTERED).toByteArray();
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_IMS_NETWORK_STATE_CHANGED, regUp);
            srv1.sendUnsol(RilImsWire.UNSOL_SRV_STATUS_UPDATE, buildStage6aVoiceLteServicePayload());
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_IMS_NETWORK_STATE_CHANGED, regUp);
            srv1.sendUnsol(RilImsWire.UNSOL_SRV_STATUS_UPDATE, buildStage6aVoiceLteServicePayload());
            Thread.sleep(260L);
            srv1.req1DelayMs = 0L;
            int deltaReq1 = srv1.countRequest(RilImsWire.REQ_IMS_REGISTRATION_STATE) - baseReq1;
            int deltaReq29 = srv1.countRequest(RilImsWire.REQ_QUERY_SERVICE_STATUS) - baseReq29;
            check(deltaReq1 >= 1 && deltaReq1 <= 2 && deltaReq29 >= 1 && deltaReq29 <= 2,
                    "4 UNSOL 204/210 pokes coalesced into 1..2 REQ_1/29 pairs, got " + deltaReq1 + "/" + deltaReq29);

            // Stale REQ_29 ServiceStatus (registered=1) must NEVER override authoritative REQ_1 NOT_REGISTERED (2)
            srv1.regStateToReturn = RilImsWire.REG_STATE_NOT_REGISTERED;
            byte[] regDown = new RilImsWire.ProtoWriter().varint(1, RilImsWire.REG_STATE_NOT_REGISTERED).toByteArray();
            srv1.sendUnsol(RilImsWire.UNSOL_RESPONSE_IMS_NETWORK_STATE_CHANGED, regDown);
            awaitCond(() -> client.getLastRegState() == RilImsWire.REG_STATE_NOT_REGISTERED
                    && !client.isLastVoiceEnabledOnLte(),
                    "stale REQ_29 ServiceStatus never overrides authoritative REQ_1 NOT_REGISTERED");
            Thread.sleep(120L);
            check(client.getLastRegState() == RilImsWire.REG_STATE_NOT_REGISTERED && !client.isLastVoiceEnabledOnLte(),
                    "registration remains NOT_REGISTERED after REQ_29 completes");

            // Simulate rild crash/restart -> close srv1, verify auto-reconnect to pid 987
            srv1.closeServer();
            check(disconnectedOnce.await(3, TimeUnit.SECONDS), "disconnect detected");
            check(reconnectedReady.await(5, TimeUnit.SECONDS), "auto-reconnected to new rild pid 987");
            check(client.getLastPeerPid() == 987, "updated peerPid=987");

            for (FakeRildServer s : servers) {
                check(s.countRequest(26) == 0 && s.countRequest(30) == 0,
                        "never sent REQ_26 or REQ_30");
            }
        } finally {
            client.stop();
            for (FakeRildServer s : servers) {
                s.closeServer();
            }
        }
    }

    private static void testCallStateEngineLifecycles() throws Exception {
        FakeRildServer srv = new FakeRildServer(1001, 600);
        srv.sendInitialRadioState = false;
        srv.start();
        List<CallStateEngine.SessionHandle> incomingHandles = new CopyOnWriteArrayList<>();
        final CallStateEngine[] engineRef = new CallStateEngine[1];

        RilImsCoreClient client = new RilImsCoreClient(
                srv::transport,
                new RilImsCoreClient.Listener() {
                    @Override
                    public void onBackendConnectionChanged(boolean connected, int peerPid) {
                        if (!connected && engineRef[0] != null) engineRef[0].onBackendDisconnected();
                    }

                    @Override
                    public void onRegistrationAndCapabilityChanged(
                            int regState, boolean voiceEnabledOnLte, String serviceSummary) {
                        if (engineRef[0] != null) {
                            engineRef[0].updateModemRegistrationAndCapability(regState, voiceEnabledOnLte);
                        }
                    }

                    @Override
                    public void onCallListSnapshot(List<RilImsWire.DriverCall> calls, boolean authoritativeSolicited) {
                        if (engineRef[0] != null) {
                            engineRef[0].onCallListSnapshot(calls, authoritativeSolicited);
                        }
                    }

                    @Override
                    public void onRingbackTone(boolean playLocalTone) {
                        if (engineRef[0] != null) engineRef[0].onRingbackTone(playLocalTone);
                    }

                    @Override
                    public void onSuppSvcNotification(RilImsWire.SuppSvcInfo info) {
                        if (engineRef[0] != null) engineRef[0].onSuppSvcNotification(info);
                    }

                    @Override
                    public boolean hasLiveCalls() {
                        return engineRef[0] != null && engineRef[0].hasLiveCalls();
                    }

                    @Override
                    public void onRadioUnavailable(int radioState) {
                        if (engineRef[0] != null) engineRef[0].onRadioUnavailable(radioState);
                    }

                    @Override
                    public void onCallSyncError(int rilError) {
                        if (engineRef[0] != null) engineRef[0].onCallSyncError(rilError);
                    }

                    @Override
                    public void onSafetyTick() {
                        if (engineRef[0] != null) engineRef[0].onSafetyTick();
                    }

                    @Override
                    public void onDiagnosticLog(String redactedEvent) { }
                },
                500L,
                10000L,
                500L,
                60L);

        CallStateEngine engine = new CallStateEngine(client, (h, waiting) -> incomingHandles.add(h));
        engineRef[0] = engine;
        client.start();

        try {
            long deadline = System.currentTimeMillis() + 4000L;
            while (!engine.isVoiceImsReady() && System.currentTimeMillis() < deadline) {
                Thread.sleep(25L);
            }
            check(engine.isVoiceImsReady(), "bootstrap fallback queries 1+29 without initial radio notification");

            // 1. Routing rules: normal -> IMS; emergency & USSD -> CSFB
            check(engine.shouldProcessCall(new String[] { "10010" }, false) == CallStateEngine.PROCESS_CALL_IMS,
                    "10010 -> IMS");
            check(engine.shouldProcessCall(new String[] { "110" }, false) == CallStateEngine.PROCESS_CALL_CSFB,
                    "110 -> CSFB");
            check(engine.shouldProcessCall(new String[] { "120" }, false) == CallStateEngine.PROCESS_CALL_CSFB,
                    "120 -> CSFB");
            check(engine.shouldProcessCall(new String[] { "10010" }, true) == CallStateEngine.PROCESS_CALL_CSFB,
                    "platformEmergency -> CSFB");
            check(engine.shouldProcessCall(new String[] { "*101#" }, false) == CallStateEngine.PROCESS_CALL_CSFB,
                    "USSD -> CSFB");

            // 2. Full MO call: dial -> dialing -> ringback+alerting -> active -> hold -> resume -> DTMF -> remote end
            RecordingCallbacks moCb = new RecordingCallbacks();
            CallStateEngine.SessionHandle mo = engine.createOutgoingSession();
            check(!mo.isIncoming() && !mo.hasDriverMetadata(), "MO pre-dial metadata flags clean");
            mo.setCallbacks(moCb);
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_DIALING, false, "10010", "Codec=AMR_WB", null));
            mo.startOutgoing("100-10", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            awaitCond(() -> moCb.progressingCount.get() >= 1, "MO DIALING progressing");
            check(mo.getCallIndex() == 1, "MO bound to index 1");

            // Network sends local ringback flag=1 then ALERTING
            srv.sendUnsol(RilImsWire.UNSOL_RINGBACK_TONE,
                    new RilImsWire.ProtoWriter().varint(1, 1).toByteArray());
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_ALERTING, false, "10010", "Codec=AMR_WB", null));
            srv.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            awaitCond(() -> moCb.lastAudioDirection.get() == RilImsWire.DIRECTION_INACTIVE, "MO ALERTING ringback muted");

            // Remote answers -> ACTIVE
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_ACTIVE, false, "10010", "Codec=EVS_WB", null));
            srv.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            awaitCond(() -> moCb.initiatedCount.get() == 1, "MO ACTIVE initiated");
            check(moCb.lastAudioQuality.get() == RilImsWire.AUDIO_QUALITY_EVS_WB, "EVS_WB reported");

            // Hold -> HOLDING -> Resume -> ACTIVE (must fire onResumed, NOT second onInitiated!)
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_HOLDING, false, "10010", "Codec=EVS_WB", null));
            mo.hold();
            awaitCond(() -> moCb.heldCount.get() == 1, "MO held");

            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(1, RilImsWire.CALL_STATE_ACTIVE, false, "10010", "Codec=EVS_WB", null));
            mo.resume();
            awaitCond(() -> moCb.resumedCount.get() == 1, "MO resumed");
            check(moCb.initiatedCount.get() == 1, "resume did not duplicate onInitiated");

            // DTMF burst + continuous + SuppSvcNotification remote hold/resume
            CountDownLatch dtmfDone = new CountDownLatch(1);
            mo.sendDtmf('5', dtmfDone::countDown);
            check(dtmfDone.await(2, TimeUnit.SECONDS), "DTMF completed");
            mo.startDtmf('*');
            mo.stopDtmf();

            srv.sendUnsol(RilImsWire.UNSOL_SUPP_SVC_NOTIFICATION,
                    new RilImsWire.ProtoWriter().varint(1, 1).varint(2, 2).varint(6, 1).toByteArray());
            srv.sendUnsol(RilImsWire.UNSOL_SUPP_SVC_NOTIFICATION,
                    new RilImsWire.ProtoWriter().varint(1, 1).varint(2, 3).varint(6, 1).toByteArray());
            awaitCond(() -> moCb.holdReceivedCount.get() == 1 && moCb.resumeReceivedCount.get() == 1,
                    "remote hold/resume notifications");

            // Remote hangup: call disappears, REQ_5 returns CALL_FAIL_NORMAL (16) -> 510
            srv.lastFailCause = RilImsWire.CALL_FAIL_NORMAL;
            srv.activeCallsPayload = new byte[0];
            srv.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            awaitCond(() -> moCb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED_BY_REMOTE,
                    "MO remote hangup -> 510");

            // 3. MO cancel before bind -> REQ_8 -> onInitiatedFailed(501) so ImsPhoneCallTracker clears mPendingMO
            RecordingCallbacks cancelCb = new RecordingCallbacks();
            CallStateEngine.SessionHandle moCancel = engine.createOutgoingSession();
            moCancel.setCallbacks(cancelCb);
            srv.dialDelayMs = 150L;
            moCancel.startOutgoing("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            moCancel.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            awaitCond(() -> cancelCb.initFailedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED,
                    "MO cancel before bind -> onInitiatedFailed(501) to clear mPendingMO");
            check(cancelCb.initFailedCount.get() == 1 && cancelCb.terminatedCount.get() == 0,
                    "MO cancel before bind fires only onInitiatedFailed once");
            srv.dialDelayMs = 0L;

            // 4. MO dial failure -> REQ_5 returns CALL_FAIL_USER_BUSY (501) -> SIP_BUSY (338)
            RecordingCallbacks busyCb = new RecordingCallbacks();
            CallStateEngine.SessionHandle moBusy = engine.createOutgoingSession();
            moBusy.setCallbacks(busyCb);
            srv.nextDialRilError = 2;
            srv.lastFailCause = RilImsWire.CALL_FAIL_USER_BUSY;
            moBusy.startOutgoing("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            awaitCond(() -> busyCb.initFailedReason.get() == RilImsWire.IMS_REASON_SIP_BUSY,
                    "MO busy -> 338");

            // 5. MT incoming call with TOA=145 + CLIP=0 -> verify getNumberOir()==2 & "+86..." -> accept -> active -> local hangup
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProtoFull(
                            2, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_INTERNATIONAL,
                            true, "861861" + "2345678", RilImsWire.RIL_CLIP_ALLOWED,
                            "", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
            srv.sendUnsol(RilImsWire.UNSOL_CALL_RING, new byte[0]);
            awaitCond(() -> incomingHandles.size() == 1, "MT incoming created");
            CallStateEngine.SessionHandle mt1 = incomingHandles.get(0);
            check(mt1.isIncoming(), "mt1 isIncoming=true");
            check(("+861861" + "2345678").equals(mt1.getPeerNumber()), "mt1 peerNumber=+861861" + "2345678");
            check(mt1.getNumberOir() == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                    "mt1 numberOir == OIR_PRESENTATION_NOT_RESTRICTED (2)");
            check(mt1.getNameOir() == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                    "mt1 nameOir == OIR_PRESENTATION_NOT_RESTRICTED (2)");

            RecordingCallbacks mt1Cb = new RecordingCallbacks();
            mt1.setCallbacks(mt1Cb);

            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProtoFull(
                            2, RilImsWire.CALL_STATE_ACTIVE, RilImsWire.TOA_INTERNATIONAL,
                            true, "861861" + "2345678", RilImsWire.RIL_CLIP_ALLOWED,
                            "", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
            mt1.acceptIncoming();
            awaitCond(() -> mt1Cb.initiatedCount.get() == 1, "MT accepted -> ACTIVE");
            check(mt1.getNumberOir() == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                    "mt1 numberOir preserved across ACTIVE");

            srv.activeCallsPayload = new byte[0];
            mt1.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            awaitCond(() -> mt1Cb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED,
                    "MT local hangup -> 501");

            // 6. MT incoming call with delayed mid-ring Caller ID update -> local decline -> REQ_4(502) -> onTerminated(143)
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProtoFull(
                            3, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_UNKNOWN,
                            true, "", RilImsWire.RIL_CLIP_UNKNOWN,
                            "", RilImsWire.RIL_CLIP_UNKNOWN, "Codec=AMR_WB", null));
            srv.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            awaitCond(() -> incomingHandles.size() == 2, "MT #2 incoming created");
            CallStateEngine.SessionHandle mt2 = incomingHandles.get(1);
            check(mt2.getNumberOir() == RilImsWire.OIR_PRESENTATION_UNKNOWN, "mt2 initial unknown OIR=3");
            RecordingCallbacks mt2Cb = new RecordingCallbacks();
            mt2.setCallbacks(mt2Cb);

            // Second snapshot delivers real Caller ID while still INCOMING
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProtoFull(
                            3, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_UNKNOWN,
                            true, "18688" + "887777", RilImsWire.RIL_CLIP_ALLOWED,
                            "Unicom Caller", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
            srv.sendUnsol(RilImsWire.UNSOL_RESPONSE_CALL_STATE_CHANGED, new byte[0]);
            awaitCond(() -> ("18688" + "887777").equals(mt2Cb.lastProfileNumber.get())
                    && mt2.getNumberOir() == RilImsWire.OIR_PRESENTATION_NOT_RESTRICTED,
                    "MT #2 mid-ring Caller ID updated to OIR=2");
            check("Unicom Caller".equals(mt2.getPeerName()), "MT #2 mid-ring CNAP updated");

            byte[] stillRinging = srv.activeCallsPayload;
            mt2.rejectIncoming(RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE);
            awaitCond(() -> mt2Cb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "MT decline -> onTerminated(143) so ImsPhoneCallTracker disconnects mRingingCall");
            check(mt2Cb.terminatedCount.get() == 1 && mt2Cb.initFailedCount.get() == 0,
                    "MT decline fires onTerminated once and never onInitiatedFailed");
            check(mt2Cb.terminatedExtra.get() == RilImsWire.CALL_FAIL_USER_REJECT,
                    "MT decline carries CALL_FAIL_USER_REJECT extra");
            int incomingCount = incomingHandles.size();
            mt2.close();
            engine.onCallListSnapshot(RilImsWire.decodeCallList(stillRinging), true);
            check(incomingHandles.size() == incomingCount, "stale rejected MT does not ring again");
            check(engine.hasLiveCalls(), "hasLiveCalls stays true while rejected index awaits modem teardown");
            srv.activeCallsPayload = new byte[0];
            client.requestCallSync();
            awaitCond(() -> !engine.hasLiveCalls(), "hasLiveCalls returns false once modem removes rejected MT");
            engine.onCallListSnapshot(RilImsWire.decodeCallList(stillRinging), false);
            check(incomingHandles.size() == incomingCount + 1, "modem can reuse index after removing rejected MT");
            CallStateEngine.SessionHandle retry = incomingHandles.get(incomingCount);
            RecordingCallbacks retryCb = new RecordingCallbacks();
            retry.setCallbacks(retryCb);
            srv.nextHangupRilError = 2;
            retry.rejectIncoming(RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE);
            awaitCond(() -> retryCb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "failed reject completes old framework session via onTerminated(143)");
            check(retryCb.terminatedCount.get() == 1 && retryCb.initFailedCount.get() == 0,
                    "failed reject fires onTerminated once and never onInitiatedFailed");
            engine.onCallListSnapshot(RilImsWire.decodeCallList(stillRinging), false);
            check(incomingHandles.size() == incomingCount + 2, "failed reject permits modem's still-ringing call");

            // 7. Reject where CALL_STATE_END arrives before HANGUP reply + distinct caller reusing rejected index
            CallStateEngine.SessionHandle mt3 = incomingHandles.get(incomingCount + 1);
            RecordingCallbacks mt3Cb = new RecordingCallbacks();
            mt3.setCallbacks(mt3Cb);
            mt3.rejectIncoming(RilImsWire.IMS_REASON_SIP_BUSY);
            byte[] mt3End = buildCallListPayload(
                    buildSingleCallProtoFull(
                            3, RilImsWire.CALL_STATE_END, RilImsWire.TOA_UNKNOWN,
                            true, "18688" + "887777", RilImsWire.RIL_CLIP_ALLOWED,
                            "Unicom Caller", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", RilImsWire.CALL_FAIL_NORMAL));
            engine.onCallListSnapshot(RilImsWire.decodeCallList(mt3End), false);
            awaitCond(() -> mt3Cb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "MT reject + early CALL_STATE_END -> onTerminated(143)");
            Thread.sleep(60L);
            check(mt3Cb.terminatedCount.get() == 1 && mt3Cb.initFailedCount.get() == 0,
                    "MT reject + early END fires onTerminated exactly once");
            check(mt3Cb.terminatedExtra.get() == RilImsWire.CALL_FAIL_USER_BUSY,
                    "MT SIP_BUSY reject carries CALL_FAIL_USER_BUSY extra");

            // Reject call #4, keep stale index #4 in rejectedCallIndices, then immediately receive a different caller on #4
            byte[] callerA = buildCallListPayload(
                    buildSingleCallProtoFull(
                            4, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_UNKNOWN,
                            true, "18612" + "345678", RilImsWire.RIL_CLIP_ALLOWED,
                            "", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
            byte[] callerB = buildCallListPayload(
                    buildSingleCallProtoFull(
                            4, RilImsWire.CALL_STATE_INCOMING, RilImsWire.TOA_UNKNOWN,
                            true, "18688" + "887777", RilImsWire.RIL_CLIP_ALLOWED,
                            "", RilImsWire.RIL_CLIP_ALLOWED, "Codec=AMR_WB", null));
            srv.activeCallsPayload = callerA;
            int beforeReuseCount = incomingHandles.size();
            engine.onCallListSnapshot(RilImsWire.decodeCallList(callerA), true);
            check(incomingHandles.size() == beforeReuseCount + 1, "caller A incoming created on index 4");
            CallStateEngine.SessionHandle mtA = incomingHandles.get(beforeReuseCount);
            RecordingCallbacks mtACb = new RecordingCallbacks();
            mtA.setCallbacks(mtACb);
            mtA.rejectIncoming(RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE);
            awaitCond(() -> mtACb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "caller A rejected via onTerminated(143)");
            engine.onCallListSnapshot(RilImsWire.decodeCallList(callerB), false);
            check(incomingHandles.size() == beforeReuseCount + 2,
                    "distinct caller B reusing rejected index 4 is accepted immediately");

            // 8. Early remote disconnect BEFORE callbacks attach replays terminal notification once on setCallbacks
            CallStateEngine.SessionHandle mtB = incomingHandles.get(beforeReuseCount + 1);
            srv.activeCallsPayload = new byte[0];
            srv.lastFailCause = RilImsWire.CALL_FAIL_NORMAL;
            engine.onCallListSnapshot(Collections.emptyList(), true);
            awaitCond(mtB::isTerminatedOrInvalid, "early-disconnected MT marked terminated before callbacks attach");
            RecordingCallbacks lateMtBCb = new RecordingCallbacks();
            mtB.setCallbacks(lateMtBCb);
            check(lateMtBCb.terminatedCount.get() == 1 && lateMtBCb.initFailedCount.get() == 0,
                    "late setCallbacks replays missed MT termination exactly once");
            check(lateMtBCb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED_BY_REMOTE,
                    "late setCallbacks preserves remote termination reason 510");

            // 9. Stale in-flight ALERTING/ACTIVE snapshot after local terminate() must NOT resurrect session
            CallStateEngine.SessionHandle moHang = engine.createOutgoingSession();
            RecordingCallbacks moHangCb = new RecordingCallbacks();
            moHang.setCallbacks(moHangCb);
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(5, RilImsWire.CALL_STATE_DIALING, false, "10010", "Codec=AMR_WB", null));
            moHang.startOutgoing("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            awaitCond(() -> moHangCb.progressingCount.get() == 1 && moHang.getCallIndex() == 5,
                    "MO #5 bound in DIALING");
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(5, RilImsWire.CALL_STATE_ALERTING, false, "10010", "Codec=AMR_WB", null));
            moHang.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            check(moHang.getSessionState() == CallStateEngine.SESSION_STATE_TERMINATING,
                    "MO #5 stays TERMINATING immediately after terminate()");
            engine.onCallListSnapshot(RilImsWire.decodeCallList(srv.activeCallsPayload), false);
            check(moHang.getSessionState() == CallStateEngine.SESSION_STATE_TERMINATING
                    && moHangCb.progressingCount.get() == 1 && moHangCb.initiatedCount.get() == 0,
                    "stale ALERTING snapshot after local hangup does not resurrect call or emit callbacks");
            // Direction reuse on index 5: new MT call replaces stale hanging-up MO #5
            byte[] newMtOn5 = buildCallListPayload(
                    buildSingleCallProto(5, RilImsWire.CALL_STATE_INCOMING, true, "18699" + "990000", "Codec=AMR_WB", null));
            int beforeSwap = incomingHandles.size();
            srv.activeCallsPayload = newMtOn5;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(newMtOn5), false);
            check(moHangCb.terminatedCount.get() == 1 && moHangCb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED,
                    "reused index 5 cleanly terminates superseded MO session");
            check(incomingHandles.size() == beforeSwap + 1,
                    "reused index 5 immediately dispatches new MT incoming call");

            // 10. UNSOL_RADIO_STATE_CHANGED(RADIO_STATE_UNAVAILABLE) terminates active MT without socket drop
            CallStateEngine.SessionHandle mtRadio = incomingHandles.get(beforeSwap);
            RecordingCallbacks mtRadioCb = new RecordingCallbacks();
            mtRadio.setCallbacks(mtRadioCb);
            srv.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_UNAVAILABLE).toByteArray());
            awaitCond(() -> mtRadioCb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_IMS_SERVICE_DOWN,
                    "UNSOL RADIO_STATE_UNAVAILABLE terminates active MT cleanly");
            check(mtRadioCb.terminatedCount.get() == 1 && mtRadioCb.initFailedCount.get() == 0,
                    "radio unavailable fires onTerminated once");
            srv.activeCallsPayload = new byte[0];
            srv.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_ON).toByteArray());
            awaitCond(engine::isVoiceImsReady, "IMS recovers after RADIO_STATE_ON");

            // 11. Local hangup retry + forced watchdog termination + REQ_6 error cleanup + dropped REQ_6 timeout recovery
            engine.setTimeoutsForTest(120L, 180L, 60L, 160L, 250L);
            client.setRequestTimeoutMsForTest(120L);
            byte[] stuckActive = buildCallListPayload(
                    buildSingleCallProto(6, RilImsWire.CALL_STATE_INCOMING, true, "18677" + "776666", "Codec=AMR_WB", null));
            int beforeWatchdog = incomingHandles.size();
            srv.activeCallsPayload = stuckActive;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(stuckActive), true);
            CallStateEngine.SessionHandle mtStuck = incomingHandles.get(beforeWatchdog);
            RecordingCallbacks mtStuckCb = new RecordingCallbacks();
            mtStuck.setCallbacks(mtStuckCb);
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(6, RilImsWire.CALL_STATE_ACTIVE, true, "18677" + "776666", "Codec=AMR_WB", null));
            mtStuck.acceptIncoming();
            awaitCond(() -> mtStuckCb.initiatedCount.get() == 1, "MT #6 answered -> ACTIVE");
            int hangupCountBefore = srv.countRequest(RilImsWire.REQ_HANGUP);
            mtStuck.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            // Modem refuses to clear call #6: safety tick retries HANGUP then force-terminates framework session
            awaitCond(() -> {
                engine.onSafetyTick();
                return mtStuckCb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED;
            }, "stuck active hangup force-terminates via safety watchdog");
            check(srv.countRequest(RilImsWire.REQ_HANGUP) >= hangupCountBefore + 2,
                    "safety watchdog retries REQ_HANGUP before forced termination");

            // Dropped REQ_GET_CURRENT_CALLS reply is reaped by request timeout and does NOT wedge callSyncInFlight
            srv.activeCallsPayload = new byte[0];
            srv.dropNextGetCallsReply = true;
            int req6BeforeDrop = srv.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS);
            client.requestCallSync();
            awaitCond(() -> srv.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS) >= req6BeforeDrop + 1,
                    "dropped REQ_6 sent");
            Thread.sleep(220L);
            int req6AfterReap = srv.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS);
            client.requestCallSync();
            awaitCond(() -> srv.countRequest(RilImsWire.REQ_GET_CURRENT_CALLS) >= req6AfterReap + 1,
                    "subsequent requestCallSync succeeds after dropped REQ_6 reaped");

            // Reject reason mapping: LOW_BATTERY -> 503, BLACKLISTED -> 504
            byte[] mtBatPayload = buildCallListPayload(
                    buildSingleCallProto(7, RilImsWire.CALL_STATE_INCOMING, true, "18655" + "554444", "Codec=AMR_WB", null));
            int beforeBat = incomingHandles.size();
            srv.activeCallsPayload = mtBatPayload;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(mtBatPayload), true);
            CallStateEngine.SessionHandle mtBat = incomingHandles.get(beforeBat);
            RecordingCallbacks mtBatCb = new RecordingCallbacks();
            mtBat.setCallbacks(mtBatCb);
            mtBat.rejectIncoming(RilImsWire.IMS_REASON_LOW_BATTERY);
            awaitCond(() -> mtBatCb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "LOW_BATTERY reject -> onTerminated(143)");
            check(mtBatCb.terminatedExtra.get() == RilImsWire.CALL_FAIL_LOW_BATTERY,
                    "LOW_BATTERY reject maps to CALL_FAIL_LOW_BATTERY (503)");
            srv.activeCallsPayload = new byte[0];
            engine.onCallListSnapshot(Collections.emptyList(), true);

            // Pending MO timeout fires even while another call is held (non-empty call list)
            byte[] heldCall = buildCallListPayload(
                    buildSingleCallProto(8, RilImsWire.CALL_STATE_HOLDING, true, "18633" + "332222", "Codec=AMR_WB", null));
            srv.activeCallsPayload = heldCall;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(heldCall), false);
            CallStateEngine.SessionHandle mo2 = engine.createOutgoingSession();
            RecordingCallbacks mo2Cb = new RecordingCallbacks();
            mo2.setCallbacks(mo2Cb);
            srv.lastFailCause = RilImsWire.CALL_FAIL_CONGESTION;
            mo2.startOutgoing("10086", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            Thread.sleep(150L);
            engine.onCallListSnapshot(RilImsWire.decodeCallList(heldCall), true);
            awaitCond(() -> mo2Cb.initFailedCount.get() == 1,
                    "unbound 2nd MO times out via onInitiatedFailed even while call #8 is held");
            srv.activeCallsPayload = new byte[0];
            engine.onCallListSnapshot(Collections.emptyList(), true);

            // 12. REQ_GET_CURRENT_CALLS error after local hangup cleanly terminates session & rejectedIndex expires
            byte[] call9 = buildCallListPayload(
                    buildSingleCallProto(9, RilImsWire.CALL_STATE_INCOMING, true, "18611" + "112222", "Codec=AMR_WB", null));
            int beforeCall9 = incomingHandles.size();
            srv.activeCallsPayload = call9;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(call9), true);
            CallStateEngine.SessionHandle mt9 = incomingHandles.get(beforeCall9);
            RecordingCallbacks mt9Cb = new RecordingCallbacks();
            mt9.setCallbacks(mt9Cb);
            srv.activeCallsPayload = buildCallListPayload(
                    buildSingleCallProto(9, RilImsWire.CALL_STATE_ACTIVE, true, "18611" + "112222", "Codec=AMR_WB", null));
            mt9.acceptIncoming();
            awaitCond(() -> mt9Cb.initiatedCount.get() == 1, "MT #9 answered -> ACTIVE");
            mt9.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            engine.onCallSyncError(2);
            check(mt9Cb.terminatedCount.get() == 1 && mt9Cb.terminatedReason.get() == RilImsWire.IMS_REASON_USER_TERMINATED,
                    "onCallSyncError after local hangup immediately terminates session");
            check(engine.hasLiveCalls(), "rejectedIndex from hangup cleanup keeps safety poll active initially");
            Thread.sleep(280L);
            engine.onSafetyTick();
            check(!engine.hasLiveCalls(), "wedged rejectedIndex auto-expires on safety tick so idle sleep resumes");

            // 13. Duplicate rejectIncoming / late acceptIncoming / terminate after reject are ignored cleanly
            byte[] call10 = buildCallListPayload(
                    buildSingleCallProto(10, RilImsWire.CALL_STATE_INCOMING, true, "18600" + "009999", "Codec=AMR_WB", null));
            int beforeCall10 = incomingHandles.size();
            srv.activeCallsPayload = call10;
            engine.onCallListSnapshot(RilImsWire.decodeCallList(call10), true);
            CallStateEngine.SessionHandle mt10 = incomingHandles.get(beforeCall10);
            RecordingCallbacks mt10Cb = new RecordingCallbacks();
            mt10.setCallbacks(mt10Cb);
            int hBefore10 = srv.countRequest(RilImsWire.REQ_HANGUP);
            int aBefore10 = srv.countRequest(RilImsWire.REQ_ANSWER);
            mt10.rejectIncoming(RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE);
            mt10.rejectIncoming(RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE);
            mt10.acceptIncoming();
            mt10.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            awaitCond(() -> mt10Cb.terminatedReason.get() == RilImsWire.IMS_REASON_LOCAL_CALL_DECLINE,
                    "first rejectIncoming completes with onTerminated(143)");
            check(mt10Cb.terminatedCount.get() == 1, "duplicate reject/terminate fires onTerminated exactly once");
            check(srv.countRequest(RilImsWire.REQ_HANGUP) == hBefore10 + 1,
                    "duplicate reject/terminate sends REQ_HANGUP exactly once");
            check(srv.countRequest(RilImsWire.REQ_ANSWER) == aBefore10,
                    "late acceptIncoming after reject sends zero REQ_ANSWER");
            srv.activeCallsPayload = new byte[0];
            client.requestCallSync();
            awaitCond(() -> !engine.hasLiveCalls(), "call10 cleanup clears hasLiveCalls");

            check(srv.countRequest(26) == 0 && srv.countRequest(30) == 0, "zero 26/30 in CallStateEngine test");
        } finally {
            client.stop();
            srv.closeServer();
        }
    }

    private static void awaitCond(BoolSupplier cond, String desc) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 3000L;
        while (System.currentTimeMillis() < deadline) {
            if (cond.getAsBoolean()) {
                check(true, desc);
                return;
            }
            Thread.sleep(15L);
        }
        check(cond.getAsBoolean(), "Timed out waiting for: " + desc);
    }

    private interface BoolSupplier {
        boolean getAsBoolean();
    }

    private static byte[] buildStage6aVoiceLteServicePayload() {
        byte[] reg1 = new RilImsWire.ProtoWriter()
                .varint(1, RilImsWire.REG_STATE_REGISTERED)
                .toByteArray();
        byte[] accLte = new RilImsWire.ProtoWriter()
                .varint(1, RilImsWire.RADIO_TECH_LTE)
                .varint(2, RilImsWire.STATUS_ENABLED)
                .fixed32(3, 0)
                .bytes(4, reg1)
                .toByteArray();
        byte[] voiceSvc = new RilImsWire.ProtoWriter()
                .varint(1, 1)
                .varint(2, 0)
                .varint(3, RilImsWire.IMS_CALL_TYPE_VOICE)
                .varint(4, RilImsWire.STATUS_ENABLED)
                .bytes(7, accLte)
                .toByteArray();
        return new RilImsWire.ProtoWriter().bytes(2, voiceSvc).toByteArray();
    }

    private static byte[] buildCallListPayload(byte[]... calls) {
        RilImsWire.ProtoWriter w = new RilImsWire.ProtoWriter();
        for (byte[] c : calls) {
            w.bytes(2, c);
        }
        return w.toByteArray();
    }

    private static byte[] buildSingleCallProto(
            int index, int state, boolean isMt, String number, String extraKv, Integer failCause) {
        return buildSingleCallProtoFull(
                index, state, RilImsWire.TOA_UNKNOWN, isMt,
                number, RilImsWire.RIL_CLIP_ALLOWED, "", RilImsWire.RIL_CLIP_ALLOWED, extraKv, failCause);
    }

    private static byte[] buildSingleCallProtoFull(
            int index,
            int state,
            int toa,
            boolean isMt,
            String number,
            int np,
            String name,
            int cp,
            String extraKv,
            Integer failCause) {
        RilImsWire.ProtoWriter details = new RilImsWire.ProtoWriter()
                .varint(1, RilImsWire.IMS_CALL_TYPE_VOICE)
                .varint(2, RilImsWire.IMS_CALL_DOMAIN_PS);
        if (extraKv != null) {
            details.fixed32(3, 1).string(4, extraKv);
        }
        RilImsWire.ProtoWriter call = new RilImsWire.ProtoWriter()
                .varint(1, state)
                .fixed32(2, index)
                .fixed32(3, toa)
                .varint(4, 0)
                .varint(5, isMt ? 1 : 0)
                .varint(7, 1)
                .string(9, number)
                .fixed32(10, np)
                .string(11, name)
                .fixed32(12, cp)
                .bytes(13, details.toByteArray());
        if (failCause != null) {
            call.bytes(14, new RilImsWire.ProtoWriter().varint(1, failCause).toByteArray());
        }
        return call.toByteArray();
    }

    private static final class RecordingCallbacks implements CallStateEngine.SessionCallbacks {
        final AtomicInteger progressingCount = new AtomicInteger();
        final AtomicInteger initiatedCount = new AtomicInteger();
        final AtomicInteger heldCount = new AtomicInteger();
        final AtomicInteger holdFailedCount = new AtomicInteger();
        final AtomicInteger resumedCount = new AtomicInteger();
        final AtomicInteger resumeFailedCount = new AtomicInteger();
        final AtomicInteger holdReceivedCount = new AtomicInteger();
        final AtomicInteger resumeReceivedCount = new AtomicInteger();
        final AtomicInteger suppSvcCount = new AtomicInteger();
        final AtomicInteger lastAudioQuality = new AtomicInteger(-1);
        final AtomicInteger lastAudioDirection = new AtomicInteger(-1);
        final AtomicInteger initFailedReason = new AtomicInteger(-1);
        final AtomicInteger initFailedCount = new AtomicInteger();
        final AtomicInteger terminatedReason = new AtomicInteger(-1);
        final AtomicInteger terminatedExtra = new AtomicInteger(-1);
        final AtomicInteger terminatedCount = new AtomicInteger();
        final AtomicReference<String> lastProfileNumber = new AtomicReference<>("");

        @Override
        public void onCallProfileUpdated(
                String number, int np, String name, int cp, int aq, int ad, boolean mpty) {
            lastProfileNumber.set(number);
            lastAudioQuality.set(aq);
            lastAudioDirection.set(ad);
        }

        @Override
        public void onProgressing(int audioQuality, int audioDirection) {
            lastAudioQuality.set(audioQuality);
            lastAudioDirection.set(audioDirection);
            progressingCount.incrementAndGet();
        }

        @Override
        public void onInitiated(int audioQuality) {
            lastAudioQuality.set(audioQuality);
            initiatedCount.incrementAndGet();
        }

        @Override
        public void onInitiatedFailed(int imsReasonCode, int vendorExtraCode, String message) {
            initFailedReason.set(imsReasonCode);
            initFailedCount.incrementAndGet();
        }

        @Override
        public void onTerminated(int imsReasonCode, int vendorExtraCode, String message) {
            terminatedReason.set(imsReasonCode);
            terminatedExtra.set(vendorExtraCode);
            terminatedCount.incrementAndGet();
        }

        @Override
        public void onHeld() {
            heldCount.incrementAndGet();
        }

        @Override
        public void onHoldFailed(int imsReasonCode, int vendorExtraCode, String message) {
            holdFailedCount.incrementAndGet();
        }

        @Override
        public void onHoldReceived() {
            holdReceivedCount.incrementAndGet();
        }

        @Override
        public void onResumed() {
            resumedCount.incrementAndGet();
        }

        @Override
        public void onResumeFailed(int imsReasonCode, int vendorExtraCode, String message) {
            resumeFailedCount.incrementAndGet();
        }

        @Override
        public void onResumeReceived() {
            resumeReceivedCount.incrementAndGet();
        }

        @Override
        public void onMultipartyStateChanged(boolean isMultiparty) { }

        @Override
        public void onSuppServiceReceived(RilImsWire.SuppSvcInfo info) {
            suppSvcCount.incrementAndGet();
        }
    }

    private static final class TimeoutQueueStream {
        private final LinkedBlockingQueue<Integer> q = new LinkedBlockingQueue<>();
        private volatile int timeoutMs = 1000;
        private final AtomicBoolean closed = new AtomicBoolean(false);
        private boolean wakeRequested;

        synchronized boolean awaitInput(int ms) throws IOException {
            long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(ms);
            while (q.isEmpty() && !wakeRequested) {
                long remaining = deadline - System.nanoTime();
                if (remaining <= 0L) return false;
                try {
                    TimeUnit.NANOSECONDS.timedWait(this, remaining);
                } catch (InterruptedException ex) {
                    Thread.currentThread().interrupt();
                    throw new IOException("interrupted", ex);
                }
            }
            wakeRequested = false;
            return !q.isEmpty();
        }

        synchronized void wakeReader() {
            wakeRequested = true;
            notifyAll();
        }

        void setSoTimeout(int ms) {
            this.timeoutMs = Math.max(10, ms);
        }

        synchronized void close() {
            if (closed.compareAndSet(false, true)) {
                q.offer(-1);
                notifyAll();
            }
        }

        final InputStream in = new InputStream() {
            @Override
            public int read() throws IOException {
                try {
                    Integer v = q.poll(timeoutMs, TimeUnit.MILLISECONDS);
                    if (v == null) {
                        throw new SocketTimeoutException("timed out");
                    }
                    if (v == -1) {
                        q.offer(-1);
                        return -1;
                    }
                    return v & 0xff;
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    throw new IOException("interrupted", ie);
                }
            }

            @Override
            public int read(byte[] b, int off, int len) throws IOException {
                if (len == 0) return 0;
                int first = read();
                if (first < 0) return -1;
                b[off] = (byte) first;
                int count = 1;
                while (count < len) {
                    Integer next = q.peek();
                    if (next == null || next == -1) break;
                    Integer taken = q.poll();
                    if (taken == null || taken == -1) {
                        if (taken != null) q.offer(-1);
                        break;
                    }
                    b[off + count++] = (byte) (taken & 0xff);
                }
                return count;
            }
        };

        final OutputStream out = new OutputStream() {
            @Override
            public void write(int b) throws IOException {
                if (closed.get()) throw new IOException("stream closed");
                q.offer(b & 0xff);
                synchronized (TimeoutQueueStream.this) {
                    TimeoutQueueStream.this.notifyAll();
                }
            }

            @Override
            public void write(byte[] b, int off, int len) throws IOException {
                if (closed.get()) throw new IOException("stream closed");
                for (int i = 0; i < len; i++) {
                    q.offer(b[off + i] & 0xff);
                }
                synchronized (TimeoutQueueStream.this) {
                    TimeoutQueueStream.this.notifyAll();
                }
            }
        };
    }

    private static final class FakeRildServer {
        private final int uid;
        private final int pid;
        private final TimeoutQueueStream clientToServer = new TimeoutQueueStream();
        private final TimeoutQueueStream serverToClient = new TimeoutQueueStream();
        private final List<Integer> receivedReqIds = Collections.synchronizedList(new ArrayList<>());
        private final AtomicBoolean open = new AtomicBoolean(true);
        private Thread thread;

        volatile byte[] activeCallsPayload = new byte[0];
        volatile int nextHangupRilError = 0;
        volatile int regStateToReturn = RilImsWire.REG_STATE_REGISTERED;
        volatile int lastFailCause = RilImsWire.CALL_FAIL_NORMAL;
        volatile int nextDialRilError = 0;
        volatile long req1DelayMs = 0L;
        volatile long req6DelayMs = 0L;
        volatile long dialDelayMs = 0L;
        volatile boolean dropDialReply;
        volatile boolean dropNextGetCallsReply;
        boolean sendInitialRadioState = true;
        volatile int clientAwaitTimeoutMs;

        FakeRildServer(int uid, int pid) {
            this.uid = uid;
            this.pid = pid;
        }

        void start() {
            thread = new Thread(this::serveLoop, "fake-rild-" + pid);
            thread.setDaemon(true);
            thread.start();
        }

        RilImsCoreClient.SocketTransport transport() {
            return new RilImsCoreClient.SocketTransport() {
                @Override
                public void connect() throws IOException {
                    if (open.get() && uid == 1001 && sendInitialRadioState) {
                        // Match real Passport & Priv libril-qc-qmi-1.so: emit UNSOL 213 with literal 10 (RADIO_STATE_ON)
                        sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                                new RilImsWire.ProtoWriter().varint(1, 10).toByteArray());
                    }
                }

                @Override
                public int peerUid() {
                    return uid;
                }

                @Override
                public int peerPid() {
                    return pid;
                }

                @Override
                public InputStream inputStream() {
                    return serverToClient.in;
                }

                @Override
                public OutputStream outputStream() {
                    return clientToServer.out;
                }

                @Override
                public byte[] readFrame(InputStream in, int timeoutMs) throws IOException {
                    clientAwaitTimeoutMs = timeoutMs;
                    return serverToClient.awaitInput(timeoutMs) ? RilImsWire.readFrame(in) : null;
                }

                @Override
                public void wakeReader() {
                    serverToClient.wakeReader();
                }

                @Override
                public void close() {
                    closeServer();
                }
            };
        }

        int countRequest(int reqId) {
            int n = 0;
            synchronized (receivedReqIds) {
                for (int id : receivedReqIds) {
                    if (id == reqId) n++;
                }
            }
            return n;
        }

        synchronized void sendUnsol(int unsolId, byte[] payload) throws IOException {
            byte[] wire = RilImsWire.encodeFrame(0xffffffff, RilImsWire.MSG_TYPE_UNSOL_RESPONSE, unsolId, 0, payload);
            serverToClient.out.write(wire);
        }

        private synchronized void sendSolicited(int token, int reqId, int error, byte[] payload) throws IOException {
            byte[] wire = RilImsWire.encodeFrame(token, RilImsWire.MSG_TYPE_RESPONSE, reqId, error, payload);
            serverToClient.out.write(wire);
        }

        void closeServer() {
            if (open.compareAndSet(true, false)) {
                clientToServer.close();
                serverToClient.close();
                if (thread != null) thread.interrupt();
            }
        }

        private void serveLoop() {
            try {
                while (open.get()) {
                    byte[] raw = RilImsWire.receiveRawFrameOrNull(
                            clientToServer.in, clientToServer::setSoTimeout, 200, 1000);
                    if (raw == null) continue;
                    RilImsWire.Frame req = RilImsWire.decodeFrame(raw);
                    receivedReqIds.add(req.id);
                    if (req.id == 26 || req.id == 30) {
                        throw new AssertionError("FORBIDDEN request sent to rild_ims0: " + req.id);
                    }
                    switch (req.id) {
                        case RilImsWire.REQ_IMS_REGISTRATION_STATE: {
                            if (req1DelayMs > 0L) Thread.sleep(req1DelayMs);
                            byte[] reg = new RilImsWire.ProtoWriter()
                                    .varint(1, regStateToReturn)
                                    .toByteArray();
                            sendSolicited(req.token, req.id, 0, reg);
                            break;
                        }
                        case RilImsWire.REQ_QUERY_SERVICE_STATUS: {
                            sendSolicited(req.token, req.id, 0, buildStage6aVoiceLteServicePayload());
                            break;
                        }
                        case RilImsWire.REQ_GET_CURRENT_CALLS: {
                            if (dropNextGetCallsReply) {
                                dropNextGetCallsReply = false;
                                break;
                            }
                            if (req6DelayMs > 0L) Thread.sleep(req6DelayMs);
                            sendSolicited(req.token, req.id, 0, activeCallsPayload);
                            break;
                        }
                        case RilImsWire.REQ_DIAL: {
                            if (dropDialReply) break;
                            if (dialDelayMs > 0L) Thread.sleep(dialDelayMs);
                            int err = nextDialRilError;
                            nextDialRilError = 0;
                            sendSolicited(req.token, req.id, err, new byte[0]);
                            break;
                        }
                        case RilImsWire.REQ_LAST_CALL_FAIL_CAUSE: {
                            byte[] fc = new RilImsWire.ProtoWriter().varint(1, lastFailCause).toByteArray();
                            sendSolicited(req.token, req.id, 0, fc);
                            break;
                        }
                        case RilImsWire.REQ_HANGUP: {
                            int error = nextHangupRilError;
                            nextHangupRilError = 0;
                            sendSolicited(req.token, req.id, error, new byte[0]);
                            break;
                        }
                        default: {
                            sendSolicited(req.token, req.id, 0, new byte[0]);
                            break;
                        }
                    }
                }
            } catch (Exception ignored) { }
        }
    }

    private static void testQmiProbeSummaryParserAndZeroPiiSanitizer() {
        String realJson = "{\"event\":\"imss_reg_mgr\",\"tag\":\"probe\",\"matched\":true,\"test_mode\":0}\n"
                + "{\"event\":\"imsa_pdp\",\"tag\":\"probe\",\"matched\":true,\"pdp_connected\":1,\"pdp_fail_code\":-1}\n"
                + "{\"event\":\"imsa_reg\",\"tag\":\"probe\",\"matched\":true,\"legacy_reg\":1,\"reg_status\":2}\n"
                + "{\"event\":\"imsa_svc\",\"tag\":\"probe\",\"matched\":true,\"sms\":2,\"sms_rat\":1,\"voip\":2,\"voip_rat\":1}\n";
        QmiProbeSummaryParser.Summary sJson = QmiProbeSummaryParser.parse(realJson);
        check(sJson.pdpConnected == 1 && sJson.regStatus == 2 && sJson.legacyReg == 1, "JSON QMI reg parsed");
        check(sJson.voip == 2 && sJson.voipRat == 1 && sJson.sms == 2 && sJson.testMode == 0, "JSON QMI svc parsed");
        check(sJson.isRegisteredVoipReady(), "JSON QMI healthy ready");

        QmiProbeSummaryParser.Summary sKv = QmiProbeSummaryParser.parse(
                "pdp_connected=1 reg_status=2 legacy_reg=1 voip=2 voip_rat=1 test_mode=0");
        check(sKv.isRegisteredVoipReady() && sKv.voipRat == 1, "key=val QMI parsed");

        QmiProbeSummaryParser.Summary sDown = QmiProbeSummaryParser.parse("{\"event\":\"imsa_pdp\",\"pdp_connected\":0}");
        check(!sDown.isRegisteredVoipReady() && sDown.regStatus == -1, "unregistered QMI is not ready");

        check("46001".equals(QmiProbeSummaryParser.sanitizeSimOperator("46001")), "Unicom PLMN allowed");
        check("46000".equals(QmiProbeSummaryParser.sanitizeSimOperator("46000,")), "Mobile PLMN comma trimmed");
        check("46011".equals(QmiProbeSummaryParser.sanitizeSimOperator(" 46011 ")), "Telecom PLMN trimmed");
        check("".equals(QmiProbeSummaryParser.sanitizeSimOperator("4600112" + "34567890")), "IMSI rejected by PLMN sanitizer");
        check("".equals(QmiProbeSummaryParser.sanitizeSimOperator("18612" + "345678")), "MSISDN rejected by PLMN sanitizer");
        check("LTE".equals(QmiProbeSummaryParser.sanitizeNetworkType("LTE")), "LTE RAT allowed");
        check("".equals(QmiProbeSummaryParser.sanitizeNetworkType("18612" + "345678")), "Digits-only rejected by RAT sanitizer");
    }

    private static void testStatusNotificationStateMachine() {
        VolteStatusNotificationLogic.SessionState st = new VolteStatusNotificationLogic.SessionState();

        // 1. Provisioning marks reboot required on boot B1 -> posts REBOOT_REQUIRED once
        VolteStatusNotificationLogic.Decision dReboot =
                VolteStatusNotificationLogic.markRebootRequired(st, "boot-1", false);
        check(dReboot.action == VolteStatusNotificationLogic.Action.POST
                        && dReboot.kind == VolteStatusNotificationLogic.Kind.REBOOT_REQUIRED
                        && dReboot.title.contains("请重启手机"),
                "deploy marks REBOOT_REQUIRED notification");
        st = dReboot.nextState;

        // Even if IMS appears temporarily healthy on boot-1 before reboot, REBOOT_REQUIRED stays sticky until reboot
        VolteStatusNotificationLogic.Decision dStillPreReboot = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-1", false, false, true, "46001", "LTE", "wolverine", true, true, 0, false));
        check(dStillPreReboot.action == VolteStatusNotificationLogic.Action.NOOP,
                "duplicate REBOOT_REQUIRED deduplicated before reboot");
        st = dStillPreReboot.nextState;

        // 2. Reboot into boot-2: brief cold-boot SIM absent flicker at uptime=2s must NOT falsely mark hot-swap
        VolteStatusNotificationLogic.Decision dColdFlicker =
                VolteStatusNotificationLogic.onSimAbsent(st, "boot-2", 2_000L);
        st = dColdFlicker.nextState;
        check(!st.sawSimAbsentInBoot && st.pendingRebootBootToken.isEmpty(),
                "boot-2 clears pendingReboot and ignores cold-boot 2s SIM_ABSENT flicker");

        // Before settle window & before IMS registers -> quiet NOOP
        VolteStatusNotificationLogic.Decision dEarlyBoot = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46001", "LTE", "wolverine", false, false, 0, false, 4_000L));
        check(dEarlyBoot.action == VolteStatusNotificationLogic.Action.NOOP,
                "quiet during initial boot settle window");
        st = dEarlyBoot.nextState;

        // 3. IMS registers on China Unicom (46001) at t=6s -> posts ACTIVATED immediately!
        VolteStatusNotificationLogic.Decision dActiveUnicom = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46001", "LTE", "wolverine", true, false, 0, false, 6_000L));
        check(dActiveUnicom.action == VolteStatusNotificationLogic.Action.POST
                        && dActiveUnicom.kind == VolteStatusNotificationLogic.Kind.ACTIVATED
                        && dActiveUnicom.title.contains("VoLTE 已激活就绪")
                        && dActiveUnicom.title.contains("中国联通"),
                "boot-2 Unicom ACTIVATED notification posted");
        st = dActiveUnicom.nextState;

        // 4. Routine mid-day elevator signal drop & recovery in boot-2 must NOT spam again!
        VolteStatusNotificationLogic.Decision dElevatorDrop = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46001", "EDGE", "wolverine", false, true, 0, false, 300_000L));
        check(dElevatorDrop.action == VolteStatusNotificationLogic.Action.NOOP,
                "mid-day signal drop after activation does not spam");
        st = dElevatorDrop.nextState;

        VolteStatusNotificationLogic.Decision dElevatorRecover = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46001", "LTE", "wolverine", true, true, 0, false, 360_000L));
        check(dElevatorRecover.action == VolteStatusNotificationLogic.Action.NOOP,
                "mid-day signal recovery after activation does not re-spam");
        st = dElevatorRecover.nextState;

        // 5. Hot SIM swap in boot-2: eject Unicom -> insert China Telecom (46011), unregistered at 26s -> SIM_SWAP_REBOOT_NEEDED
        VolteStatusNotificationLogic.Decision dHotEject =
                VolteStatusNotificationLogic.onSimAbsent(st, "boot-2", 400_000L);
        check(dHotEject.action == VolteStatusNotificationLogic.Action.CANCEL,
                "ejecting active SIM cancels previous SIM notification");
        st = dHotEject.nextState;

        VolteStatusNotificationLogic.Decision dHotSwapPending = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46011", "LTE", "wolverine", false, true, 0, false, 430_000L));
        check(dHotSwapPending.action == VolteStatusNotificationLogic.Action.POST
                        && dHotSwapPending.kind == VolteStatusNotificationLogic.Kind.SIM_SWAP_REBOOT_NEEDED
                        && dHotSwapPending.title.contains("检测到已换卡")
                        && dHotSwapPending.body.contains("中国电信 (46011)"),
                "hot-swapped Telecom SIM advises reboot if unregistered after settle window");
        st = dHotSwapPending.nextState;

        // If Telecom hot-swap subsequently registers at 445s -> upgrades notification to SIM Swapped ACTIVATED!
        VolteStatusNotificationLogic.Decision dHotSwapSuccess = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-2", false, false, true, "46011", "LTE", "wolverine", true, true, 0, false, 445_000L));
        check(dHotSwapSuccess.action == VolteStatusNotificationLogic.Action.POST
                        && dHotSwapSuccess.kind == VolteStatusNotificationLogic.Kind.ACTIVATED
                        && dHotSwapSuccess.title.contains("换卡成功")
                        && dHotSwapSuccess.title.contains("中国电信"),
                "hot-swapped Telecom SIM upgrades to ACTIVATED when registered");
        st = dHotSwapSuccess.nextState;

        // 6. Cold boot-3 with China Mobile (46000) in TDD-only area (EDGE) -> explains FDD B3/B8, then upgrades on LTE!
        VolteStatusNotificationLogic.Decision dCmccEdge = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-3", false, false, true, "46000", "EDGE", "wolverine", false, true, 0, false, 30_000L));
        check(dCmccEdge.action == VolteStatusNotificationLogic.Action.POST
                        && dCmccEdge.kind == VolteStatusNotificationLogic.Kind.AWAITING_4G_LTE
                        && dCmccEdge.body.contains("FDD B3/B8"),
                "China Mobile on EDGE explains Passport FDD B3/B8 hardware band requirement");
        st = dCmccEdge.nextState;

        VolteStatusNotificationLogic.Decision dCmccLteEn = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-3", false, false, true, "46000", "LTE", "wolverine", true, true, 0, true, 50_000L));
        check(dCmccLteEn.action == VolteStatusNotificationLogic.Action.POST
                        && dCmccLteEn.kind == VolteStatusNotificationLogic.Kind.ACTIVATED
                        && dCmccLteEn.title.contains("VoLTE Active & Ready · China Mobile"),
                "China Mobile catching FDD LTE upgrades notification to Active (English)");
        st = dCmccLteEn.nextState;

        // 7. Rollback bootstrapDisabled -> cancels cleanly
        VolteStatusNotificationLogic.Decision dRollback = VolteStatusNotificationLogic.evaluate(
                st,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-3", true, false, true, "46000", "LTE", "wolverine", false, true, 1, true, 60_000L));
        check(dRollback.action == VolteStatusNotificationLogic.Action.CANCEL,
                "rollback bootstrapDisabled cancels active notification");

        // 8. China Telecom (46003/46011) wolverine libril fallback_thread alignment invariants (mode 9 + fb="9")
        check(VolteStatusNotificationLogic.isChinaTelecom("46011")
                        && VolteStatusNotificationLogic.isChinaTelecom("46003")
                        && !VolteStatusNotificationLogic.isChinaTelecom("46001")
                        && !VolteStatusNotificationLogic.isChinaTelecom("46000"),
                "isChinaTelecom identifies 46003/46011 only");
        check("9".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("wolverine", "46011"))
                        && "9".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("oslo", "46011"))
                        && "9".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("wichita", "46003"))
                        && "9".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("keian", "46011"))
                        && "9".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("wseries", "46011"))
                        && "".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("oslo", "46001"))
                        && "".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("wolverine", "46001"))
                        && "".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("klte", "46011"))
                        && "".equals(VolteStatusNotificationLogic.targetWolverineFallbackModeProp("shamu", "46011")),
                "targetWolverineFallbackModeProp sets 9 for all Passport wseries variants + China Telecom only");
        VolteStatusNotificationLogic.Decision dOsloCmccEdge = VolteStatusNotificationLogic.evaluate(
                new VolteStatusNotificationLogic.SessionState(),
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-oslo", false, false, true, "46000", "EDGE", "oslo", false, true, 0, false, 30_000L));
        check(dOsloCmccEdge.action == VolteStatusNotificationLogic.Action.POST
                        && dOsloCmccEdge.kind == VolteStatusNotificationLogic.Kind.AWAITING_4G_LTE
                        && dOsloCmccEdge.body.contains("FDD B3/B8"),
                "Passport Silver Edition (oslo) on China Mobile EDGE also explains FDD B3/B8 requirement");
        long globalBitmask = 32768L | 4L | 4096L | 64L | 8L | 16L | 32L; // GSM|UMTS|LTE|1xRTT|CDMA|EVDO
        check(VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                        "wolverine", "46011", 10, globalBitmask, ""),
                "China Telecom 46011 on stock mode 10 / empty fallback requires alignment");
        check(VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                        "wolverine", "46011", 11, VolteStatusNotificationLogic.BITMASK_LTE_ONLY, ""),
                "China Telecom 46011 on legacy LTE_ONLY (11/266240) migrates to mode 9 + fb=9");
        check(VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                        "wolverine", "46011", 9, VolteStatusNotificationLogic.BITMASK_LTE_GSM_WCDMA, ""),
                "China Telecom 46011 with mode 9 but empty persist.radio.fallbackmode still aligns fb=9");
        check(!VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                        "wolverine", "46011", 9, VolteStatusNotificationLogic.BITMASK_LTE_GSM_WCDMA, "9")
                        && !VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                                "wolverine", "46011", 9, 54151L, "9"),
                "China Telecom 46011 on mode 9 + LTE_GSM_WCDMA (316295/54151) + fb=9 is idempotent");
        check(!VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                        "wolverine", "46001", 10, globalBitmask, "")
                        && !VolteStatusNotificationLogic.needsChinaTelecomWolverineAlignment(
                                "shamu", "46011", 10, globalBitmask, ""),
                "China Unicom 46001 and non-wolverine devices never force wolverine fallbackmode");

        // 9. Package replacement (pm install -r / upgrade-apk) clears wiped shade flags and re-posts cleanly once
        VolteStatusNotificationLogic.SessionState stPkgBase = new VolteStatusNotificationLogic.SessionState();
        VolteStatusNotificationLogic.Decision dPkgAct = VolteStatusNotificationLogic.evaluate(
                stPkgBase,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-9", false, false, true, "46011", "LTE", "wolverine", true, false, 0, false, 8_000L));
        check(dPkgAct.action == VolteStatusNotificationLogic.Action.POST
                        && dPkgAct.kind == VolteStatusNotificationLogic.Kind.ACTIVATED,
                "initial China Telecom ACTIVATED posted");
        VolteStatusNotificationLogic.SessionState stAfterInstallR =
                VolteStatusNotificationLogic.onPackageReplaced(dPkgAct.nextState, "boot-9");
        check(!stAfterInstallR.notifiedActivatedInSession && stAfterInstallR.lastPostedFingerprint.isEmpty(),
                "onPackageReplaced clears wiped shade flags");
        VolteStatusNotificationLogic.Decision dRepost = VolteStatusNotificationLogic.evaluate(
                stAfterInstallR,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-9", false, false, true, "46011", "LTE", "wolverine", true, false, 0, false, 12_000L));
        check(dRepost.action == VolteStatusNotificationLogic.Action.POST
                        && dRepost.kind == VolteStatusNotificationLogic.Kind.ACTIVATED,
                "after pm install -r, live notification re-posts cleanly once");

        // 10. Explicit-intent broadcast action whitelist & Method 4 ROM QMI probe binary path selection
        String[] allowedBroadcasts = new String[] {
            "android.telephony.action.CARRIER_CONFIG_CHANGED",
            "android.telephony.action.DEFAULT_SUBSCRIPTION_CHANGED",
            "android.intent.action.SIM_STATE_CHANGED",
            "android.intent.action.LOCKED_BOOT_COMPLETED",
            "android.intent.action.BOOT_COMPLETED",
            "android.intent.action.USER_UNLOCKED",
            "android.intent.action.MY_PACKAGE_REPLACED"
        };
        for (String act : allowedBroadcasts) {
            check(VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction(act),
                    "protected broadcast whitelisted: " + act);
        }
        check(!VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction(null)
                        && !VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction("")
                        && !VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction("org.octolab.qcom32ims.ACTION_ADMIN")
                        && !VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction("android.intent.action.VIEW")
                        && !VolteStatusNotificationLogic.isAllowedBootstrapBroadcastAction("com.untrusted.SPOOF_BOOTSTRAP"),
                "non-protected or spoofed explicit broadcast actions rejected");

        check("/data/app/~~abc/org.octolab.qcom32ims/lib/arm/libimsa_probe.so".equals(
                        QmiProbeSummaryParser.selectProbeBinaryPath(
                                "/data/app/~~abc/org.octolab.qcom32ims/lib/arm",
                                new String[] {
                                    "/data/app/~~abc/org.octolab.qcom32ims/lib/arm/libimsa_probe.so",
                                    "/system_ext/bin/libimsa_probe.so"
                                })),
                "standalone APK prefers extracted nativeLibraryDir libimsa_probe.so");
        check("/system_ext/bin/libimsa_probe.so".equals(
                        QmiProbeSummaryParser.selectProbeBinaryPath(
                                "/system_ext/priv-app/Qcom32VolteIms/lib/arm",
                                new String[] { "/system_ext/bin/libimsa_probe.so" })),
                "Method 4 ROM source-tree build falls back to /system_ext/bin/libimsa_probe.so");
        check("/system/bin/libimsa_probe.so".equals(
                        QmiProbeSummaryParser.selectProbeBinaryPath(
                                "/system/priv-app/Qcom32VolteIms/lib/arm",
                                new String[] { "/system/bin/libimsa_probe.so" })),
                "ROM build falls back to /system/bin/libimsa_probe.so when present");

        // 11. Post-reboot RADIO_UNAVAILABLE (sim_state == "" / modem failed to init) notification & zero-false-positive guards
        VolteStatusNotificationLogic.SessionState stRadio = new VolteStatusNotificationLogic.SessionState();
        VolteStatusNotificationLogic.Decision dRadioEarly = VolteStatusNotificationLogic.evaluate(
                stRadio,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-radio", false, false, false, "", "", "wolverine", false, true, -1, false, 30_000L, true));
        check(dRadioEarly.action == VolteStatusNotificationLogic.Action.NOOP,
                "radioUnavailable before 50s uptime stays quiet to avoid false positives during slow boot");

        VolteStatusNotificationLogic.Decision dRadioAirplane = VolteStatusNotificationLogic.evaluate(
                stRadio,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-radio", false, false, false, "", "", "wolverine", false, true, -1, false, 60_000L, false));
        check(dRadioAirplane.action == VolteStatusNotificationLogic.Action.NOOP,
                "airplane mode or PIN-locked SIM (radioUnavailable=false) stays quiet");

        VolteStatusNotificationLogic.Decision dRadioAlert = VolteStatusNotificationLogic.evaluate(
                stRadio,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-radio", false, false, false, "", "", "wolverine", false, true, -1, false, 55_000L, true));
        check(dRadioAlert.action == VolteStatusNotificationLogic.Action.POST
                        && dRadioAlert.kind == VolteStatusNotificationLogic.Kind.RADIO_UNAVAILABLE
                        && dRadioAlert.title.contains("无信号")
                        && dRadioAlert.body.contains("imsqmidaemon")
                        && dRadioAlert.body.contains("AAB982"),
                "post-reboot radioUnavailable at >=50s posts actionable rollback & ROM/AAB982 guidance");
        stRadio = dRadioAlert.nextState;

        VolteStatusNotificationLogic.Decision dRadioDup = VolteStatusNotificationLogic.evaluate(
                stRadio,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-radio", false, false, false, "", "", "wolverine", false, true, -1, false, 70_000L, true));
        check(dRadioDup.action == VolteStatusNotificationLogic.Action.NOOP,
                "RADIO_UNAVAILABLE alert is deduplicated in same session");

        VolteStatusNotificationLogic.Decision dRadioRecovered = VolteStatusNotificationLogic.evaluate(
                stRadio,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-radio", false, false, true, "46001", "LTE", "wolverine", true, true, 0, false, 85_000L, false));
        check(dRadioRecovered.action == VolteStatusNotificationLogic.Action.POST
                        && dRadioRecovered.kind == VolteStatusNotificationLogic.Kind.ACTIVATED,
                "if radio subsequently recovers and registers IMS, notification upgrades to ACTIVATED");

        String xmlFn = VolteStatusNotificationLogic.buildPersistentCarrierConfigOverrideFilename(
                "com.android.carrierconfig", "TESTICCID01", 1436);
        check("carrierconfig-com.android.carrierconfig-override-TESTICCID01-1436.xml".equals(xmlFn),
                "persistent override XML filename matches Android 12 CarrierConfigLoader.getFilenameForConfig");
        String defaultPkgFn = VolteStatusNotificationLogic.buildPersistentCarrierConfigOverrideFilename(
                "", "TESTICCID01", -1);
        check("carrierconfig-com.android.carrierconfig-override-TESTICCID01--1.xml".equals(defaultPkgFn),
                "empty platform package falls back to com.android.carrierconfig");
        boolean rejectedBadIccid = false;
        try {
            VolteStatusNotificationLogic.buildPersistentCarrierConfigOverrideFilename(
                    "com.android.carrierconfig", "../escape", 1436);
        } catch (IllegalArgumentException expected) {
            rejectedBadIccid = true;
        }
        check(rejectedBadIccid, "path traversal in ICCID rejected");
    }

    private static void testV214HardeningRegressions() throws Exception {
        // 1. M5: RFC 3966 tel: URI parameter stripping & sip: emergency CSFB defense
        check("110".equals(RilImsWire.normalizeDialAddress("tel:110;phone-context=+86")),
                "tel: URI parameters stripped cleanly before emergency check");
        check("+8610010".equals(RilImsWire.normalizeDialAddress("tel:+86-10010;phone-context=ims.mnc001.mcc460")),
                "tel: URI with phone-context strips parameter text");

        // 2. M6: SDK-30 ImsReasonInfo constants & safe fail-cause mapping
        check(RilImsWire.IMS_REASON_TIMEOUT_NO_ANSWER == 202, "SDK-30 CODE_TIMEOUT_NO_ANSWER == 202");
        check(RilImsWire.IMS_REASON_SIP_SERVICE_UNAVAILABLE == 352, "SDK-30 CODE_SIP_SERVICE_UNAVAILABLE == 352");
        check(RilImsWire.mapFailCauseToImsReason(RilImsWire.CALL_FAIL_CONGESTION, 0, false) == 352,
                "CALL_FAIL_CONGESTION maps to SIP_SERVICE_UNAVAILABLE (352)");
        check(RilImsWire.mapFailCauseToImsReason(RilImsWire.CALL_FAIL_INCOMPATIBILITY_DESTINATION, 0, false) == 340,
                "INCOMPATIBILITY_DESTINATION maps to SIP_NOT_ACCEPTABLE (340)");
        check(RilImsWire.mapFailCauseToImsReason(102, 0, false) == 202,
                "Q.850 102 maps to TIMEOUT_NO_ANSWER (202), not LOCAL_ILLEGAL_STATE");
        check(RilImsWire.mapFailCauseToImsReason(111, 0, false) == 0,
                "Q.850 111 is not blindly passed through as LOCAL_POWER_OFF");
        check(RilImsWire.mapFailCauseToImsReason(325, 0, false) == 363
                        && RilImsWire.mapFailCauseToImsReason(326, 0, false) == 364,
                "emergency temp/perm failures map to 363/364");
        check(RilImsWire.mapFailCauseToImsReason(382, 0, false) == 149,
                "HO_NOT_FEASIBLE maps to 149");
        check(RilImsWire.mapFailCauseToImsReason(1012, 0, false) == 351,
                "CALL_FAIL_SIP_Error maps to 351");

        // 3. L4: Hyphenated EVS codec mapping
        check(RilImsWire.mapCodecToAudioQuality("EVS-WB") == RilImsWire.AUDIO_QUALITY_EVS_WB
                        && RilImsWire.mapCodecToAudioQuality("EVS-SWB") == RilImsWire.AUDIO_QUALITY_EVS_SWB
                        && RilImsWire.mapCodecToAudioQuality("EVS-FB") == RilImsWire.AUDIO_QUALITY_EVS_FB,
                "hyphenated EVS-WB/SWB/FB map cleanly");

        // 4. M7 & M8: RAT sanitizer, baseband sanitizer & URI PII redaction
        check("HSPA+".equals(QmiProbeSummaryParser.sanitizeNetworkType("HSPA+")), "HSPA+ accepted");
        check("CDMA - EvDo rev. A".equals(QmiProbeSummaryParser.sanitizeNetworkType("CDMA - EvDo rev. A")),
                "CDMA - EvDo rev. A accepted");
        check("".equals(QmiProbeSummaryParser.sanitizeNetworkType("LTE12345")),
                "RAT with 5+ digit run rejected");
        check(".DI.4.0.1-00158-M8974AAAAANAZM-1".equals(
                        RilImsWire.sanitizeBaseband(".DI.4.0.1-00158-M8974AAAAANAZM-1")),
                "Passport runtime baseband preserved unmangled");
        check("6.2.c2-00007-M8994FAAAANAZM-1.57690.1.60878.1".equals(
                        RilImsWire.sanitizeBaseband("6.2.c2-00007-M8994FAAAANAZM-1.57690.1.60878.1")),
                "Priv runtime baseband preserved unmangled");
        check("".equals(RilImsWire.sanitizeBaseband("12345" + "678901")),
                "numeric-only PII rejected by sanitizeBaseband");
        String redactedUri = RilImsWire.redactPii("from sip:alice@ims.example to tel:+8610010");
        check(!redactedUri.contains("alice") && !redactedUri.contains("10010")
                        && redactedUri.contains("sip:<redacted>@ims.example"),
                "redactPii redacts sip:/tel: user-parts");

        // 5. M9: Priv venice RADIO_UNAVAILABLE & unprovisioned MODEM_CONFIG_INACTIVE notification copy
        VolteStatusNotificationLogic.SessionState stVenice = new VolteStatusNotificationLogic.SessionState();
        VolteStatusNotificationLogic.Decision dVeniceRadio = VolteStatusNotificationLogic.evaluate(
                stVenice,
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-venice", false, false, false, "", "", "venice", false, true, -1, true, 55_000L, true, false));
        check(dVeniceRadio.action == VolteStatusNotificationLogic.Action.POST
                        && dVeniceRadio.kind == VolteStatusNotificationLogic.Kind.RADIO_UNAVAILABLE
                        && dVeniceRadio.body.contains("AAQ289")
                        && !dVeniceRadio.body.contains("AAB982"),
                "Priv venice RADIO_UNAVAILABLE mentions AAQ289, not AAB982");

        VolteStatusNotificationLogic.Decision dUnprov = VolteStatusNotificationLogic.evaluate(
                new VolteStatusNotificationLogic.SessionState(),
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-unprov", false, false, true, "46001", "LTE", "wolverine", false, true, -1, true, 60_000L, false, true));
        check(dUnprov.action == VolteStatusNotificationLogic.Action.POST
                        && dUnprov.kind == VolteStatusNotificationLogic.Kind.MODEM_CONFIG_INACTIVE,
                "qmiProbeAvailable=true with test_mode=-1 reports MODEM_CONFIG_INACTIVE");

        // 6. H1, H2, H3, H4, M1, M2, L7 live CallStateEngine + RilImsCoreClient regressions
        FakeRildServer server = new FakeRildServer(1001, 5999);
        server.start();
        final AtomicReference<CallStateEngine> engineRef = new AtomicReference<>();
        final RilImsCoreClient client = new RilImsCoreClient(
                server::transport,
                new RilImsCoreClient.Listener() {
                    @Override public void onBackendConnectionChanged(boolean connected, int peerPid) { }
                    @Override public void onRegistrationAndCapabilityChanged(int reg, boolean voice, String summary) {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.updateModemRegistrationAndCapability(reg, voice);
                    }
                    @Override public void onCallListSnapshot(List<RilImsWire.DriverCall> calls, boolean auth) {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.onCallListSnapshot(calls, auth);
                    }
                    @Override public void onRingbackTone(boolean playLocal) { }
                    @Override public void onSuppSvcNotification(RilImsWire.SuppSvcInfo info) {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.onSuppSvcNotification(info);
                    }
                    @Override public boolean hasLiveCalls() {
                        CallStateEngine e = engineRef.get();
                        return e != null && e.hasLiveCalls();
                    }
                    @Override public void onRadioUnavailable(int radioState) {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.onRadioUnavailable(radioState);
                    }
                    @Override public void onCallSyncError(int rilError) {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.onCallSyncError(rilError);
                    }
                    @Override public void onSafetyTick() {
                        CallStateEngine e = engineRef.get();
                        if (e != null) e.onSafetyTick();
                    }
                    @Override public void onDiagnosticLog(String redactedEvent) { }
                },
                300L, 4000L, 150L, 50L);
        CallStateEngine engine = new CallStateEngine(client, (h, w) -> { });
        engineRef.set(engine);

        // M1: disconnected queryLastCallFailCause invokes callback EXACTLY ONCE (not twice!)
        AtomicInteger failCauseCalls = new AtomicInteger();
        client.queryLastCallFailCause((cause, err) -> failCauseCalls.incrementAndGet());
        check(failCauseCalls.get() == 1, "disconnected queryLastCallFailCause fires callback exactly once");

        client.start();
        try {
            long deadline = System.currentTimeMillis() + 3000L;
            while (!engine.isVoiceImsReady() && System.currentTimeMillis() < deadline) {
                Thread.sleep(20L);
            }
            check(engine.isVoiceImsReady(), "v214 test client registered");

            // M5: emergency check for tel: URI with params and sip:110
            check(engine.shouldProcessCall(new String[] { "tel:110;phone-context=+86" }, false)
                            == CallStateEngine.PROCESS_CALL_CSFB,
                    "tel:110;phone-context=+86 routed to CSFB");
            check(engine.shouldProcessCall(new String[] { "sip:110@ims.mnc001.mcc460" }, false)
                            == CallStateEngine.PROCESS_CALL_CSFB,
                    "sip:110@... routed to CSFB");

            // H2a: terminate() on IDLE unstarted session must NOT send REQ_8 (HANGUP_FOREGROUND_RESUME_BACKGROUND)
            server.receivedReqIds.clear();
            CallStateEngine.SessionHandle idleMo = engine.createOutgoingSession();
            RecordingCallbacks idleCb = new RecordingCallbacks();
            idleMo.setCallbacks(idleCb);
            idleMo.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            check(idleCb.initFailedCount.get() == 1, "idle terminate fails start cleanly");
            check(!server.receivedReqIds.contains(RilImsWire.REQ_HANGUP_FOREGROUND_RESUME_BACKGROUND),
                    "idle terminate never sends REQ_8");

            // H2b: duplicate terminate() on pending unbound MO sends REQ_8 at most ONCE
            server.dropDialReply = true;
            CallStateEngine.SessionHandle unboundMo = engine.createOutgoingSession();
            RecordingCallbacks unboundCb = new RecordingCallbacks();
            unboundMo.setCallbacks(unboundCb);
            unboundMo.startOutgoing("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            Thread.sleep(30L);
            server.receivedReqIds.clear();
            unboundMo.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            unboundMo.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            Thread.sleep(80L);
            int req8Count = 0;
            for (int rid : new ArrayList<>(server.receivedReqIds)) {
                if (rid == RilImsWire.REQ_HANGUP_FOREGROUND_RESUME_BACKGROUND) req8Count++;
            }
            check(req8Count == 1, "duplicate terminate() on unbound MO sends REQ_8 only once, got " + req8Count);
            server.dropDialReply = false;

            // H3 + H4 + L7: Hold audio direction, MO +CSSI code 2 vs MT +CSSU code 2, hold/resume no-op fail
            server.req6DelayMs = 5000L;
            CallStateEngine.SessionHandle mo1 = engine.createOutgoingSession();
            RecordingCallbacks cb1 = new RecordingCallbacks();
            mo1.setCallbacks(cb1);
            mo1.startOutgoing("10010", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            engine.onCallListSnapshot(Collections.singletonList(new RilImsWire.DriverCall(
                    1, RilImsWire.CALL_STATE_ACTIVE, 129, false, false, true, "10010", 0, "", 0,
                    RilImsWire.IMS_CALL_TYPE_VOICE, RilImsWire.IMS_CALL_DOMAIN_PS, 1, 0,
                    Collections.singletonList("Codec=AMR_WB"), null)), true);
            check(cb1.initiatedCount.get() == 1, "mo1 active");

            // H4: MO (+CSSI, notificationType=0) code 2 must NOT trigger onHoldReceived()
            engine.onSuppSvcNotification(new RilImsWire.SuppSvcInfo(0, 2, 1, 0, "", 1, ""));
            check(cb1.suppSvcCount.get() == 1 && cb1.holdReceivedCount.get() == 0,
                    "MO +CSSI code 2 (CALL_IS_WAITING) does not trigger onHoldReceived");
            // MT (+CSSU, notificationType=1) code 2 DOES trigger onHoldReceived()
            engine.onSuppSvcNotification(new RilImsWire.SuppSvcInfo(1, 2, 1, 0, "", 1, ""));
            check(cb1.holdReceivedCount.get() == 1, "MT +CSSU code 2 triggers onHoldReceived");

            // H3: hold() when modem keeps call ACTIVE resolves with onHoldFailed() instead of wedging ImsCall
            mo1.hold();
            engine.onCallListSnapshot(Collections.singletonList(new RilImsWire.DriverCall(
                    1, RilImsWire.CALL_STATE_ACTIVE, 129, false, false, true, "10010", 0, "", 0,
                    RilImsWire.IMS_CALL_TYPE_VOICE, RilImsWire.IMS_CALL_DOMAIN_PS, 1, 0,
                    Collections.singletonList("Codec=AMR_WB"), null)), true);
            check(cb1.holdFailedCount.get() == 1, "hold() without state transition signals onHoldFailed");

            // L7: CALL_STATE_HOLDING advertises DIRECTION_INACTIVE; calling hold() while already HOLDING replies onHeld()
            engine.onCallListSnapshot(Collections.singletonList(new RilImsWire.DriverCall(
                    1, RilImsWire.CALL_STATE_HOLDING, 129, false, false, true, "10010", 0, "", 0,
                    RilImsWire.IMS_CALL_TYPE_VOICE, RilImsWire.IMS_CALL_DOMAIN_PS, 1, 0,
                    Collections.singletonList("Codec=AMR_WB"), null)), true);
            check(cb1.heldCount.get() == 1 && cb1.lastAudioDirection.get() == RilImsWire.DIRECTION_INACTIVE,
                    "HOLDING advertises DIRECTION_INACTIVE");
            mo1.hold();
            check(cb1.heldCount.get() == 2, "hold() when already HOLDING immediately emits onHeld()");

            // H1: MO-replaces-MO same-callIndex reuse after hangup + quick redial
            mo1.terminate(RilImsWire.IMS_REASON_USER_TERMINATED);
            CallStateEngine.SessionHandle mo2 = engine.createOutgoingSession();
            RecordingCallbacks cb2 = new RecordingCallbacks();
            mo2.setCallbacks(cb2);
            mo2.startOutgoing("10086", 0, RilImsWire.IMS_CALL_DOMAIN_PS);
            engine.onCallListSnapshot(Collections.singletonList(new RilImsWire.DriverCall(
                    1, RilImsWire.CALL_STATE_DIALING, 129, false, false, true, "10086", 0, "", 0,
                    RilImsWire.IMS_CALL_TYPE_VOICE, RilImsWire.IMS_CALL_DOMAIN_PS, 1, 0,
                    Collections.singletonList("Codec=AMR_WB"), null)), true);
            check(cb1.terminatedCount.get() == 1, "old terminating MO1 cleanly closed on same-index MO2 DIALING");
            check(mo2.getCallIndex() == 1 && cb2.progressingCount.get() == 1,
                    "new MO2 binds immediately to reused index 1 instead of stalling");
            server.req6DelayMs = 0L;

            // M2: UNSOL_RADIO_STATE_CHANGED(RADIO_STATE_OFF) drops reg and suppresses periodic polling
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_OFF).toByteArray());
            Thread.sleep(80L);
            check(!engine.isVoiceImsReady() && !client.isRadioStateConsideredOn()
                    && cb2.terminatedCount.get() + cb2.initFailedCount.get() == 1,
                    "RADIO_STATE_OFF drops voice readiness and cleans live call");
            server.receivedReqIds.clear();
            Thread.sleep(450L);
            check(!server.receivedReqIds.contains(RilImsWire.REQ_IMS_REGISTRATION_STATE),
                    "RADIO_STATE_OFF suppresses periodic REQ_1 polling");
        } finally {
            client.stop();
            server.closeServer();
        }
    }

    private static void testV215RealWireRadioStateTen() throws Exception {
        // Real Passport (libril-qc-qmi-1.so 0x56d960) & Priv (0x2967d0+0x1dc) send literal 10 (08 0a) for RADIO_STATE_ON
        check(RilImsWire.RADIO_STATE_ON == 10, "QCRIL imsIF.proto RADIO_STATE_ON constant must equal literal 10");
        check(RilImsWire.isRadioStateOn(10) && RilImsWire.isRadioStateOn(2)
                && !RilImsWire.isRadioStateOn(0) && !RilImsWire.isRadioStateOn(1),
                "isRadioStateOn accepts real QCRIL 10 and alt 2, rejects OFF=0 / UNAVAILABLE=1");

        FakeRildServer server = new FakeRildServer(1001, 525);
        server.start();
        final CallStateEngine[] engineRef = new CallStateEngine[1];
        RilImsCoreClient client = new RilImsCoreClient(server::transport, new RilImsCoreClient.Listener() {
            @Override public void onBackendConnectionChanged(boolean connected, int peerPid) {
                if (!connected && engineRef[0] != null) engineRef[0].onBackendDisconnected();
            }
            @Override public void onRegistrationAndCapabilityChanged(int regState, boolean voiceOnLte, String s) {
                if (engineRef[0] != null) engineRef[0].updateModemRegistrationAndCapability(regState, voiceOnLte);
            }
            @Override public void onCallListSnapshot(List<RilImsWire.DriverCall> calls, boolean auth) {
                if (engineRef[0] != null) engineRef[0].onCallListSnapshot(calls, auth);
            }
            @Override public void onRingbackTone(boolean playLocal) { }
            @Override public void onSuppSvcNotification(RilImsWire.SuppSvcInfo info) { }
            @Override public boolean hasLiveCalls() { return engineRef[0] != null && engineRef[0].hasLiveCalls(); }
            @Override public void onRadioUnavailable(int radioState) {
                if (engineRef[0] != null) engineRef[0].onRadioUnavailable(radioState);
            }
            @Override public void onDiagnosticLog(String redactedEvent) { }
        }, 250L, 45000L, 250L, 50L);
        CallStateEngine engine = new CallStateEngine(client, (h, w) -> { });
        engineRef[0] = engine;

        try {
            client.start();
            // Connect emits literal UNSOL 213 (08 0a / state=10): MUST reach REGISTERED + voiceImsReady, never radio_off_10
            awaitCond(() -> engine.isVoiceImsReady() && client.getLastRadioState() == 10
                    && client.isRadioStateConsideredOn()
                    && !client.getLastServiceSummary().startsWith("radio_off_"),
                    "initial real-wire UNSOL 213 literal 10 reaches REGISTERED + voiceImsReady");

            // Drop via RADIO_STATE_OFF=0, then recover via exact raw bytes 0x08 0x0a (state=10)
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_OFF).toByteArray());
            awaitCond(() -> !engine.isVoiceImsReady() && !client.isRadioStateConsideredOn(),
                    "RADIO_STATE_OFF drops voice readiness");
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED, new byte[] { 0x08, 0x0a });
            awaitCond(() -> engine.isVoiceImsReady() && client.getLastRadioState() == 10
                    && client.isRadioStateConsideredOn(),
                    "real-wire UNSOL 213 (08 0a / state=10) immediately restores IMS registration");

            // Drop via RADIO_STATE_UNAVAILABLE=1, then recover via alt fork 0x08 0x02 (state=2)
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_UNAVAILABLE).toByteArray());
            awaitCond(() -> !engine.isVoiceImsReady() && !client.isRadioStateConsideredOn(),
                    "RADIO_STATE_UNAVAILABLE drops voice readiness");
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED, new byte[] { 0x08, 0x02 });
            awaitCond(() -> engine.isVoiceImsReady() && client.getLastRadioState() == 2,
                    "alt-fork UNSOL 213 (08 02 / state=2) also restores IMS registration");

            // Drop via RADIO_STATE_OFF=0, then recover via explicit UNSOL 204 REGISTERED fail-safe
            server.sendUnsol(RilImsWire.UNSOL_RADIO_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.RADIO_STATE_OFF).toByteArray());
            awaitCond(() -> !engine.isVoiceImsReady() && !client.isRadioStateConsideredOn(),
                    "RADIO_STATE_OFF before UNSOL 204 fail-safe");
            server.sendUnsol(RilImsWire.UNSOL_RESPONSE_IMS_NETWORK_STATE_CHANGED,
                    new RilImsWire.ProtoWriter().varint(1, RilImsWire.REG_STATE_REGISTERED).toByteArray());
            awaitCond(() -> engine.isVoiceImsReady() && client.isRadioStateConsideredOn(),
                    "explicit UNSOL 204 REGISTERED recovers radioOn fail-safe");
        } finally {
            client.stop();
            server.closeServer();
        }
    }

    private static void testImsI18nCatalog() throws Exception {
        java.nio.file.Path i18nDir = java.nio.file.Paths.get("src/android-ims-service/assets/i18n");
        String enJson = new String(java.nio.file.Files.readAllBytes(i18nDir.resolve("en.json")), "UTF-8");
        String zhJson = new String(java.nio.file.Files.readAllBytes(i18nDir.resolve("zh.json")), "UTF-8");
        ImsI18nCatalog cat = new ImsI18nCatalog();
        cat.addPackJson(enJson);
        cat.addPackJson(zhJson);
        cat.addPackJson("{\"_meta\":{\"code\":\"vi\",\"name\":\"Vietnamese\",\"native_name\":\"Ti\u1ebfng Vi\u1ec7t\",\"direction\":\"ltr\"},\"strings\":{\"notif_reboot_title\":\"Da cau hinh VoLTE \u2014 Can khoi dong lai\",\"carrier_china_unicom\":\"China Unicom\"}}");

        check("vi".equals(ImsI18nCatalog.resolveTag("vi-VN", cat.availableCodes())), "resolveTag vi-VN -> vi");
        check("zh".equals(ImsI18nCatalog.resolveTag("zh_CN", cat.availableCodes())), "resolveTag zh_CN -> zh");
        check("en".equals(ImsI18nCatalog.resolveTag("fr-FR", cat.availableCodes())), "resolveTag unknown -> en");
        check("Da cau hinh VoLTE \u2014 Can khoi dong lai".equals(cat.tr("vi", "notif_reboot_title")), "vi translated key");
        check(cat.tr("en", "notif_channel_name").equals(cat.tr("vi", "notif_channel_name")), "missing vi key falls back to en");
        check("VoLTE Active & Ready \u00b7 A {0} B".equals(cat.trf("en", "notif_active_title", "A {0} B")), "single-pass placeholder substitution");

        VolteStatusNotificationLogic.SessionState st = new VolteStatusNotificationLogic.SessionState();
        VolteStatusNotificationLogic.Decision dReboot =
                VolteStatusNotificationLogic.markRebootRequired(st, "boot-i18n", true);
        check(!dReboot.titleKey.isEmpty() && !cat.tr("en", dReboot.titleKey).equals(dReboot.titleKey), "reboot titleKey in en.json");
        check(!dReboot.bodyKey.isEmpty() && !cat.tr("en", dReboot.bodyKey).equals(dReboot.bodyKey), "reboot bodyKey in en.json");

        VolteStatusNotificationLogic.Decision dActive = VolteStatusNotificationLogic.evaluate(
                new VolteStatusNotificationLogic.SessionState(),
                new VolteStatusNotificationLogic.EvalInput(
                        "boot-i18n-2", false, false, true, "46001", "LTE", "wolverine", true, true, 0, true, 10_000L));
        check("notif_active_title".equals(dActive.titleKey), "active titleKey");
        check("carrier_china_unicom".equals(dActive.carrierKey), "carrierKey resolved");
        check(!cat.tr("en", dActive.titleKey).equals(dActive.titleKey), "active titleKey in en.json");
    }
}
