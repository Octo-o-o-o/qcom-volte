/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* Host unit tests for Phase 0 BlackBerry Priv (venice / MSM8992 / ARM64) read-only modules:
 *   1. MSM8992 Linux 3.10 diag_debugfs status parser (both `real_time proc: 0:` & legacy `real_time_mode:`)
 *   2. MSM8992 pointer `int *` DIAG_IOCTL_SWITCH_LOGGING (CALLBACK_MODE=6 -> mask_check=0, USB_MODE=1)
 *   3. MSM8992 /dev/diag read-only exchange (STAT present/ENOENT, GET, OPEN O_RDONLY/READ/CLOSE, err pkts)
 *   4. 64-bit QmiTxBuf headroom & shared `imsa_probe_v3.c` read-only --probe-all execution
 */
#include <stdio.h>
#include <string.h>

#include "diag_transport_msm8992.h"
#include "imsa_probe_v3.h"
#include "regfile_diag_codec.h"
#include "wide_diag_codec.h"

static unsigned g_checks = 0u;
static unsigned g_failed = 0u;

#define CHECK(cond, msg) do { \
    ++g_checks; \
    if (!(cond)) { \
        ++g_failed; \
        fprintf(stderr, "FAIL [%s:%d]: %s\n", __FILE__, __LINE__, (msg)); \
    } \
} while (0)

/* ---- Mock Linux 3.10 MSM8992 /dev/diag kernel driver ---- */
static const char *g_mock_debugfs_text = NULL;
static int g_mock_debugfs_open_fail = 0;
static size_t g_mock_debugfs_off = 0u;

static int g_mock_kernel_logging_mode = MSM8992_DIAG_MODE_USB;
static int g_mock_kernel_mask_check = 0;
static int g_mock_ioctl_calls = 0;
static int g_mock_last_ioctl_mode = -1;
static unsigned long g_mock_last_ioctl_req = 0ul;
static int g_mock_ioctl_force_fail = 0;

static uint8_t g_mock_rx_queue[4][8192];
static size_t g_mock_rx_lens[4];
static int g_mock_rx_head = 0;
static int g_mock_rx_tail = 0;
static int g_mock_write_ret_zero = 1; /* MSM8992 diagchar_write returns 0 on success */

static void mock_diag_reset(void) {
    g_mock_debugfs_text = NULL;
    g_mock_debugfs_open_fail = 0;
    g_mock_debugfs_off = 0u;
    g_mock_kernel_logging_mode = MSM8992_DIAG_MODE_USB;
    g_mock_kernel_mask_check = 0;
    g_mock_ioctl_calls = 0;
    g_mock_last_ioctl_mode = -1;
    g_mock_last_ioctl_req = 0ul;
    g_mock_ioctl_force_fail = 0;
    g_mock_rx_head = 0;
    g_mock_rx_tail = 0;
    g_mock_write_ret_zero = 1;
}

static void mock_queue_raw_diag_reply(const uint8_t *raw, size_t raw_len) {
    uint8_t hdlc[4600];
    int hlen = pp_wide_hdlc_encode(raw, raw_len, hdlc, sizeof(hdlc));
    CHECK(hlen > 0, "mock_queue_raw_diag_reply hdlc encode");
    uint8_t *slot = g_mock_rx_queue[g_mock_rx_tail++];
    memset(slot, 0, 12u);
    slot[0] = 0x20u; /* USER_SPACE_DATA_TYPE */
    slot[4] = 0x01u; /* num_data = 1 */
    slot[8] = (uint8_t)((unsigned)hlen & 0xffu);
    slot[9] = (uint8_t)(((unsigned)hlen >> 8) & 0xffu);
    memcpy(slot + 12u, hdlc, (size_t)hlen);
    g_mock_rx_lens[g_mock_rx_tail - 1] = 12u + (size_t)hlen;
}

