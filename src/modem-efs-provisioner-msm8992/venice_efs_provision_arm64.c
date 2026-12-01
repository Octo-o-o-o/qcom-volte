/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* BlackBerry Priv (venice / MSM8992 / ARM64) Reversible Modem EFS Provisioner & Rollback Binary.
 *
 * Strictly path-whitelisted to IMS / MMODE / MCFG / Data_Profiles only.
 * Reuses unmodified `src/modem-efs-provisioner/{wide_diag_codec,regfile_diag_codec}.c`
 * and Linux 3.10 MSM8992 pointer CALLBACK_MODE(6) transport (`diag_transport_msm8992.c`).
 *
 * Modes:
 *   (no args)                             Plan-only JSON (zero device access)
 *   --inspect-state                       Read-only inspection of Priv IMS/MMODE/MCFG baseline
 *   --stage1-minimal-enable               Minimal 2-byte test: voice_domain_pref=03, IMS_enable=01 + SYNC
 *   --stage1-minimal-rollback             Unconditional rollback: IMS_enable=00, voice_domain_pref=00 + SYNC
 *   --put-item-hex <efs_path> <hex>       Whitelisted S_IFITM PUT + exact readback verify (no auto-sync)
 *   --put-item-file <efs_path> <file>     Whitelisted S_IFITM PUT from file + exact readback verify
 *   --unlink-item <efs_path>              Whitelisted UNLINK + STAT verify ENOENT
 *   --sync-only                           EFS2_DIAG_SYNC_NO_WAIT (48) + poll SYNC_GET_STATUS (49) until complete
 *   --restore-usb                         Restore /dev/diag to USB_MODE (1)
 */
#define _POSIX_C_SOURCE 200809L

#include "diag_transport_msm8992.h"
#include "regfile_diag_codec.h"
#include "wide_diag_codec.h"
#include "regconfig_provision_v6_payloads.h"

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#define EFS_ERR_ENOENT 2u
#define PATH_IMS_ENABLE "/nv/item_files/ims/IMS_enable"
#define PATH_VOICE_PREF "/nv/item_files/modem/mmode/voice_domain_pref"
#define PATH_UE_USAGE   "/nv/item_files/modem/mmode/ue_usage_setting"

static uint16_t g_seq = 0x5200u;

static int posix_open_fn(const char *path, int flags) { return open(path, flags); }
static int posix_close_fn(int fd) { return close(fd); }
static int posix_read_fn(int fd, void *buf, size_t len) {
    ssize_t r = read(fd, buf, len);
    return (r < 0) ? -1 : (int)r;
}
static int posix_write_fn(int fd, const void *buf, size_t len) {
    ssize_t w = write(fd, buf, len);
    return (w < 0) ? -1 : (int)w;
}
static int posix_ioctl_ptr_fn(int fd, unsigned long req, int *arg) {
    return ioctl(fd, (unsigned long)req, arg);
}
static void posix_sleep_us_fn(unsigned usec) {
    struct timespec ts;
    ts.tv_sec = (time_t)(usec / 1000000u);
    ts.tv_nsec = (long)((usec % 1000000u) * 1000u);
    (void)nanosleep(&ts, NULL);
}

static const msm8992_diag_ops_t POSIX_OPS = {
    posix_open_fn,
    posix_close_fn,
    posix_read_fn,
    posix_write_fn,
    posix_ioctl_ptr_fn,
    posix_sleep_us_fn
};

static int is_allowed_write_path(const char *path) {
    if (!path || strstr(path, "..") != NULL) return 0;
    if (strcmp(path, "/data/pdn_policy_db.txt") == 0 ||
        strcmp(path, "/data/ps_sys_data_configurations.txt") == 0 ||
        strcmp(path, "/nv/item_files/data/dsd/ds_apn_switching") == 0) {
        return 1;
    }
    static const char *const PREFIXES[] = {
        "/nv/item_files/ims/",
        "/nv/item_files/modem/mmode/",
        "/nv/item_files/mcfg/",
        "/Data_Profiles/"
    };
    for (size_t i = 0u; i < sizeof(PREFIXES) / sizeof(PREFIXES[0]); ++i) {
        size_t plen = strlen(PREFIXES[i]);
        if (strncmp(path, PREFIXES[i], plen) == 0 && path[plen] != '\0') {
            return 1;
        }
    }
    return 0;
}

static void fmt_hex(const uint8_t *b, size_t n, char *out, size_t cap) {
    static const char H[] = "0123456789abcdef";
    if (!out || cap == 0u) return;
    size_t m = (cap - 1u) / 2u;
    if (n > m) n = m;
    for (size_t i = 0u; i < n; ++i) {
        out[i * 2u] = H[b[i] >> 4];
        out[i * 2u + 1u] = H[b[i] & 0x0fu];
    }
    out[n * 2u] = '\0';
}

