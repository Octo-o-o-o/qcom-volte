/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* BlackBerry Priv (venice / MSM8992 / ARM64) 100% READ-ONLY Modem EFS / PDP / MCFG Inspector.
 *
 * COMPILE-TIME SAFETY GUARANTEE:
 *   This binary links ONLY read-only EFS2 operations:
 *     - EFS2_DIAG_STAT  (subcmd 15)
 *     - EFS2_DIAG_GET   (subcmd 39)
 *     - EFS2_DIAG_OPEN  (subcmd 2, O_RDONLY=0, mode=0 ONLY)
 *     - EFS2_DIAG_READ  (subcmd 4)
 *     - EFS2_DIAG_CLOSE (subcmd 3)
 *   It NEVER compiles or issues PUT (38), WRITE (5), UNLINK (8), or SYNC (48).
 *
 * Modes:
 *   (no args)                      Plan-only JSON summary (zero device access).
 *   --diag-ping                    Verify Linux 3.10 pointer CALLBACK_MODE(6) ioctl,
 *                                  STAT /nv/item_files/ims/IMS_enable, and restore USB_MODE(1).
 *   --inspect-ims-mcfg             Read-only audit of IMS, MMODE, MCFG, and PS profile-ref items.
 *   --inspect-pdp-profiles [dir]   Read-only scan of /pdp_profiles/profile1..profile16
 *                                  (optionally saves raw profileN.bin files into [dir]).
 *   --restore-usb                  Switch /dev/diag back to USB_MODE (1).
 */
#define _POSIX_C_SOURCE 200809L

#include "diag_transport_msm8992.h"
#include "regfile_diag_codec.h"
#include "wide_diag_codec.h"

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
#define EFS_S_IFMT     0170000u
#define EFS_S_IFDIR    0040000u
#define EFS_S_IFREG    0100000u
#define EFS_S_IFITM    0160000u

static uint32_t rd_le32_local(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void wr_le32_local(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
    p[2] = (uint8_t)((v >> 16) & 0xffu);
    p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static uint16_t g_seq = 0x4100u;

static int posix_open_fn(const char *path, int flags) {
    return open(path, flags);
}

static int posix_close_fn(int fd) {
    return close(fd);
}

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

static const char *const IMS_MCFG_PATHS[] = {
    /* Core IMS switches and config structures */
    "/nv/item_files/ims/IMS_enable",
    "/nv/item_files/ims/ims_hybrid_enable",
    "/nv/item_files/ims/ims_operation_mode",
    "/nv/item_files/ims/qp_ims_reg_config",
    "/nv/item_files/ims/qp_ims_reg_config_db",
    "/nv/item_files/ims/qp_ims_sip_config",
    "/nv/item_files/ims/qp_ims_user_config",
    "/nv/item_files/ims/qp_ims_voip_config",
    "/nv/item_files/ims/qp_ims_sms_config",
    "/nv/item_files/ims/qp_ims_config",
    "/nv/item_files/ims/qp_ims_dpl_config",
    "/nv/item_files/ims/qp_ims_rcs_auto_config",
    "/nv/item_files/ims/qp_ims_test_mode",
    "/nv/item_files/ims/qipcall_config_items",
    "/nv/item_files/ims/qipcall_domain_selection_enable",
    "/nv/item_files/ims/qipcall_enable_hd_voice",
    /* MMODE / voice & SMS domain preferences */
    "/nv/item_files/modem/mmode/voice_domain_pref",
    "/nv/item_files/modem/mmode/ue_usage_setting",
    "/nv/item_files/modem/mmode/sms_domain_pref",
    "/nv/item_files/modem/mmode/volte_sr_control",
    "/nv/item_files/modem/mmode/mid_call_srvcc_info",
    "/nv/item_files/modem/mmode/lte_disable_duration",
    /* MCFG auto-selection & 3GPP PS profile pointers (critical on MSM8992) */
    "/nv/item_files/mcfg/mcfg_autoselect_by_uim",
    "/nv/item_files/mcfg/mcfg_segment_loading_mode",
    "/nv/item_files/modem/data/3gpp/ps/3gpp_Scell_pdp_prof_num",
    "/nv/item_files/modem/data/3gpp/ps/embedded_call_prof_nums",
    "/nv/item_files/modem/data/3gpp/ps/tethered_call_prof_nums"
};

static void emit_diag_status_event(const char *stage) {
    msm8992_diag_status_t st;
    int rc = msm8992_read_diag_status(&POSIX_OPS, &st);
    printf("{\"event\":\"diag_status\",\"stage\":\"%s\",\"debugfs_rc\":%d,\"parsed\":%s,"
           "\"logging_mode\":%d,\"usb_connected\":%d,\"real_time_local\":%d,\"has_real_time\":%s}\n",
           stage, rc, st.parsed ? "true" : "false",
           st.logging_mode, st.usb_connected, st.real_time_local,
           st.has_real_time_local ? "true" : "false");
    fflush(stdout);
}

static int efs_stat_one(int fd, const char *path, pp_wide_stat *st_out, int *err_pkt_out) {
    uint8_t req[300];
    uint8_t rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    if (st_out) memset(st_out, 0, sizeof(*st_out));
    int slen = pp_wide_build_stat(req, sizeof(req), path);
    if (slen <= 0) return 20;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 15u, req, (size_t)slen,
                                   rsp, sizeof(rsp), &rsp_len, err_pkt_out);
    if (rc != 0) return rc;
    return pp_wide_parse_stat(rsp, rsp_len, st_out) == 0 ? 0 : 28;
}

static int efs_get_one(int fd, const char *path, uint32_t expected_len,
                       uint8_t *buf_out, size_t buf_cap,
                       int32_t *nbytes_out, uint32_t *err_out, int *err_pkt_out) {
    uint8_t req[320];
    uint8_t rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    uint16_t seq = g_seq++;
    int glen = pp_wide_build_get(req, sizeof(req), path, expected_len, seq);
    if (glen <= 0) return 20;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 39u, req, (size_t)glen,
                                   rsp, sizeof(rsp), &rsp_len, err_pkt_out);
    if (rc != 0) return rc;
    return pp_wide_parse_get(rsp, rsp_len, seq, nbytes_out, err_out, buf_out, buf_cap) == 0 ? 0 : 29;
}