static void mock_queue_non_user_noise(uint32_t data_type) {
    uint8_t *slot = g_mock_rx_queue[g_mock_rx_tail++];
    slot[0] = (uint8_t)(data_type & 0xffu);
    slot[1] = (uint8_t)((data_type >> 8) & 0xffu);
    slot[2] = (uint8_t)((data_type >> 16) & 0xffu);
    slot[3] = (uint8_t)((data_type >> 24) & 0xffu);
    g_mock_rx_lens[g_mock_rx_tail - 1] = 4u;
}

static int mock_open(const char *path, int flags) {
    (void)flags;
    if (strcmp(path, "/sys/kernel/debug/diag/status") == 0) {
        if (g_mock_debugfs_open_fail || !g_mock_debugfs_text) return -1;
        g_mock_debugfs_off = 0u;
        return 100;
    }
    return -1;
}

static int mock_close(int fd) {
    return (fd == 100 || fd == 7) ? 0 : -1;
}

static int mock_read(int fd, void *buf, size_t len) {
    if (fd == 100) {
        size_t slen = strlen(g_mock_debugfs_text);
        if (g_mock_debugfs_off >= slen) return 0;
        size_t avail = slen - g_mock_debugfs_off;
        /* Return in small chunks to exercise loop */
        size_t take = (avail > 64u) ? 64u : avail;
        if (take > len) take = len;
        memcpy(buf, g_mock_debugfs_text + g_mock_debugfs_off, take);
        g_mock_debugfs_off += take;
        return (int)take;
    }
    if (fd == 7) {
        if (g_mock_rx_head >= g_mock_rx_tail) return 0;
        size_t n = g_mock_rx_lens[g_mock_rx_head];
        if (n > len) return -1;
        memcpy(buf, g_mock_rx_queue[g_mock_rx_head], n);
        ++g_mock_rx_head;
        return (int)n;
    }
    return -1;
}

static int mock_write(int fd, const void *buf, size_t len) {
    if (fd != 7 || len < 8u) return -1;
    const uint8_t *p = (const uint8_t *)buf;
    /* Must carry USER_SPACE_DATA_TYPE (0x20) prefix */
    if (p[0] != 0x20u || p[1] != 0u || p[2] != 0u || p[3] != 0u) return -1;
    /* Simulate MSM8992 kernel mask_check blocking 0x4B/0x13 ss_cmd >= 2 when MEMORY_DEVICE_MODE(2) was used */
    if (g_mock_kernel_mask_check && len >= 8u && p[4] == 0x4bu && p[5] == 0x13u && p[6] >= 2u) {
        return -1; /* -EFAULT */
    }
    return g_mock_write_ret_zero ? 0 : (int)len;
}

static int mock_ioctl_ptr(int fd, unsigned long req, int *arg) {
    if (fd != 7 || !arg) return -1;
    ++g_mock_ioctl_calls;
    g_mock_last_ioctl_req = req;
    g_mock_last_ioctl_mode = *arg;
    if (g_mock_ioctl_force_fail) return -1;
    if (req != MSM8992_DIAG_IOCTL_SWITCH_LOGGING) return -1;

    /* Exact mirror of BBAndroids/android_kernel_blackberry_msm8992 diag_switch_logging() */
    int requested = *arg;
    if (requested == g_mock_kernel_logging_mode) {
        return 0; /* Already in mode */
    }
    if (requested == MSM8992_DIAG_MODE_MEMORY_DEVICE) {
        g_mock_kernel_logging_mode = MSM8992_DIAG_MODE_MEMORY_DEVICE;
        g_mock_kernel_mask_check = 1;
        return 1;
    }
    if (requested == MSM8992_DIAG_MODE_CALLBACK || requested == MSM8992_DIAG_MODE_SOCKET) {
        g_mock_kernel_logging_mode = MSM8992_DIAG_MODE_MEMORY_DEVICE;
        g_mock_kernel_mask_check = 0;
        return 1;
    }
    if (requested == MSM8992_DIAG_MODE_USB) {
        g_mock_kernel_logging_mode = MSM8992_DIAG_MODE_USB;
        g_mock_kernel_mask_check = 0;
        return 1;
    }
    return -1;
}