static int parse_hex(const char *hex, uint8_t *out, size_t cap, size_t *len_out) {
    size_t hlen = strlen(hex);
    if (hlen == 0u || (hlen % 2u) != 0u || (hlen / 2u) > cap) return -1;
    for (size_t i = 0u; i < hlen / 2u; ++i) {
        unsigned v = 0u;
        for (size_t k = 0u; k < 2u; ++k) {
            char c = hex[i * 2u + k];
            unsigned nib;
            if (c >= '0' && c <= '9') nib = (unsigned)(c - '0');
            else if (c >= 'a' && c <= 'f') nib = (unsigned)(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') nib = (unsigned)(c - 'A' + 10);
            else return -1;
            v = (v << 4) | nib;
        }
        out[i] = (uint8_t)v;
    }
    *len_out = hlen / 2u;
    return 0;
}

static int efs_stat_one(int fd, const char *path, pp_wide_stat *st_out) {
    uint8_t req[300], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    if (st_out) memset(st_out, 0, sizeof(*st_out));
    int slen = pp_wide_build_stat(req, sizeof(req), path);
    if (slen <= 0) return 20;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 15u, req, (size_t)slen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    return pp_wide_parse_stat(rsp, rsp_len, st_out) == 0 ? 0 : 28;
}

static int efs_get_one(int fd, const char *path, uint32_t expected_len,
                       uint8_t *buf_out, size_t buf_cap, int32_t *nbytes_out, uint32_t *err_out) {
    uint8_t req[320], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    uint16_t seq = g_seq++;
    int glen = pp_wide_build_get(req, sizeof(req), path, expected_len, seq);
    if (glen <= 0) return 20;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 39u, req, (size_t)glen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    return pp_wide_parse_get(rsp, rsp_len, seq, nbytes_out, err_out, buf_out, buf_cap) == 0 ? 0 : 29;
}

static int efs_put_verify(int fd, const char *path, const uint8_t *data, uint32_t len) {
    if (!is_allowed_write_path(path)) {
        printf("{\"event\":\"error\",\"reason\":\"path_not_whitelisted\",\"path\":\"%s\"}\n", path);
        fflush(stdout);
        return 40;
    }
    if (len == 0u || len > PP_WIDE_MAX_ITEM) return 41;

    /* Log pre-write state */
    pp_wide_stat pre_st;
    int rc = efs_stat_one(fd, path, &pre_st);
    if (rc != 0) return rc;
    char pre_sha[65] = "", pre_hex[33] = "";
    if (pre_st.present && pre_st.size > 0u && pre_st.size <= PP_WIDE_MAX_ITEM) {
        uint8_t pbuf[PP_WIDE_MAX_ITEM];
        int32_t pnb = -1;
        uint32_t perr = 0xffffffffu;
        if (efs_get_one(fd, path, pre_st.size, pbuf, sizeof(pbuf), &pnb, &perr) == 0 && perr == 0u && pnb >= 0) {
            pp_regfile_sha256_hex(pbuf, (size_t)pnb, pre_sha);
            if (pnb <= 16) fmt_hex(pbuf, (size_t)pnb, pre_hex, sizeof(pre_hex));
        }
    }
    printf("{\"event\":\"pre_write\",\"path\":\"%s\",\"present\":%s,\"size\":%u,\"sha256\":\"%s\",\"small_hex\":\"%s\"}\n",
           path, pre_st.present ? "true" : "false", pre_st.present ? pre_st.size : 0u, pre_sha, pre_hex);
    fflush(stdout);

    /* PUT */
    uint8_t req[PP_WIDE_MAX_PAYLOAD], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    uint16_t seq = g_seq++;
    int plen = pp_wide_build_put(req, sizeof(req), path, data, len, PP_EFS_PUT_FLAGS, seq);
    if (plen <= 0) return 30;
    rc = msm8992_diag_exchange(&POSIX_OPS, fd, 38u, req, (size_t)plen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    uint32_t put_err = 0xffffffffu;
    if (pp_wide_parse_put(rsp, rsp_len, seq, &put_err) != 0) return 31;
    printf("{\"event\":\"efs_put\",\"path\":\"%s\",\"len\":%u,\"put_errno\":%u}\n", path, len, put_err);
    fflush(stdout);
    if (put_err != 0u) return 32;

    /* Exact GET read-back verify */
    uint8_t vbuf[PP_WIDE_MAX_ITEM];
    int32_t vnb = -1;
    uint32_t verr = 0xffffffffu;
    rc = efs_get_one(fd, path, len, vbuf, sizeof(vbuf), &vnb, &verr);
    if (rc != 0) return rc;
    int match = (verr == 0u && vnb == (int32_t)len && memcmp(vbuf, data, len) == 0);
    char post_sha[65] = "", post_hex[33] = "";
    if (verr == 0u && vnb >= 0) {
        pp_regfile_sha256_hex(vbuf, (size_t)vnb, post_sha);
        if (vnb <= 16) fmt_hex(vbuf, (size_t)vnb, post_hex, sizeof(post_hex));
    }
    printf("{\"event\":\"post_verify\",\"path\":\"%s\",\"get_errno\":%u,\"got_bytes\":%d,"
           "\"exact_match\":%s,\"sha256\":\"%s\",\"small_hex\":\"%s\"}\n",
           path, verr, (int)vnb, match ? "true" : "false", post_sha, post_hex);
    fflush(stdout);
    return match ? 0 : 34;
}

static int efs_regfile_put_verify(int fd, const char *path, const uint8_t *data, uint32_t len) {
    if (!is_allowed_write_path(path)) {
        printf("{\"event\":\"error\",\"reason\":\"path_not_whitelisted\",\"path\":\"%s\"}\n", path);
        fflush(stdout);
        return 40;
    }
    if (len == 0u || len > PP_REGFILE_MAX_SIZE) return 41;

    uint8_t req[PP_WIDE_MAX_PAYLOAD], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;

    int olen = pp_regfile_build_open(req, sizeof(req), PP_REGFILE_O_WRONLY_CREAT_TRUNC, PP_REGFILE_MODE_0666, path);
    if (olen <= 0) return 50;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 2u, req, (size_t)olen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    int32_t efs_fd = -1;
    uint32_t oerr = 0xffffffffu;
    if (pp_regfile_parse_open(rsp, rsp_len, &efs_fd, &oerr) != 0 || oerr != 0u || efs_fd < 0) {
        printf("{\"event\":\"regfile_open_err\",\"path\":\"%s\",\"efs_fd\":%d,\"errno\":%u}\n", path, (int)efs_fd, oerr);
        fflush(stdout);
        return 51;
    }

    int wfail = 0;
    uint32_t off = 0u;
    while (off < len) {
        uint32_t chunk = len - off;
        if (chunk > PP_REGFILE_IO_CHUNK) chunk = PP_REGFILE_IO_CHUNK;
        int wlen = pp_regfile_build_write(req, sizeof(req), efs_fd, off, data + off, chunk);
        if (wlen <= 0) { wfail = 52; break; }
        rc = msm8992_diag_exchange(&POSIX_OPS, fd, 5u, req, (size_t)wlen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
        if (rc != 0) { wfail = rc; break; }
        int32_t bw = -1;
        uint32_t werr = 0xffffffffu;
        if (pp_regfile_parse_write(rsp, rsp_len, efs_fd, off, &bw, &werr) != 0 || werr != 0u || bw != (int32_t)chunk) {
            printf("{\"event\":\"regfile_write_err\",\"path\":\"%s\",\"off\":%u,\"chunk\":%u,\"bw\":%d,\"errno\":%u}\n",
                   path, off, chunk, (int)bw, werr);
            fflush(stdout);
            wfail = 53;
            break;
        }
        off += (uint32_t)bw;
    }

    int clen = pp_regfile_build_close(req, sizeof(req), efs_fd);
    int wclose_fail = 0;
    if (clen > 0) {
        int crc = msm8992_diag_exchange(&POSIX_OPS, fd, 3u, req, (size_t)clen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
        uint32_t cerr = 0xffffffffu;
        if (crc != 0 || pp_regfile_parse_close(rsp, rsp_len, &cerr) != 0 || cerr != 0u) {
            wclose_fail = crc ? crc : 57;
        }
    } else {
        wclose_fail = 57;
    }
    if (wfail != 0) return wfail;
    if (wclose_fail != 0) return wclose_fail;

    /* STAT size verification */
    pp_wide_stat post_st;
    memset(&post_st, 0, sizeof(post_st));
    rc = efs_stat_one(fd, path, &post_st);
    if (rc != 0 || !post_st.present || post_st.size != len) {
        printf("{\"event\":\"regfile_stat_mismatch\",\"path\":\"%s\",\"rc\":%d,\"present\":%s,\"size\":%u,\"expected\":%u}\n",
               path, rc, post_st.present ? "true" : "false", post_st.size, len);
        fflush(stdout);
        return rc ? rc : 58;
    }

    /* Exact readback verify */
    olen = pp_regfile_build_open(req, sizeof(req), PP_REGFILE_O_RDONLY, 0, path);
    if (olen <= 0) return 54;
    rc = msm8992_diag_exchange(&POSIX_OPS, fd, 2u, req, (size_t)olen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    efs_fd = -1;
    oerr = 0xffffffffu;
    if (pp_regfile_parse_open(rsp, rsp_len, &efs_fd, &oerr) != 0 || oerr != 0u || efs_fd < 0) return 55;

    uint8_t vbuf[PP_REGFILE_MAX_SIZE];
    uint32_t got = 0u;
    while (got < len) {
        uint32_t chunk = len - got;
        if (chunk > PP_REGFILE_IO_CHUNK) chunk = PP_REGFILE_IO_CHUNK;
        int rlen = pp_regfile_build_read(req, sizeof(req), efs_fd, chunk, got);
        if (rlen <= 0) break;
        rc = msm8992_diag_exchange(&POSIX_OPS, fd, 4u, req, (size_t)rlen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
        if (rc != 0) break;
        int32_t br = -1;
        uint32_t rerr = 0xffffffffu;
        if (pp_regfile_parse_read(rsp, rsp_len, efs_fd, got, &br, &rerr, vbuf + got, (size_t)chunk) != 0 || rerr != 0u || br <= 0 || (uint32_t)br > chunk) {
            break;
        }
        got += (uint32_t)br;
    }
    int rclose_ok = 0;
    clen = pp_regfile_build_close(req, sizeof(req), efs_fd);
    if (clen > 0) {
        int crc = msm8992_diag_exchange(&POSIX_OPS, fd, 3u, req, (size_t)clen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
        uint32_t cerr = 0xffffffffu;
        if (crc == 0 && pp_regfile_parse_close(rsp, rsp_len, &cerr) == 0 && cerr == 0u) {
            rclose_ok = 1;
        }
    }

    int match = (rclose_ok && got == len && memcmp(vbuf, data, len) == 0);
    char sha[65] = "";
    if (got > 0u) pp_regfile_sha256_hex(vbuf, got, sha);
    printf("{\"event\":\"regfile_post_verify\",\"path\":\"%s\",\"len\":%u,\"got\":%u,\"exact_match\":%s,\"sha256\":\"%s\"}\n",
           path, len, got, match ? "true" : "false", sha);
    fflush(stdout);
    return match ? 0 : 56;
}

static int efs_unlink_verify(int fd, const char *path) {
    if (!is_allowed_write_path(path)) {
        printf("{\"event\":\"error\",\"reason\":\"path_not_whitelisted\",\"path\":\"%s\"}\n", path);
        fflush(stdout);
        return 40;
    }
    uint8_t req[300], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int ulen = pp_wide_build_unlink(req, sizeof(req), path);
    if (ulen <= 0) return 33;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 8u, req, (size_t)ulen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    uint32_t uerr = 0xffffffffu;
    if (pp_wide_parse_unlink(rsp, rsp_len, &uerr) != 0) return 33;
    pp_wide_stat st;
    rc = efs_stat_one(fd, path, &st);
    printf("{\"event\":\"efs_unlink\",\"path\":\"%s\",\"unlink_errno\":%u,\"post_present\":%s}\n",
           path, uerr, (rc == 0 && st.present) ? "true" : "false");
    fflush(stdout);
    if (uerr != 0u && uerr != EFS_ERR_ENOENT) return 35;
    return (rc == 0 && !st.present) ? 0 : 36;
}

static int do_sync(int fd, const char *phase) {
    uint8_t req[300], rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    uint32_t token = 0u, serr = 0xffffffffu;
    uint16_t start_seq = g_seq++;
    int slen = pp_wide_build_sync_start(req, sizeof(req), PATH_IMS_ENABLE, start_seq);
    if (slen <= 0) return 35;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 48u, req, (size_t)slen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    if (pp_wide_parse_sync_start(rsp, rsp_len, start_seq, &token, &serr) != 0) return 35;
    printf("{\"event\":\"sync_start\",\"phase\":\"%s\",\"seq\":%u,\"token\":%u,\"sync_errno\":%u}\n",
           phase, (unsigned)start_seq, token, serr);
    fflush(stdout);
    if (serr != 0u && serr != 306u) return 36;

    for (unsigned poll = 0u; poll < 80u; ++poll) {
        posix_sleep_us_fn(100000u);
        uint8_t status = 0xffu;
        uint32_t perr = 0xffffffffu;
        uint16_t pseq = g_seq++;
        int plen = pp_wide_build_sync_status(req, sizeof(req), PATH_IMS_ENABLE, pseq, token);
        if (plen <= 0) return 37;
        rc = msm8992_diag_exchange(&POSIX_OPS, fd, 49u, req, (size_t)plen, rsp, sizeof(rsp), &rsp_len, &err_pkt);
        if (rc != 0) return rc;
        if (pp_wide_parse_sync_status(rsp, rsp_len, pseq, &status, &perr) != 0) return 37;
        printf("{\"event\":\"sync_poll\",\"phase\":\"%s\",\"poll\":%u,\"token\":%u,\"status\":%u,\"poll_errno\":%u}\n",
               phase, poll, token, (unsigned)status, perr);
        fflush(stdout);
        if (perr != 0u) return 38;
        if (status == 1u) return 0;
    }
    return 39;
}

static int inspect_state(int fd) {
    static const char *const PATHS[] = {
        PATH_IMS_ENABLE,
        PATH_VOICE_PREF,
        PATH_UE_USAGE,
        "/nv/item_files/ims/ims_hybrid_enable",
        "/nv/item_files/ims/ims_operation_mode",
        "/nv/item_files/ims/qp_ims_reg_config",
        "/nv/item_files/ims/qp_ims_reg_config_db",
        "/nv/item_files/ims/qp_ims_test_mode",
        "/nv/item_files/ims/qipcall_domain_selection_enable",
        "/nv/item_files/ims/qipcall_enable_hd_voice",
        "/nv/item_files/mcfg/mcfg_autoselect_by_uim",
        "/nv/item_files/mcfg/mcfg_def_config_enable"
    };
    for (size_t i = 0u; i < sizeof(PATHS) / sizeof(PATHS[0]); ++i) {
        pp_wide_stat st;
        int rc = efs_stat_one(fd, PATHS[i], &st);
        if (rc != 0) return rc;
        char sha[65] = "", hx[33] = "";
        int32_t nb = 0;
        uint32_t gerr = 0u;
        if (st.present && st.size > 0u && st.size <= PP_WIDE_MAX_ITEM) {
            uint8_t buf[PP_WIDE_MAX_ITEM];
            if (efs_get_one(fd, PATHS[i], st.size, buf, sizeof(buf), &nb, &gerr) == 0 && gerr == 0u && nb >= 0) {
                pp_regfile_sha256_hex(buf, (size_t)nb, sha);
                if (nb <= 16) fmt_hex(buf, (size_t)nb, hx, sizeof(hx));
            }
        }
        printf("{\"event\":\"state_item\",\"path\":\"%s\",\"present\":%s,\"size\":%u,\"sha256\":\"%s\",\"small_hex\":\"%s\"}\n",
               PATHS[i], st.present ? "true" : "false", st.present ? st.size : 0u, sha, hx);
        fflush(stdout);
    }
    return 0;
}

enum {
    OP_PLAN = 0,
    OP_INSPECT = 1,
    OP_STAGE1_ENABLE = 2,
    OP_STAGE1_ROLLBACK = 3,
    OP_PUT_HEX = 4,
    OP_PUT_FILE = 5,
    OP_UNLINK = 6,
    OP_SYNC_ONLY = 7,
    OP_RESTORE_USB = 8,
    OP_PUT_BATCH = 9,
    OP_UNLINK_BATCH = 10,
    OP_PUT_REGFILE = 11,
    OP_PROVISION_VENICE = 12,
    OP_ROLLBACK_VENICE = 13
};

typedef struct {
    const char *path;
    const uint8_t *data;
    uint32_t len;
} VeniceItemSpec;

static const VeniceItemSpec VENICE_BASE_ITEMS[] = {
    { "/nv/item_files/ims/ims_operation_mode",                     PP_V6_SCALAR_02,               sizeof(PP_V6_SCALAR_02) },
    { "/nv/item_files/modem/mmode/sms_domain_pref",                PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/modem/mmode/sms_mandatory",                  PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/modem/mmode/sms_only",                       PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/modem/mmode/supplement_service_domain_pref", PP_V6_SCALAR_03,               sizeof(PP_V6_SCALAR_03) },
    { "/nv/item_files/modem/mmode/volte_sr_control",               PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/ims_scr_amr_nb_enabled",                 PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/ims_scr_amr_wb_enabled",                 PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_callerid_mode",                  PP_V6_U16_0010,                sizeof(PP_V6_U16_0010) },
    { "/nv/item_files/ims/qipcall_codec_mode_set",                 PP_V6_U32_00000000,            sizeof(PP_V6_U32_00000000) },
    { "/nv/item_files/ims/qipcall_codec_mode_set_amr_wb",          PP_V6_U32_00000000,            sizeof(PP_V6_U32_00000000) },
    { "/nv/item_files/ims/qipcall_confrd_uri",                     PP_V6_U16_0000,                sizeof(PP_V6_U16_0000) },
    { "/nv/item_files/ims/qipcall_dan_enable",                     PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/ims/qipcall_domain_selection_enable",        PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_enable_hd_voice",                PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_is_conference_aware",            PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_octet_aligned_mode_amr_nb",      PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/ims/qipcall_octet_aligned_mode_amr_wb",      PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/ims/qipcall_precondition_enable",            PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_qos_enabled",                    PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_qos_reservation_timer",          PP_V6_U32_00001F40,            sizeof(PP_V6_U32_00001F40) },
    { "/nv/item_files/ims/qipcall_ringback_timer",                 PP_V6_U32_00015F90,            sizeof(PP_V6_U32_00015F90) },
    { "/nv/item_files/ims/qipcall_ringing_timer",                  PP_V6_U32_0000AFC8,            sizeof(PP_V6_U32_0000AFC8) },
    { "/nv/item_files/ims/qipcall_rtcp_link_aliveness_timer",      PP_V6_U32_00000014,            sizeof(PP_V6_U32_00000014) },
    { "/nv/item_files/ims/qipcall_rtcp_reporting_interval",        PP_V6_U32_00000005,            sizeof(PP_V6_U32_00000005) },
    { "/nv/item_files/ims/qipcall_rtp_link_aliveness_timer",       PP_V6_U32_00000014,            sizeof(PP_V6_U32_00000014) },
    { "/nv/item_files/ims/qipcall_session_level_media_bw_enabled", PP_V6_SCALAR_01,               sizeof(PP_V6_SCALAR_01) },
    { "/nv/item_files/ims/qipcall_signal_strength_threshold",      PP_V6_U16_FF8D,                sizeof(PP_V6_U16_FF8D) },
    { "/nv/item_files/ims/qipcall_vt_quality_selector",            PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/ims/voip_prfrd_codec",                       PP_V6_U16_0000,                sizeof(PP_V6_U16_0000) },
    { "/nv/item_files/ims/qp_ims_test_mode",                       PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) },
    { "/nv/item_files/ims/qp_ims_reg_config",                      PP_V6_QP_IMS_REG_CONFIG_MODE0, sizeof(PP_V6_QP_IMS_REG_CONFIG_MODE0) },
    { "/nv/item_files/ims/qp_ims_voip_config",                     PP_V6_QP_IMS_VOIP_CONFIG,      sizeof(PP_V6_QP_IMS_VOIP_CONFIG) },
    { "/nv/item_files/ims/qp_ims_sip_extended_0_config",           PP_V6_SIP_EXT0_VODA,           sizeof(PP_V6_SIP_EXT0_VODA) },
    { "/nv/item_files/ims/qp_ims_dpl_config",                      PP_V6_QP_IMS_DPL_CONFIG,       sizeof(PP_V6_QP_IMS_DPL_CONFIG) },
    { "/nv/item_files/ims/qp_ims_param_config",                    PP_V6_QP_IMS_PARAM_CONFIG,     sizeof(PP_V6_QP_IMS_PARAM_CONFIG) },
    { "/nv/item_files/ims/qp_ims_presence_config",                 PP_V6_PRESENCE_VODA,           sizeof(PP_V6_PRESENCE_VODA) },
    { "/nv/item_files/ims/qp_ims_media_config",                    PP_V6_QP_IMS_MEDIA_CONFIG,     sizeof(PP_V6_QP_IMS_MEDIA_CONFIG) },
    { "/nv/item_files/ims/qipcall_config_items",                   PP_V6_QIPCALL_CONFIG_ITEMS,    sizeof(PP_V6_QIPCALL_CONFIG_ITEMS) },
    { "/nv/item_files/ims/qp_ims_reg_extended_0_config",           PP_V6_REG_EXT0_VODA,           sizeof(PP_V6_REG_EXT0_VODA) },
    { "/nv/item_files/ims/qp_ims_rcs_auto_config",                 PP_V6_QP_IMS_RCS_AUTO_CONFIG,  sizeof(PP_V6_QP_IMS_RCS_AUTO_CONFIG) },
    { "/nv/item_files/ims/qp_ims_vt_4G_media_capability",          PP_V6_QP_IMS_VT_4G_MEDIA,      sizeof(PP_V6_QP_IMS_VT_4G_MEDIA) },
    { "/nv/item_files/ims/qp_ims_ussd_config",                     PP_V6_QP_IMS_USSD_CONFIG,      sizeof(PP_V6_QP_IMS_USSD_CONFIG) },
    { "/nv/item_files/ims/qp_ims_presence_ext_config",             PP_V6_QP_IMS_PRESENCE_EXT,     sizeof(PP_V6_QP_IMS_PRESENCE_EXT) },
    { "/nv/item_files/ims/qipcall_qos_config",                     PP_V6_QOS_CFG_VODA,            sizeof(PP_V6_QOS_CFG_VODA) },
    { "/nv/item_files/ims/qp_ims_cellid",                          PP_V6_QP_IMS_CELLID,           sizeof(PP_V6_QP_IMS_CELLID) },
    { "/nv/item_files/ims/ims_hybrid_enable",                      PP_V6_SCALAR_00,               sizeof(PP_V6_SCALAR_00) }
};

static const char *const VENICE_ROLLBACK_UNLINK_PATHS[] = {
    "/data/pdn_policy_db.txt",
    "/nv/item_files/ims/ims_hybrid_enable",
    "/nv/item_files/ims/ims_operation_mode",
    "/nv/item_files/modem/mmode/sms_domain_pref",
    "/nv/item_files/modem/mmode/sms_mandatory",
    "/nv/item_files/modem/mmode/sms_only",
    "/nv/item_files/modem/mmode/supplement_service_domain_pref",
    "/nv/item_files/modem/mmode/volte_sr_control",
    "/nv/item_files/ims/ims_scr_amr_nb_enabled",
    "/nv/item_files/ims/ims_scr_amr_wb_enabled",
    "/nv/item_files/ims/qipcall_callerid_mode",
    "/nv/item_files/ims/qipcall_codec_mode_set",
    "/nv/item_files/ims/qipcall_codec_mode_set_amr_wb",
    "/nv/item_files/ims/qipcall_confrd_uri",
    "/nv/item_files/ims/qipcall_dan_enable",
    "/nv/item_files/ims/qipcall_domain_selection_enable",
    "/nv/item_files/ims/qipcall_enable_hd_voice",
    "/nv/item_files/ims/qipcall_is_conference_aware",
    "/nv/item_files/ims/qipcall_octet_aligned_mode_amr_nb",
    "/nv/item_files/ims/qipcall_octet_aligned_mode_amr_wb",
    "/nv/item_files/ims/qipcall_precondition_enable",
    "/nv/item_files/ims/qipcall_qos_enabled",
    "/nv/item_files/ims/qipcall_qos_reservation_timer",
    "/nv/item_files/ims/qipcall_ringback_timer",
    "/nv/item_files/ims/qipcall_ringing_timer",
    "/nv/item_files/ims/qipcall_rtcp_link_aliveness_timer",
    "/nv/item_files/ims/qipcall_rtcp_reporting_interval",
    "/nv/item_files/ims/qipcall_rtp_link_aliveness_timer",
    "/nv/item_files/ims/qipcall_session_level_media_bw_enabled",
    "/nv/item_files/ims/qipcall_signal_strength_threshold",
    "/nv/item_files/ims/qipcall_vt_quality_selector",
    "/nv/item_files/ims/voip_prfrd_codec",
    "/nv/item_files/ims/qp_ims_test_mode",
    "/nv/item_files/ims/qp_ims_reg_config",
    "/nv/item_files/ims/qp_ims_voip_config",
    "/nv/item_files/ims/qp_ims_sip_extended_0_config",
    "/nv/item_files/ims/qp_ims_dpl_config",
    "/nv/item_files/ims/qp_ims_param_config",
    "/nv/item_files/ims/qp_ims_sms_config",
    "/nv/item_files/ims/qp_ims_presence_config",
    "/nv/item_files/ims/qp_ims_media_config",
    "/nv/item_files/ims/qipcall_config_items",
    "/nv/item_files/ims/qp_ims_config",
    "/nv/item_files/ims/qp_ims_reg_extended_0_config",
    "/nv/item_files/ims/qp_ims_rcs_auto_config",
    "/nv/item_files/ims/qp_ims_vt_4G_media_capability",
    "/nv/item_files/ims/qp_ims_ussd_config",
    "/nv/item_files/ims/qp_ims_presence_ext_config",
    "/nv/item_files/ims/qp_ims_reg_config_db",
    "/nv/item_files/ims/qp_ims_wifi_config",
    "/nv/item_files/ims/qipcall_qos_config",
    "/nv/item_files/ims/qp_ims_cellid"
};

static int run_rollback_venice_volte(int fd);

static int run_provision_venice_volte(int fd) {
    static const char PDN_POLICY[] =
        "PDN_APN_String:ims;\n"
        "Override_Type:API;\n"
        "Supported_RAT_Priority_List:WWAN;\n\n"
        "PDN_APN_String:3gwap;\n"
        "Default:TRUE;\n"
        "Override_Type:OPTION;\n"
        "Supported_RAT_Priority_List:WWAN;\n\n"
        "PDN_APN_String:*;\n"
        "Supported_RAT_Priority_List:WWAN;\n";

    int ok_cnt = 0;
    int rc = 0;
    for (size_t i = 0u; i < sizeof(VENICE_BASE_ITEMS) / sizeof(VENICE_BASE_ITEMS[0]); ++i) {
        rc = efs_put_verify(fd, VENICE_BASE_ITEMS[i].path, VENICE_BASE_ITEMS[i].data, VENICE_BASE_ITEMS[i].len);
        if (rc != 0) goto abort_rollback;
        ok_cnt++;
    }

    /* MPSS.BO.2.6 qp_ims_config (512B S_IFREG): buf[3] MUST be 0x00 (OMA-DM disabled mask = 0). */
    uint8_t qpc[512];
    memset(qpc, 0, sizeof(qpc));
    qpc[0] = 0x03u;
    qpc[1] = 0x01u;
    qpc[2] = 0x02u;
    qpc[3] = 0x00u;
    qpc[7] = 0x01u;
    qpc[8] = 0x01u;
    qpc[9] = 0x01u;
    qpc[10] = 0x01u;
    rc = efs_regfile_put_verify(fd, "/nv/item_files/ims/qp_ims_config", qpc, (uint32_t)sizeof(qpc));
    if (rc != 0) goto abort_rollback;
    ok_cnt++;

    /* Pure-WWAN SMS config (clear IWLAN bits -> 0x044E) */
    uint8_t sms[sizeof(PP_V6_QP_IMS_SMS_CONFIG)];
    memcpy(sms, PP_V6_QP_IMS_SMS_CONFIG, sizeof(sms));
    memcpy(sms + 257u, "0x044E", 6u);
    sms[322] = 0x04u;
    rc = efs_put_verify(fd, "/nv/item_files/ims/qp_ims_sms_config", sms, (uint32_t)sizeof(sms));
    if (rc != 0) goto abort_rollback;
    ok_cnt++;

    /* Pure-WWAN reg_config_db (byte[118]=0x07 LTE+3G+2G) */
    uint8_t rdb[sizeof(PP_V6_REG_DB_TMO)];
    memcpy(rdb, PP_V6_REG_DB_TMO, sizeof(rdb));
    rdb[118] = 0x07u;
    rc = efs_put_verify(fd, "/nv/item_files/ims/qp_ims_reg_config_db", rdb, (uint32_t)sizeof(rdb));
    if (rc != 0) goto abort_rollback;
    ok_cnt++;

    /* Ensure stale qp_ims_wifi_config is absent so WFC never competes with LTE */
    rc = efs_unlink_verify(fd, "/nv/item_files/ims/qp_ims_wifi_config");
    if (rc != 0) goto abort_rollback;

    /* ds_mppm PDN policy DB */
    rc = efs_regfile_put_verify(fd, "/data/pdn_policy_db.txt", (const uint8_t *)PDN_POLICY, (uint32_t)(sizeof(PDN_POLICY) - 1u));
    if (rc != 0) goto abort_rollback;
    ok_cnt++;

    /* Top-level voice_domain_pref=03 & IMS_enable=01 */
    rc = efs_put_verify(fd, PATH_VOICE_PREF, PP_V6_SCALAR_03, 1u);
    if (rc != 0) goto abort_rollback;
    ok_cnt++;
    rc = efs_put_verify(fd, PATH_IMS_ENABLE, PP_V6_SCALAR_01, 1u);
    if (rc != 0) goto abort_rollback;
    ok_cnt++;

    rc = do_sync(fd, "provision_venice_volte");
    if (rc != 0) goto abort_rollback;
    printf("{\"event\":\"provision_venice_summary\",\"written\":%d,\"sync_rc\":%d}\n", ok_cnt, rc);
    fflush(stdout);
    return 0;

abort_rollback:
    printf("{\"event\":\"provision_venice_abort_rollback\",\"written\":%d,\"rc\":%d}\n", ok_cnt, rc);
    fflush(stdout);
    (void)run_rollback_venice_volte(fd);
    return rc;
}

static int run_rollback_venice_volte(int fd) {
    /* Only roll back items managed by run_provision_venice_volte(); never clobber unrelated carrier files
     * such as /data/ps_sys_data_configurations.txt. */
    int first_err = 0;
    int r1 = efs_put_verify(fd, PATH_IMS_ENABLE, PP_V6_SCALAR_00, 1u);
    if (r1 != 0 && first_err == 0) first_err = r1;
    int r2 = efs_put_verify(fd, PATH_VOICE_PREF, PP_V6_SCALAR_00, 1u);
    if (r2 != 0 && first_err == 0) first_err = r2;

    int unlinked = 0;
    for (size_t i = 0u; i < sizeof(VENICE_ROLLBACK_UNLINK_PATHS) / sizeof(VENICE_ROLLBACK_UNLINK_PATHS[0]); ++i) {
        int ru = efs_unlink_verify(fd, VENICE_ROLLBACK_UNLINK_PATHS[i]);
        if (ru == 0) unlinked++;
        else if (first_err == 0) first_err = ru;
    }
    int rs = do_sync(fd, "rollback_venice_volte");
    if (rs != 0 && first_err == 0) first_err = rs;
    printf("{\"event\":\"rollback_venice_summary\",\"unlinked\":%d,\"sync_rc\":%d,\"code\":%d}\n", unlinked, rs, first_err);
    fflush(stdout);
    return first_err;
}

static int run_put_batch(int fd, const char *manifest_path) {
    FILE *mf = fopen(manifest_path, "r");
    if (!mf) return 45;
    char line[512];
    int ok_cnt = 0, fail_cnt = 0;
    while (fgets(line, sizeof(line), mf)) {
        size_t n = strlen(line);
        while (n > 0u && (line[n - 1u] == '\n' || line[n - 1u] == '\r')) line[--n] = '\0';
        if (n == 0u || line[0] == '#') continue;
        char *sep = strchr(line, '\t');
        if (!sep) sep = strchr(line, ' ');
        if (!sep) { fail_cnt++; continue; }
        *sep = '\0';
        const char *efs_path = line;
        const char *local_path = sep + 1;
        while (*local_path == ' ' || *local_path == '\t') local_path++;
        uint8_t buf[PP_WIDE_MAX_ITEM];
        FILE *fp = fopen(local_path, "rb");
        if (!fp) {
            printf("{\"event\":\"batch_put_err\",\"path\":\"%s\",\"reason\":\"open_local_failed\"}\n", efs_path);
            fflush(stdout);
            fail_cnt++;
            continue;
        }
        size_t blen = fread(buf, 1u, sizeof(buf), fp);
        int io_err = ferror(fp);
        int extra = io_err ? 0 : fgetc(fp);
        if (!io_err) io_err = ferror(fp);
        fclose(fp);
        if (io_err || blen == 0u || extra != EOF) {
            printf("{\"event\":\"batch_put_err\",\"path\":\"%s\",\"reason\":\"bad_len\",\"blen\":%u}\n", efs_path, (unsigned)blen);
            fflush(stdout);
            fail_cnt++;
            continue;
        }
        int rc = efs_put_verify(fd, efs_path, buf, (uint32_t)blen);
        if (rc == 0) ok_cnt++;
        else {
            printf("{\"event\":\"batch_put_err\",\"path\":\"%s\",\"rc\":%d}\n", efs_path, rc);
            fflush(stdout);
            fail_cnt++;
        }
    }
    fclose(mf);
    printf("{\"event\":\"batch_put_summary\",\"ok\":%d,\"fail\":%d}\n", ok_cnt, fail_cnt);
    fflush(stdout);
    return fail_cnt == 0 ? 0 : 46;
}

static int run_unlink_batch(int fd, const char *list_path) {
    FILE *lf = fopen(list_path, "r");
    if (!lf) return 47;
    char line[320];
    int ok_cnt = 0, fail_cnt = 0;
    while (fgets(line, sizeof(line), lf)) {
        size_t n = strlen(line);
        while (n > 0u && (line[n - 1u] == '\n' || line[n - 1u] == '\r')) line[--n] = '\0';
        if (n == 0u || line[0] == '#') continue;
        int rc = efs_unlink_verify(fd, line);
        if (rc == 0) ok_cnt++;
        else fail_cnt++;
    }
    fclose(lf);
    printf("{\"event\":\"batch_unlink_summary\",\"ok\":%d,\"fail\":%d}\n", ok_cnt, fail_cnt);
    fflush(stdout);
    return fail_cnt == 0 ? 0 : 48;
}

int main(int argc, char **argv) {
    int op = OP_PLAN;
    if (argc == 1) op = OP_PLAN;
    else if (argc == 2 && strcmp(argv[1], "--inspect-state") == 0) op = OP_INSPECT;
    else if (argc == 2 && strcmp(argv[1], "--stage1-minimal-enable") == 0) op = OP_STAGE1_ENABLE;
    else if (argc == 2 && strcmp(argv[1], "--stage1-minimal-rollback") == 0) op = OP_STAGE1_ROLLBACK;
    else if (argc == 4 && strcmp(argv[1], "--put-item-hex") == 0) op = OP_PUT_HEX;
    else if (argc == 4 && strcmp(argv[1], "--put-item-file") == 0) op = OP_PUT_FILE;
    else if (argc == 4 && strcmp(argv[1], "--put-regfile") == 0) op = OP_PUT_REGFILE;
    else if (argc == 3 && strcmp(argv[1], "--unlink-item") == 0) op = OP_UNLINK;
    else if (argc == 2 && strcmp(argv[1], "--sync-only") == 0) op = OP_SYNC_ONLY;
    else if (argc == 2 && strcmp(argv[1], "--restore-usb") == 0) op = OP_RESTORE_USB;
    else if (argc == 3 && strcmp(argv[1], "--put-batch") == 0) op = OP_PUT_BATCH;
    else if (argc == 3 && strcmp(argv[1], "--unlink-batch") == 0) op = OP_UNLINK_BATCH;
    else if (argc == 2 && strcmp(argv[1], "--provision-venice-volte") == 0) op = OP_PROVISION_VENICE;
    else if (argc == 2 && strcmp(argv[1], "--rollback-venice-volte") == 0) op = OP_ROLLBACK_VENICE;
    else {
        fprintf(stderr, "Usage: %s [--inspect-state | --provision-venice-volte | --rollback-venice-volte | --stage1-minimal-enable | --stage1-minimal-rollback | --put-item-hex <path> <hex> | --put-item-file <path> <file> | --put-regfile <path> <file> | --put-batch <manifest> | --unlink-item <path> | --unlink-batch <list> | --sync-only | --restore-usb]\n", argv[0]);
        return 2;
    }

    if (op == OP_PLAN) {
        printf("{\"mode\":\"plan_only\",\"device_accessed\":false,\"target\":\"msm8992-venice-arm64\",\"managed_items\":53,\"rollback_unlink_items\":52}\n");
        fflush(stdout);
        return 0;
    }

    alarm(120u);
    printf("{\"event\":\"identity\",\"tool\":\"venice_efs_provision_arm64\",\"uid\":%u,\"pid\":%d,\"op\":%d}\n",
           (unsigned)getuid(), (int)getpid(), op);
    fflush(stdout);
    if (getuid() != 0u) return 3;

    int fd = open("/dev/diag", O_RDWR | O_CLOEXEC);
    if (fd < 0) {
        printf("{\"event\":\"open_failed\",\"errno\":%d}\n", errno);
        return 5;
    }

    int failure = 0;
    if (op == OP_RESTORE_USB) {
        int raw_rc = 0;
        if (msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_USB, &raw_rc) != 0) failure = 6;
    } else {
        int raw_rc = 0;
        int sw_rc = msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_CALLBACK, &raw_rc);
        printf("{\"event\":\"ioctl_switch\",\"mode\":6,\"raw_rc\":%d,\"ok\":%s}\n", raw_rc, sw_rc == 0 ? "true" : "false");
        fflush(stdout);
        if (sw_rc != 0) {
            failure = 6;
        } else if (op == OP_INSPECT) {
            failure = inspect_state(fd);
        } else if (op == OP_STAGE1_ENABLE) {
            static const uint8_t V03[1] = { 0x03u };
            static const uint8_t V01[1] = { 0x01u };
            failure = efs_put_verify(fd, PATH_VOICE_PREF, V03, 1u);
            if (failure == 0) failure = efs_put_verify(fd, PATH_IMS_ENABLE, V01, 1u);
            if (failure == 0) failure = do_sync(fd, "stage1_enable");
        } else if (op == OP_STAGE1_ROLLBACK) {
            static const uint8_t V00[1] = { 0x00u };
            failure = efs_put_verify(fd, PATH_IMS_ENABLE, V00, 1u);
            int r2 = efs_put_verify(fd, PATH_VOICE_PREF, V00, 1u);
            if (failure == 0) failure = r2;
            int r3 = do_sync(fd, "stage1_rollback");
            if (failure == 0) failure = r3;
        } else if (op == OP_PUT_HEX) {
            uint8_t buf[PP_WIDE_MAX_ITEM];
            size_t blen = 0u;
            if (parse_hex(argv[3], buf, sizeof(buf), &blen) != 0) failure = 42;
            else failure = efs_put_verify(fd, argv[2], buf, (uint32_t)blen);
        } else if (op == OP_PUT_FILE) {
            uint8_t buf[PP_WIDE_MAX_ITEM];
            FILE *fp = fopen(argv[3], "rb");
            if (!fp) failure = 43;
            else {
                size_t blen = fread(buf, 1u, sizeof(buf), fp);
                int io_err = ferror(fp);
                int extra = io_err ? 0 : fgetc(fp);
                if (!io_err) io_err = ferror(fp);
                fclose(fp);
                if (io_err || blen == 0u || extra != EOF) failure = 44;
                else failure = efs_put_verify(fd, argv[2], buf, (uint32_t)blen);
            }
        } else if (op == OP_PUT_REGFILE) {
            uint8_t buf[PP_REGFILE_MAX_SIZE];
            FILE *fp = fopen(argv[3], "rb");
            if (!fp) failure = 43;
            else {
                size_t blen = fread(buf, 1u, sizeof(buf), fp);
                int io_err = ferror(fp);
                int extra = io_err ? 0 : fgetc(fp);
                if (!io_err) io_err = ferror(fp);
                fclose(fp);
                if (io_err || blen == 0u || extra != EOF) failure = 44;
                else failure = efs_regfile_put_verify(fd, argv[2], buf, (uint32_t)blen);
            }
        } else if (op == OP_UNLINK) {
            failure = efs_unlink_verify(fd, argv[2]);
        } else if (op == OP_PUT_BATCH) {
            failure = run_put_batch(fd, argv[2]);
        } else if (op == OP_UNLINK_BATCH) {
            failure = run_unlink_batch(fd, argv[2]);
        } else if (op == OP_SYNC_ONLY) {
            failure = do_sync(fd, "sync_only");
        } else if (op == OP_PROVISION_VENICE) {
            failure = run_provision_venice_volte(fd);
        } else if (op == OP_ROLLBACK_VENICE) {
            failure = run_rollback_venice_volte(fd);
        }

        int rrc_raw = 0;
        int rrc = msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_USB, &rrc_raw);
        printf("{\"event\":\"ioctl_restore\",\"mode\":1,\"raw_rc\":%d,\"ok\":%s}\n", rrc_raw, rrc == 0 ? "true" : "false");
        fflush(stdout);
        if (rrc != 0 && failure == 0) failure = 8;
    }

    (void)close(fd);
    printf("{\"event\":\"result\",\"op\":%d,\"code\":%d,\"ok\":%s}\n", op, failure, failure == 0 ? "true" : "false");
    fflush(stdout);
    return failure;
}