static int efs_regfile_close_ro(int fd, int32_t efs_fd, uint32_t *err_out) {
    uint8_t req[32];
    uint8_t rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int clen = pp_regfile_build_close(req, sizeof(req), efs_fd);
    if (clen <= 0) return 50;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 3u, req, (size_t)clen,
                                   rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    return pp_regfile_parse_close(rsp, rsp_len, err_out) == 0 ? 0 : 50;
}

static int efs_regfile_read_ro(int fd, const char *path, uint32_t total_len,
                               uint8_t *out_buf, size_t out_cap,
                               uint32_t *bytes_got_out, uint32_t *err_out) {
    uint8_t req[320];
    uint8_t rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    int32_t efs_fd = -1;
    uint32_t open_err = 0xffffffffu;
    uint32_t close_err = 0xffffffffu;
    uint32_t off = 0u;

    if (bytes_got_out) *bytes_got_out = 0u;
    if (err_out) *err_out = 0xffffffffu;
    if (total_len > out_cap) total_len = (uint32_t)out_cap;

    int olen = pp_regfile_build_open(req, sizeof(req), PP_REGFILE_O_RDONLY, 0, path);
    if (olen <= 0) return 51;
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 2u, req, (size_t)olen,
                                   rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) return rc;
    if (pp_regfile_parse_open(rsp, rsp_len, &efs_fd, &open_err) != 0) return 52;
    if (open_err != 0u) {
        if (err_out) *err_out = open_err;
        return 53;
    }

    while (off < total_len) {
        uint32_t chunk = total_len - off;
        int32_t br = -1;
        uint32_t rerr = 0xffffffffu;
        if (chunk > PP_REGFILE_IO_CHUNK) chunk = PP_REGFILE_IO_CHUNK;
        int rlen = pp_regfile_build_read(req, sizeof(req), efs_fd, chunk, off);
        if (rlen <= 0) {
            (void)efs_regfile_close_ro(fd, efs_fd, &close_err);
            return 54;
        }
        rc = msm8992_diag_exchange(&POSIX_OPS, fd, 4u, req, (size_t)rlen,
                                   rsp, sizeof(rsp), &rsp_len, &err_pkt);
        if (rc != 0 || pp_regfile_parse_read(rsp, rsp_len, efs_fd, off, &br, &rerr,
                                             out_buf + off, (size_t)chunk) != 0) {
            (void)efs_regfile_close_ro(fd, efs_fd, &close_err);
            return rc ? rc : 54;
        }
        if (rerr != 0u) {
            if (err_out) *err_out = rerr;
            (void)efs_regfile_close_ro(fd, efs_fd, &close_err);
            return 55;
        }
        if (br <= 0) break;
        off += (uint32_t)br;
    }
    (void)efs_regfile_close_ro(fd, efs_fd, &close_err);
    if (bytes_got_out) *bytes_got_out = off;
    if (err_out) *err_out = 0u;
    return 0;
}