static void mock_sleep_us(unsigned us) {
    (void)us;
}

static const msm8992_diag_ops_t MOCK_OPS = {
    mock_open, mock_close, mock_read, mock_write, mock_ioctl_ptr, mock_sleep_us
};

static void test_debugfs_parser(void) {
    msm8992_diag_status_t st;
    const char *venice_sample =
        "modem ch: 0x00000000\n"
        "Buffering Mode on SENSORS: 0\n"
        "logging_mode: 1\n"
        "rsp_in_busy: 0\n"
        "usb_connected: 1\n"
        "real_time proc: 0: 1\n"
        "real_time proc: 1: 0\n";
    CHECK(msm8992_parse_diag_status_text(venice_sample, &st) == 0, "parse venice debugfs status");
    CHECK(st.parsed == 1 && st.logging_mode == 1 && st.usb_connected == 1 &&
          st.has_real_time_local == 1 && st.real_time_local == 1,
          "venice status values match");

    const char *passport_sample =
        "logging_mode: 2\n"
        "real_time_mode: 1\n"
        "usb_connected: 0\n";
    CHECK(msm8992_parse_diag_status_text(passport_sample, &st) == 0, "parse legacy msm8974 status");
    CHECK(st.logging_mode == 2 && st.usb_connected == 0 && st.real_time_local == 1,
          "legacy status values match");

    const char *no_usb_sample = "logging_mode: 2\nreal_time proc: 0: 0\n";
    CHECK(msm8992_parse_diag_status_text(no_usb_sample, &st) == 0, "parse status without usb_connected");
    CHECK(st.logging_mode == 2 && st.usb_connected == -1 && st.real_time_local == 0,
          "status without usb_connected preserves -1");

    CHECK(msm8992_parse_diag_status_text("garbage\n", &st) < 0, "reject missing logging_mode");
    CHECK(msm8992_parse_diag_status_text("", &st) < 0, "reject empty status");
    CHECK(msm8992_parse_diag_status_text("logging_mode: 999999" "999999999\n", &st) < 0, "reject huge overflow logging_mode");

    mock_diag_reset();
    g_mock_debugfs_text = venice_sample;
    CHECK(msm8992_read_diag_status(&MOCK_OPS, &st) == 0 && st.logging_mode == 1,
          "read_diag_status chunked read succeeds");

    g_mock_debugfs_open_fail = 1;
    CHECK(msm8992_read_diag_status(&MOCK_OPS, &st) == -1, "read_diag_status returns -1 when debugfs absent");
}

static void test_msm8992_ioctl_and_mask_check(void) {
    mock_diag_reset();
    int raw_rc = -99;

    /* 1. Invalid mode rejected before calling ioctl */
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, 99, &raw_rc) == -2 && g_mock_ioctl_calls == 0,
          "invalid diag mode rejected without ioctl");

    /* 2. MEMORY_DEVICE_MODE (2) triggers kernel mask_check=1 and blocks EFS2 STAT */
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_MEMORY_DEVICE, &raw_rc) == 0,
          "switch to MEMORY_DEVICE_MODE succeeds via pointer ioctl");
    CHECK(raw_rc == 1 && g_mock_kernel_mask_check == 1 && g_mock_last_ioctl_mode == 2,
          "MEMORY_DEVICE_MODE sets mask_check=1");

    uint8_t stat_req[128], rsp[256];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int slen = pp_wide_build_stat(stat_req, sizeof(stat_req), "/nv/item_files/ims/IMS_enable");
    CHECK(slen > 0, "build STAT request");
    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 15u, stat_req, (size_t)slen,
                                rsp, sizeof(rsp), &rsp_len, &err_pkt) == 22,
          "EFS2 STAT blocked when mask_check=1");

    /* 3. Switching to CALLBACK_MODE (6) clears mask_check=0 even if already in mode 2 */
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_CALLBACK, &raw_rc) == 0,
          "switch to CALLBACK_MODE via pointer ioctl");
    CHECK(raw_rc == 1 && g_mock_kernel_logging_mode == MSM8992_DIAG_MODE_MEMORY_DEVICE &&
          g_mock_kernel_mask_check == 0 && g_mock_last_ioctl_mode == 6 &&
          g_mock_last_ioctl_req == MSM8992_DIAG_IOCTL_SWITCH_LOGGING,
          "CALLBACK_MODE(6) enters MEMORY_DEVICE_MODE with mask_check=0");

    /* 4. Queue noise frame + valid 32B STAT reply and verify exchange parses cleanly */
    uint8_t stat_rsp[32];
    memset(stat_rsp, 0, sizeof(stat_rsp));
    stat_rsp[0] = 0x4bu; stat_rsp[1] = 0x13u; stat_rsp[2] = 15u; stat_rsp[3] = 0u;
    stat_rsp[8] = 0x80u; stat_rsp[9] = 0x81u; /* S_IFREG | 0600 */
    stat_rsp[12] = 0x01u; /* size = 1 */
    mock_queue_non_user_noise(1u);     /* MSG_MASKS_TYPE noise skipped */
    mock_queue_non_user_noise(0x08u);  /* PKT_TYPE noise skipped */
    mock_queue_non_user_noise(0x100u); /* DCI_LOG_MASKS_TYPE noise skipped */
    mock_queue_raw_diag_reply(stat_rsp, sizeof(stat_rsp));

    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 15u, stat_req, (size_t)slen,
                                rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0,
          "EFS2 STAT succeeds under CALLBACK_MODE(6) with noise skip");
    pp_wide_stat parsed_st;
    CHECK(rsp_len == 32u && pp_wide_parse_stat(rsp, rsp_len, &parsed_st) == 0 &&
          parsed_st.present == 1 && parsed_st.size == 1u && err_pkt == 0,
          "parsed STAT response matches");

    /* 5. Correlated DIAG error packet (0x13 BAD_CMD) is reported cleanly */
    uint8_t bad_cmd_rsp[5] = { 0x13u, 0x4bu, 0x13u, 15u, 0u };
    mock_queue_raw_diag_reply(bad_cmd_rsp, sizeof(bad_cmd_rsp));
    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 15u, stat_req, (size_t)slen,
                                rsp, sizeof(rsp), &rsp_len, &err_pkt) == 25 &&
          err_pkt == 0x13,
          "correlated DIAG BAD_CMD error detected");

    /* 6. Restore USB_MODE (1) succeeds and idempotent second restore returns raw_rc == 0 */
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_USB, &raw_rc) == 0 && raw_rc == 1,
          "restore USB_MODE returns 1");
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_USB, &raw_rc) == 0 && raw_rc == 0,
          "idempotent USB_MODE returns 0 and treated as success");

    /* 7. Kernel ioctl failure propagates cleanly */
    g_mock_ioctl_force_fail = 1;
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_CALLBACK, &raw_rc) == -3 && raw_rc == -1,
          "ioctl error propagated");
}