static void format_hex_preview(const uint8_t *buf, size_t len, char *out, size_t out_cap) {
    static const char HEX[] = "0123456789abcdef";
    if (!out || out_cap == 0u) return;
    size_t max_bytes = (out_cap - 1u) / 2u;
    if (len > max_bytes) len = max_bytes;
    for (size_t i = 0u; i < len; ++i) {
        out[i * 2u] = HEX[buf[i] >> 4];
        out[i * 2u + 1u] = HEX[buf[i] & 0x0fu];
    }
    out[len * 2u] = '\0';
}

static void extract_safe_ascii_z(const uint8_t *buf, size_t len, char *out, size_t out_cap) {
    size_t pos = 0u;
    size_t i = 0u;
    while (i < len && buf[i] != 0u && pos + 1u < out_cap) {
        if (buf[i] >= '0' && buf[i] <= '9') {
            size_t j = i;
            while (j < len && buf[j] >= '0' && buf[j] <= '9') ++j;
            if (j - i >= 6u) {
                static const char RED[] = "<num>";
                for (size_t k = 0u; RED[k] && pos + 1u < out_cap; ++k) out[pos++] = RED[k];
                i = j;
                continue;
            }
        }
        uint8_t c = buf[i++];
        if (c >= 32u && c <= 126u && c != '"' && c != '\\') {
            out[pos++] = (char)c;
        } else {
            out[pos++] = '?';
        }
    }
    out[pos] = '\0';
}

static int inspect_one_path(int fd, const char *path) {
    pp_wide_stat st;
    int err_pkt = 0;
    int rc = efs_stat_one(fd, path, &st, &err_pkt);
    if (rc != 0) {
        printf("{\"event\":\"efs_item\",\"path\":\"%s\",\"stat_rc\":%d,\"diag_err_pkt\":%d}\n",
               path, rc, err_pkt);
        fflush(stdout);
        return rc;
    }
    if (!st.present) {
        printf("{\"event\":\"efs_item\",\"path\":\"%s\",\"present\":false,\"stat_errno\":%u}\n",
               path, st.diag_errno);
        fflush(stdout);
        return 0;
    }

    uint32_t ftype = st.mode & EFS_S_IFMT;
    const char *kind = (ftype == EFS_S_IFREG) ? "S_IFREG"
                     : (ftype == EFS_S_IFITM) ? "S_IFITM"
                     : (ftype == EFS_S_IFDIR) ? "S_IFDIR"
                                              : "OTHER";
    uint8_t buf[4096];
    char sha_hex[65] = "";
    char hex_preview[129] = "";
    int read_rc = 0;
    uint32_t read_errno = 0u;
    uint32_t got_len = 0u;
    int truncated = 0;

    if (ftype == EFS_S_IFDIR) {
        read_rc = 0;
    } else if (st.size == 0u) {
        pp_regfile_sha256_hex(buf, 0u, sha_hex);
    } else if (ftype == EFS_S_IFREG) {
        uint32_t to_read = st.size;
        if (to_read > sizeof(buf)) {
            to_read = (uint32_t)sizeof(buf);
            truncated = 1;
        }
        read_rc = efs_regfile_read_ro(fd, path, to_read, buf, sizeof(buf), &got_len, &read_errno);
        if (read_rc == 0 && read_errno == 0u) {
            pp_regfile_sha256_hex(buf, got_len, sha_hex);
            if (got_len <= 64u) format_hex_preview(buf, got_len, hex_preview, sizeof(hex_preview));
        }
    } else if (st.size <= PP_WIDE_MAX_ITEM) {
        int32_t nb = -1;
        read_rc = efs_get_one(fd, path, st.size, buf, sizeof(buf), &nb, &read_errno, &err_pkt);
        if (read_rc == 0 && read_errno == 0u && nb >= 0) {
            got_len = (uint32_t)nb;
            pp_regfile_sha256_hex(buf, got_len, sha_hex);
            if (got_len <= 64u) format_hex_preview(buf, got_len, hex_preview, sizeof(hex_preview));
        }
    } else {
        /* Larger than PP_WIDE_MAX_ITEM S_IFITM: report stat metadata cleanly without failing */
        truncated = 1;
    }

    printf("{\"event\":\"efs_item\",\"path\":\"%s\",\"present\":true,\"kind\":\"%s\","
           "\"mode\":%u,\"size\":%u,\"read_rc\":%d,\"read_errno\":%u,\"read_bytes\":%u,"
           "\"truncated\":%s,\"sha256\":\"%s\",\"small_hex\":\"%s\"}\n",
           path, kind, st.mode, st.size, read_rc, read_errno, got_len,
           truncated ? "true" : "false", sha_hex, hex_preview);
    fflush(stdout);
    return 0;
}