static void test_diag_f3_resync_and_codecs(void) {
    mock_diag_reset();
    int raw_rc = 0;
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_CALLBACK, &raw_rc) == 0,
          "enter CALLBACK_MODE for F3 resync test");

    uint8_t stat_req[128], rsp[256];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int slen = pp_wide_build_stat(stat_req, sizeof(stat_req), "/nv/item_files/ims/IMS_enable");
    CHECK(slen > 0, "build STAT request for resync test");

    uint8_t stat_rsp[32];
    memset(stat_rsp, 0, sizeof(stat_rsp));
    stat_rsp[0] = 0x4bu; stat_rsp[1] = 0x13u; stat_rsp[2] = 15u; stat_rsp[3] = 0u;
    stat_rsp[8] = 0x80u; stat_rsp[9] = 0x81u;
    stat_rsp[12] = 0x01u;

    /* Case A: Bad-CRC residual F3 chunk in read 0, valid STAT reply in read 1 */
    {
        uint8_t *slot = g_mock_rx_queue[g_mock_rx_tail++];
        uint8_t bad_f3[8] = { 0x10u, 0x20u, 0x30u, 0x40u, 0x00u, 0x00u, 0x7eu, 0x00u };
        memset(slot, 0, 12u);
        slot[0] = 0x20u; slot[4] = 1u; slot[8] = 7u;
        memcpy(slot + 12u, bad_f3, 7u);
        g_mock_rx_lens[g_mock_rx_tail - 1] = 19u;
        mock_queue_raw_diag_reply(stat_rsp, sizeof(stat_rsp));
        CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 15u, stat_req, (size_t)slen,
                                    rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0 && rsp_len == 32u,
              "resync succeeds when bad-CRC F3 chunk precedes valid reply in next read");
    }

    /* Case B: Bad-CRC residual F3 chunk AND valid STAT reply packed into the SAME read() (M1 regression) */
    {
        uint8_t hdlc[4600];
        int hlen = pp_wide_hdlc_encode(stat_rsp, sizeof(stat_rsp), hdlc, sizeof(hdlc));
        CHECK(hlen > 0, "encode stat reply for same-read resync test");
        uint8_t *slot = g_mock_rx_queue[g_mock_rx_tail++];
        uint8_t bad_f3[7] = { 0x10u, 0x20u, 0x30u, 0x40u, 0xdeu, 0xadu, 0x7eu };
        memset(slot, 0, 8u);
        slot[0] = 0x20u; /* USER_SPACE_DATA_TYPE */
        slot[4] = 2u;    /* num_data = 2 chunks */
        size_t pos = 8u;
        slot[pos] = 7u; slot[pos + 1u] = 0u; slot[pos + 2u] = 0u; slot[pos + 3u] = 0u;
        memcpy(slot + pos + 4u, bad_f3, 7u);
        pos += 4u + 7u;
        slot[pos] = (uint8_t)((unsigned)hlen & 0xffu);
        slot[pos + 1u] = (uint8_t)(((unsigned)hlen >> 8) & 0xffu);
        slot[pos + 2u] = 0u; slot[pos + 3u] = 0u;
        memcpy(slot + pos + 4u, hdlc, (size_t)hlen);
        pos += 4u + (size_t)hlen;
        g_mock_rx_lens[g_mock_rx_tail - 1] = pos;
        CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 15u, stat_req, (size_t)slen,
                                    rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0 && rsp_len == 32u,
              "valid STAT reply preserved when bad-CRC F3 chunk is in same read buffer");
    }

    /* Case C: Regfile write codec roundtrip & negative check */
    {
        uint8_t wreq[128];
        static const uint8_t PAYLOAD[4] = { 0x01u, 0x02u, 0x03u, 0x04u };
        int wlen = pp_regfile_build_write(wreq, sizeof(wreq), 5, 16u, PAYLOAD, sizeof(PAYLOAD));
        CHECK(wlen == 16, "pp_regfile_build_write builds exact 16B header+payload");
        uint8_t wrsp[20] = {
            0x4bu, 0x13u, 0x05u, 0x00u,
            5, 0, 0, 0,   /* fd */
            16, 0, 0, 0,  /* offset */
            4, 0, 0, 0,   /* bytes_written */
            0, 0, 0, 0    /* errno */
        };
        int32_t bw = -1;
        uint32_t werr = 99u;
        CHECK(pp_regfile_parse_write(wrsp, sizeof(wrsp), 5, 16u, &bw, &werr) == 0 && bw == 4 && werr == 0u,
              "pp_regfile_parse_write parses valid response");
        CHECK(pp_regfile_parse_write(wrsp, sizeof(wrsp), 6, 16u, &bw, &werr) != 0,
              "pp_regfile_parse_write rejects mismatched fd");
    }
}

static void test_regfile_readonly_roundtrip(void) {
    mock_diag_reset();
    int raw_rc = 0;
    CHECK(msm8992_switch_logging_mode(&MOCK_OPS, 7, MSM8992_DIAG_MODE_CALLBACK, &raw_rc) == 0,
          "enter CALLBACK_MODE for regfile ro test");

    /* OPEN O_RDONLY */
    uint8_t req[256], rsp[1024];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int olen = pp_regfile_build_open(req, sizeof(req), PP_REGFILE_O_RDONLY, 0, "/pdp_profiles/profile4");
    CHECK(olen > 0, "build regfile O_RDONLY open");
    uint8_t open_rsp[12] = { 0x4bu, 0x13u, 0x02u, 0x00u, 0x03u, 0, 0, 0, 0, 0, 0, 0 };
    mock_queue_raw_diag_reply(open_rsp, sizeof(open_rsp));
    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 2u, req, (size_t)olen, rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0,
          "regfile open exchange ok");
    int32_t efs_fd = -1;
    uint32_t efs_err = 99u;
    CHECK(pp_regfile_parse_open(rsp, rsp_len, &efs_fd, &efs_err) == 0 && efs_fd == 3 && efs_err == 0u,
          "regfile open parsed fd=3");

    /* READ 4 bytes */
    int rlen = pp_regfile_build_read(req, sizeof(req), efs_fd, 4u, 0u);
    CHECK(rlen == 16, "build regfile read");
    uint8_t read_rsp[24] = {
        0x4bu, 0x13u, 0x04u, 0x00u,
        3, 0, 0, 0, /* fd */
        0, 0, 0, 0, /* offset */
        4, 0, 0, 0, /* bytes_read */
        0, 0, 0, 0, /* errno */
        0x15u, 'i', 'm', 's'
    };
    mock_queue_raw_diag_reply(read_rsp, sizeof(read_rsp));
    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 4u, req, (size_t)rlen, rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0,
          "regfile read exchange ok");
    int32_t br = -1;
    uint8_t got[4] = {0};
    CHECK(pp_regfile_parse_read(rsp, rsp_len, 3, 0u, &br, &efs_err, got, sizeof(got)) == 0 &&
          br == 4 && efs_err == 0u && got[0] == 0x15u && got[1] == 'i',
          "regfile read parsed payload");

    /* CLOSE */
    int clen = pp_regfile_build_close(req, sizeof(req), efs_fd);
    CHECK(clen == 8, "build regfile close");
    uint8_t close_rsp[8] = { 0x4bu, 0x13u, 0x03u, 0x00u, 0, 0, 0, 0 };
    mock_queue_raw_diag_reply(close_rsp, sizeof(close_rsp));
    CHECK(msm8992_diag_exchange(&MOCK_OPS, 7, 3u, req, (size_t)clen, rsp, sizeof(rsp), &rsp_len, &err_pkt) == 0,
          "regfile close exchange ok");
    CHECK(pp_regfile_parse_close(rsp, rsp_len, &efs_err) == 0 && efs_err == 0u, "regfile close ok");
}

/* ---- 64-bit QMI_IMSA / QMI_IMSS read-only probe sanity test ---- */
static QmiRxCb g_qmi_rx = NULL;
static int g_qmi_allocs = 0;
static int g_qmi_releases = 0;
static int g_qmi_headroom_ok = 1;

static void qmi_noop_pause(unsigned ms) { (void)ms; }