static int inspect_pdp_profiles(int fd, const char *dump_dir) {
    for (unsigned idx = 1u; idx <= 16u; ++idx) {
        char path[64];
        pp_wide_stat st;
        int err_pkt = 0;
        snprintf(path, sizeof(path), "/pdp_profiles/profile%u", idx);
        int rc = efs_stat_one(fd, path, &st, &err_pkt);
        if (rc != 0) {
            printf("{\"event\":\"pdp_slot\",\"slot\":%u,\"path\":\"%s\",\"stat_rc\":%d,\"diag_err_pkt\":%d}\n",
                   idx, path, rc, err_pkt);
            fflush(stdout);
            return rc;
        }
        if (!st.present) {
            printf("{\"event\":\"pdp_slot\",\"slot\":%u,\"path\":\"%s\",\"present\":false,\"stat_errno\":%u}\n",
                   idx, path, st.diag_errno);
            fflush(stdout);
            continue;
        }

        uint8_t buf[2048];
        uint32_t got_len = 0u;
        uint32_t rerr = 0u;
        char sha_hex[65] = "";
        char apn_name[64] = "";
        int pdp_ver = -1, pdp_type = -1, b750 = -1, b751 = -1, b753 = -1;
        int dumped = 0;

        int rrc = efs_regfile_read_ro(fd, path, st.size, buf, sizeof(buf), &got_len, &rerr);
        if (rrc == 0 && rerr == 0u && got_len > 0u) {
            pp_regfile_sha256_hex(buf, got_len, sha_hex);
            pdp_ver = (int)buf[0];
            if (got_len >= 165u) {
                /* Standard Qualcomm 789B ds_umts_pdp_profile_type: prof_name at [2..18], pdp_type at [36], apn_name at [61..165] */
                extract_safe_ascii_z(buf + 61u, 104u, apn_name, sizeof(apn_name));
                pdp_type = (int)buf[36];
            }
            if (got_len == 789u) {
                b750 = (int)buf[750];
                b751 = (int)buf[751];
                b753 = (int)buf[753];
            }
            if (dump_dir && dump_dir[0] != '\0') {
                char out_path[512];
                snprintf(out_path, sizeof(out_path), "%s/profile%u.bin", dump_dir, idx);
                FILE *fp = fopen(out_path, "wb");
                if (fp) {
                    if (fwrite(buf, 1u, got_len, fp) == got_len) dumped = 1;
                    fclose(fp);
                }
            }
        }
        printf("{\"event\":\"pdp_slot\",\"slot\":%u,\"path\":\"%s\",\"present\":true,"
               "\"mode\":%u,\"size\":%u,\"read_rc\":%d,\"read_errno\":%u,\"read_bytes\":%u,"
               "\"sha256\":\"%s\",\"ver\":%d,\"pdp_type\":%d,\"apn_preview\":\"%s\","
               "\"b750\":%d,\"b751\":%d,\"b753\":%d,\"dumped\":%s}\n",
               idx, path, st.mode, st.size, rrc, rerr, got_len,
               sha_hex, pdp_ver, pdp_type, apn_name,
               b750, b751, b753, dumped ? "true" : "false");
        fflush(stdout);
    }
    return 0;
}