static int qmi_mock_init(QmiRxCb rx_cb, void *sys_cb, void *user_data, void **handle_out) {
    (void)sys_cb; (void)user_data;
    g_qmi_rx = rx_cb;
    g_qmi_allocs = 0;
    g_qmi_releases = 0;
    g_qmi_headroom_ok = 1;
    /* Deliberately use a high 64-bit pointer value to verify LP64 handle preservation */
    *handle_out = (void *)(uintptr_t)0x000055aa12345678ULL;
    return 0;
}

static int qmi_mock_alloc(void *handle, int conn, int service, unsigned char *client_out, int *err_out) {
    if (handle != (void *)(uintptr_t)0x000055aa12345678ULL) return -1;
    if (conn < 0 || conn > 2) return -1;
    ++g_qmi_allocs;
    *client_out = (unsigned char)(service + 1);
    *err_out = 0;
    return 0;
}

static int qmi_mock_send(void *handle, int conn, int service, unsigned char client, void *msg, int msg_len) {
    if (handle != (void *)(uintptr_t)0x000055aa12345678ULL || msg_len < 7) return -1;
    uint8_t *req = (uint8_t *)msg;
    uint8_t copy[QMI_REQ_MAX];
    memcpy(copy, req, (size_t)msg_len);
    /* Overwrite 48 bytes before msg to verify 64B headroom protects LP64 frames too */
    memset(req - 48, 0x5A, 48u);
    if (memcmp(copy, req, (size_t)msg_len) != 0) {
        g_qmi_headroom_ok = 0;
        return -2;
    }
    uint8_t rsp[32];
    memset(rsp, 0, sizeof(rsp));
    rsp[0] = 0x02u;
    rsp[1] = req[1]; rsp[2] = req[2];
    rsp[3] = req[3]; rsp[4] = req[4];
    rsp[5] = 7u; rsp[6] = 0u;
    rsp[7] = 0x02u; rsp[8] = 4u; rsp[9] = 0u;
    /* Result=0, Error=0 */
    g_qmi_rx(conn, service, client, 0u, rsp, 14);
    return 0;
}

static int qmi_mock_release(void *handle, int conn, int service, unsigned char client, int *err_out) {
    (void)conn; (void)service; (void)client;
    if (handle != (void *)(uintptr_t)0x000055aa12345678ULL) return -1;
    ++g_qmi_releases;
    *err_out = 0;
    return 0;
}

static int qmi_mock_down(void *handle) {
    return (handle == (void *)(uintptr_t)0x000055aa12345678ULL) ? 0 : -1;
}

static void test_qmi_probe_64bit(void) {
    CHECK(sizeof(void *) == 8u, "host test running on 64-bit pointer model");
    CHECK(offsetof(QmiTxBuf, request) == 64u, "QmiTxBuf 64B headroom preserved on 64-bit");

    QmiPoints pts = { qmi_mock_init, qmi_mock_alloc, qmi_mock_send, qmi_mock_release, qmi_mock_down };
    int rc = imsa_run_probe_all(&pts, qmi_noop_pause);
    CHECK(rc == 0, "imsa_run_probe_all succeeds on 64-bit handle");
    CHECK(g_qmi_headroom_ok == 1, "48-byte negative headroom write did not corrupt QMI request");
    CHECK(g_qmi_allocs > 0 && g_qmi_allocs == g_qmi_releases, "all QMI clients released cleanly");
}

int main(void) {
    test_debugfs_parser();
    test_msm8992_ioctl_and_mask_check();
    test_diag_f3_resync_and_codecs();
    test_regfile_readonly_roundtrip();
    test_qmi_probe_64bit();

    printf("{\"suite\":\"priv_phase0_c_test\",\"checks\":%u,\"failed\":%u,\"ptr_size\":%zu}\n",
           g_checks, g_failed, sizeof(void *));
    return (g_failed == 0u) ? 0 : 1;
}