static int efs_list_one_dir(int fd, const char *dir_path) {
    uint8_t req[300];
    uint8_t rsp[PP_WIDE_MAX_PAYLOAD];
    size_t rsp_len = 0u;
    int err_pkt = 0;
    size_t plen = strlen(dir_path);
    if (plen == 0u || plen > PP_WIDE_MAX_PATH) return 20;

    /* EFS2_DIAG_OPENDIR (11): 4b 13 0b 00 + path\0 */
    req[0] = 0x4bu; req[1] = 0x13u; req[2] = 0x0bu; req[3] = 0x00u;
    memcpy(req + 4u, dir_path, plen + 1u);
    int rc = msm8992_diag_exchange(&POSIX_OPS, fd, 11u, req, 4u + plen + 1u,
                                   rsp, sizeof(rsp), &rsp_len, &err_pkt);
    if (rc != 0) {
        printf("{\"event\":\"efs_dir\",\"path\":\"%s\",\"open_rc\":%d,\"diag_err_pkt\":%d}\n",
               dir_path, rc, err_pkt);
        fflush(stdout);
        return rc;
    }
    if (rsp_len < 12u) return 60;
    uint32_t dirp = rd_le32_local(rsp + 4u);
    uint32_t oerr = rd_le32_local(rsp + 8u);
    if (oerr != 0u || dirp == 0u) {
        printf("{\"event\":\"efs_dir\",\"path\":\"%s\",\"present\":false,\"open_errno\":%u}\n",
               dir_path, oerr);
        fflush(stdout);
        return 0;
    }

    unsigned count = 0u;
    int read_fail = 0;
    for (int32_t seq = 1; seq <= 512; ++seq) {
        /* EFS2_DIAG_READDIR (12): 4b 13 0c 00 + dirp(u32) + seqno(i32) */
        req[0] = 0x4bu; req[1] = 0x13u; req[2] = 0x0cu; req[3] = 0x00u;
        wr_le32_local(req + 4u, dirp);
        wr_le32_local(req + 8u, (uint32_t)seq);
        rc = msm8992_diag_exchange(&POSIX_OPS, fd, 12u, req, 12u,
                                   rsp, sizeof(rsp), &rsp_len, &err_pkt);
        if (rc != 0 || rsp_len < 40u) {
            printf("{\"event\":\"efs_dir_err\",\"path\":\"%s\",\"seq\":%d,\"rc\":%d,\"rsp_len\":%zu}\n",
                   dir_path, seq, rc, rsp_len);
            fflush(stdout);
            read_fail = rc ? rc : 61;
            break;
        }
        uint32_t rerr = rd_le32_local(rsp + 12u);
        int32_t etype = (int32_t)rd_le32_local(rsp + 16u);
        uint32_t emode = rd_le32_local(rsp + 20u);
        uint32_t esize = rd_le32_local(rsp + 24u);
        if (rerr != 0u) {
            printf("{\"event\":\"efs_dir_err\",\"path\":\"%s\",\"seq\":%d,\"read_errno\":%u}\n",
                   dir_path, seq, rerr);
            fflush(stdout);
            read_fail = 62;
            break;
        }
        if (rsp_len == 40u || rsp[40] == 0u) break;
        char safe_name[256];
        extract_safe_ascii_z(rsp + 40u, rsp_len - 40u, safe_name, sizeof(safe_name));
        printf("{\"event\":\"efs_dirent\",\"dir\":\"%s\",\"name\":\"%s\",\"entry_type\":%d,\"mode\":%u,\"size\":%u}\n",
               dir_path, safe_name, etype, emode, esize);
        fflush(stdout);
        ++count;
    }

    /* EFS2_DIAG_CLOSEDIR (13): 4b 13 0d 00 + dirp(u32) */
    req[0] = 0x4bu; req[1] = 0x13u; req[2] = 0x0du; req[3] = 0x00u;
    wr_le32_local(req + 4u, dirp);
    (void)msm8992_diag_exchange(&POSIX_OPS, fd, 13u, req, 8u, rsp, sizeof(rsp), &rsp_len, &err_pkt);
    printf("{\"event\":\"efs_dir\",\"path\":\"%s\",\"present\":true,\"entries\":%u,\"ok\":%s}\n",
           dir_path, count, read_fail == 0 ? "true" : "false");
    fflush(stdout);
    return read_fail;
}

static int dump_one_efs_file(int fd, const char *path, const char *out_file) {
    pp_wide_stat st;
    memset(&st, 0, sizeof(st));
    int err_pkt = 0;
    int rc = efs_stat_one(fd, path, &st, &err_pkt);
    if (rc != 0 || !st.present) {
        printf("{\"event\":\"dump_file\",\"path\":\"%s\",\"ok\":false,\"rc\":%d,\"present\":%s}\n",
               path, rc, st.present ? "true" : "false");
        fflush(stdout);
        return rc ? rc : 11;
    }
    uint8_t buf[16384];
    int truncated = (st.size > sizeof(buf)) ? 1 : 0;
    uint32_t to_read = truncated ? (uint32_t)sizeof(buf) : st.size;
    uint32_t got = 0u, rerr = 0u;
    uint32_t ftype = st.mode & EFS_S_IFMT;
    if (ftype == EFS_S_IFREG) {
        rc = efs_regfile_read_ro(fd, path, to_read, buf, sizeof(buf), &got, &rerr);
    } else if (to_read <= PP_WIDE_MAX_ITEM) {
        int32_t nb = -1;
        rc = efs_get_one(fd, path, to_read, buf, sizeof(buf), &nb, &rerr, &err_pkt);
        if (rc == 0 && nb >= 0) got = (uint32_t)nb;
    } else {
        return 12;
    }
    if (rc != 0 || rerr != 0u) {
        printf("{\"event\":\"dump_file\",\"path\":\"%s\",\"ok\":false,\"read_rc\":%d,\"read_errno\":%u}\n",
               path, rc, rerr);
        fflush(stdout);
        return rc ? rc : 13;
    }
    FILE *fp = fopen(out_file, "wb");
    if (!fp) return 14;
    size_t w = fwrite(buf, 1u, got, fp);
    fclose(fp);
    if (w != got) return 15;
    char sha[65];
    pp_regfile_sha256_hex(buf, got, sha);
    printf("{\"event\":\"dump_file\",\"path\":\"%s\",\"ok\":%s,\"truncated\":%s,\"size\":%u,\"dumped\":%u,\"sha256\":\"%s\"}\n",
           path, truncated ? "false" : "true", truncated ? "true" : "false", st.size, got, sha);
    fflush(stdout);
    return truncated ? 16 : 0;
}

enum {
    OP_PLAN_ONLY = 0,
    OP_DIAG_PING = 1,
    OP_INSPECT_IMS_MCFG = 2,
    OP_INSPECT_PDP = 3,
    OP_RESTORE_USB = 4,
    OP_LIST_DIRS = 5,
    OP_READ_PATHS = 6,
    OP_DUMP_FILE = 7
};

int main(int argc, char **argv) {
    int op = OP_PLAN_ONLY;
    const char *dump_dir = NULL;
    int extra_start = 2;

    if (argc == 1) {
        op = OP_PLAN_ONLY;
    } else if (argc == 2 && strcmp(argv[1], "--diag-ping") == 0) {
        op = OP_DIAG_PING;
    } else if (argc == 2 && strcmp(argv[1], "--inspect-ims-mcfg") == 0) {
        op = OP_INSPECT_IMS_MCFG;
    } else if ((argc == 2 || argc == 3) && strcmp(argv[1], "--inspect-pdp-profiles") == 0) {
        op = OP_INSPECT_PDP;
        if (argc == 3) dump_dir = argv[2];
    } else if (argc == 2 && strcmp(argv[1], "--restore-usb") == 0) {
        op = OP_RESTORE_USB;
    } else if (argc >= 3 && strcmp(argv[1], "--list-dirs") == 0) {
        op = OP_LIST_DIRS;
        extra_start = 2;
    } else if (argc >= 3 && strcmp(argv[1], "--read-paths") == 0) {
        op = OP_READ_PATHS;
        extra_start = 2;
    } else if (argc == 4 && strcmp(argv[1], "--dump-file") == 0) {
        op = OP_DUMP_FILE;
    } else {
        fprintf(stderr, "Usage: %s [--diag-ping | --inspect-ims-mcfg | --inspect-pdp-profiles [dump_dir] | --list-dirs <dir...> | --read-paths <path...> | --dump-file <efs> <out> | --restore-usb]\n", argv[0]);
        return 2;
    }

    if (op == OP_PLAN_ONLY) {
        printf("{\"mode\":\"plan_only\",\"device_accessed\":false,\"readonly_only\":true,"
               "\"target\":\"msm8992-linux3.10-arm64\",\"ptr_size\":%zu,\"managed_inspect_paths\":%zu}\n",
               sizeof(void *), sizeof(IMS_MCFG_PATHS) / sizeof(IMS_MCFG_PATHS[0]));
        fflush(stdout);
        return 0;
    }

    alarm(120u);
    printf("{\"event\":\"identity\",\"tool\":\"venice_diag_inspect_arm64\",\"readonly_only\":true,"
           "\"uid\":%u,\"pid\":%d,\"ptr_size\":%zu,\"op\":%d}\n",
           (unsigned)getuid(), (int)getpid(), sizeof(void *), op);
    fflush(stdout);

    if (getuid() != 0u) {
        printf("{\"event\":\"error\",\"reason\":\"uid_not_root\"}\n");
        fflush(stdout);
        return 3;
    }

    emit_diag_status_event("before");

    int fd = open("/dev/diag", O_RDWR | O_CLOEXEC);
    int open_err = (fd < 0) ? errno : 0;
    printf("{\"event\":\"open\",\"path\":\"/dev/diag\",\"fd\":%d,\"errno\":%d}\n", fd, open_err);
    fflush(stdout);
    if (fd < 0) return 5;

    int failure = 0;
    if (op == OP_RESTORE_USB) {
        int raw_rc = 0;
        int sw_rc = msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_USB, &raw_rc);
        printf("{\"event\":\"ioctl_switch\",\"mode\":%d,\"raw_rc\":%d,\"errno\":%d,\"ok\":%s}\n",
               MSM8992_DIAG_MODE_USB, raw_rc, (raw_rc < 0) ? errno : 0, (sw_rc == 0) ? "true" : "false");
        fflush(stdout);
        if (sw_rc != 0) failure = 6;
    } else {
        int raw_rc = 0;
        int sw_rc = msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_CALLBACK, &raw_rc);
        printf("{\"event\":\"ioctl_switch\",\"mode\":%d,\"raw_rc\":%d,\"errno\":%d,\"ok\":%s}\n",
               MSM8992_DIAG_MODE_CALLBACK, raw_rc, (raw_rc < 0) ? errno : 0, (sw_rc == 0) ? "true" : "false");
        fflush(stdout);
        emit_diag_status_event("after_callback_switch");
        if (sw_rc != 0) {
            failure = 6;
        } else if (op == OP_DIAG_PING) {
            failure = inspect_one_path(fd, "/nv/item_files/ims/IMS_enable");
        } else if (op == OP_INSPECT_IMS_MCFG) {
            size_t count = sizeof(IMS_MCFG_PATHS) / sizeof(IMS_MCFG_PATHS[0]);
            for (size_t i = 0u; i < count; ++i) {
                int rc = inspect_one_path(fd, IMS_MCFG_PATHS[i]);
                if (rc != 0 && failure == 0) {
                    failure = rc;
                    break;
                }
            }
        } else if (op == OP_INSPECT_PDP) {
            failure = inspect_pdp_profiles(fd, dump_dir);
        } else if (op == OP_LIST_DIRS) {
            for (int i = extra_start; i < argc; ++i) {
                int rc = efs_list_one_dir(fd, argv[i]);
                if (rc != 0 && failure == 0) {
                    failure = rc;
                    break;
                }
            }
        } else if (op == OP_READ_PATHS) {
            for (int i = extra_start; i < argc; ++i) {
                int rc = inspect_one_path(fd, argv[i]);
                if (rc != 0 && failure == 0) {
                    failure = rc;
                    break;
                }
            }
        } else if (op == OP_DUMP_FILE) {
            failure = dump_one_efs_file(fd, argv[2], argv[3]);
        }

        /* Always restore USB_MODE (1) before closing */
        int restore_raw_rc = 0;
        int restore_rc = msm8992_switch_logging_mode(&POSIX_OPS, fd, MSM8992_DIAG_MODE_USB, &restore_raw_rc);
        printf("{\"event\":\"ioctl_restore\",\"mode\":%d,\"raw_rc\":%d,\"errno\":%d,\"ok\":%s}\n",
               MSM8992_DIAG_MODE_USB, restore_raw_rc, (restore_raw_rc < 0) ? errno : 0,
               (restore_rc == 0) ? "true" : "false");
        fflush(stdout);
        if (restore_rc != 0 && failure == 0) failure = 8;
    }

    int close_rc = close(fd);
    printf("{\"event\":\"close\",\"rc\":%d}\n", close_rc);
    fflush(stdout);
    emit_diag_status_event("after");

    if (close_rc != 0 && failure == 0) failure = 9;
    printf("{\"event\":\"result\",\"readonly_only\":true,\"op\":%d,\"code\":%d,\"ok\":%s}\n",
           op, failure, (failure == 0) ? "true" : "false");
    fflush(stdout);
    return failure;
}
