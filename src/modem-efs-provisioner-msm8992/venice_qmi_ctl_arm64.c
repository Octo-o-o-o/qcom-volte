/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* BlackBerry Priv (venice / MSM8992 / ARM64) QMI WDS Profile + IMSS Control Helper.
 *
 * Separate from read-only `libimsa_probe_arm64.so`. Uses Priv's `/vendor/lib64/libqmi_client_qmux.so`.
 * Modes:
 *   --create-ims-profile         Create native 3GPP IPV4V6 "ims" profile via QMI_WDS 0x0028
 *                                (im_cn_flag=1, request_pcscf_pco=1, apn_disabled=0) and verify via 0x002B.
 *   --delete-profile <idx>       Delete 3GPP profile <idx> (must be >= 3) via QMI_WDS 0x002A.
 *   --imss-enable-volte          Run verified `imsa_run_imss_enable_volte()` (QMI_IMSS 0x36/0x53/0x21).
 */
#if !defined(QCOM64_FREESTANDING) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "imsa_probe_v3.h"

#if defined(QCOM64_FREESTANDING)
struct Timespec64 { long sec; long nsec; };
extern unsigned getuid(void);
extern int getpid(void);
extern unsigned alarm(unsigned);
extern int strcmp(const char *, const char *);
extern int printf(const char *, ...);
extern int fflush(void *);
extern int nanosleep(const struct Timespec64 *, struct Timespec64 *);
extern void *dlopen(const char *, int);
extern void *dlsym(void *, const char *);
extern void _exit(int) __attribute__((noreturn));
extern int __system_property_get(const char *, char *);

static void pause_ms(unsigned ms) {
    struct Timespec64 t = { (long)(ms / 1000u), (long)(ms % 1000u) * 1000000L };
    (void)nanosleep(&t, 0);
}
#else
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
extern int __system_property_get(const char *, char *);
static void pause_ms(unsigned ms) {
    struct timespec t = { (time_t)(ms / 1000u), (long)(ms % 1000u) * 1000000L };
    (void)nanosleep(&t, NULL);
}
#endif

#define QMI_QMUX_LIB_PATH "/vendor/lib64/libqmi_client_qmux.so"
#define QMI_WDS_CREATE_PROFILE 0x0027u
#define QMI_WDS_DELETE_PROFILE 0x0029u
#define QMI_SVC_DSD            0x2Au
#define QMI_DSD_GET_SYS_STATUS 0x0024u
#define QMI_DSD_SET_APN_PREF   0x0029u
#define QMI_DSD_SET_APN_INFO   0x0032u
#define QMI_DSD_GET_APN_INFO   0x0033u

static int g_rx_done = 0;
static uint16_t g_exp_txn = 0u;
static uint16_t g_exp_msg = 0u;
static int g_rx_len = 0;
static uint8_t g_rx_buf[1024];

static uint16_t rd16(const uint8_t *p) { return (uint16_t)((unsigned)p[0] | ((unsigned)p[1] << 8)); }

static void ctl_rx_cb(int conn, int service, int client, unsigned char flags, unsigned char *buf, int len) {
    (void)conn; (void)service; (void)client; (void)flags;
    if (!buf || len < 7 || len > (int)sizeof(g_rx_buf)) return;
    if (buf[0] != 0x02u) return;
    if (rd16(buf + 1u) != g_exp_txn || rd16(buf + 3u) != g_exp_msg) return;
    for (int i = 0; i < len; ++i) g_rx_buf[i] = buf[i];
    g_rx_len = len;
    __atomic_store_n(&g_rx_done, 1, __ATOMIC_RELEASE);
}

static uint16_t g_txn = 0x2100u;

static int send_qmi_svc(const QmiPoints *pts, void *handle, int svc, unsigned char cl, uint16_t msg_id,
                        const uint8_t *tlvs, size_t tlvs_len, uint16_t *qr_out, uint16_t *qe_out) {
    typedef struct {
        uint32_t prefix[QMI_SEND_HEADROOM / 4];
        uint8_t request[256];
    } Tx;
    Tx tx;
    for (size_t i = 0u; i < sizeof(tx.prefix) / sizeof(tx.prefix[0]); ++i) tx.prefix[i] = 0u;
    uint16_t txn = ++g_txn;
    int rlen = qmi_build_sdu_req(tx.request, sizeof(tx.request), txn, msg_id, tlvs, tlvs_len);
    if (rlen <= 0) return -1;
    g_exp_txn = txn;
    g_exp_msg = msg_id;
    g_rx_len = 0;
    __atomic_store_n(&g_rx_done, 0, __ATOMIC_RELEASE);
    int src = pts->send(handle, QMI_CONN_RMNET_0, svc, cl, tx.request, rlen);
    if (src != 0) return src;
    for (unsigned i = 0u; i < 80u; ++i) {
        if (__atomic_load_n(&g_rx_done, __ATOMIC_ACQUIRE)) break;
        pause_ms(25u);
    }
    if (!__atomic_load_n(&g_rx_done, __ATOMIC_ACQUIRE)) return -20;
    if (qmi_parse_result_tlv(g_rx_buf, (size_t)g_rx_len, qr_out, qe_out) != 0) return -21;
    return 0;
}

static int send_wds(const QmiPoints *pts, void *handle, unsigned char cl, uint16_t msg_id,
                    const uint8_t *tlvs, size_t tlvs_len, uint16_t *qr_out, uint16_t *qe_out) {
    return send_qmi_svc(pts, handle, QMI_SVC_WDS, cl, msg_id, tlvs, tlvs_len, qr_out, qe_out);
}

static void dump_rx_tlvs(const char *tag, int rc, uint16_t qr, uint16_t qe) {
    static const char H[] = "0123456789abcdef";
    printf("{\"event\":\"%s\",\"rc\":%d,\"result\":%u,\"error\":%u,\"rx_len\":%d,\"tlvs\":[",
           tag, rc, (unsigned)qr, (unsigned)qe, g_rx_len);
    if (rc == 0 && g_rx_len >= 7) {
        size_t pos = 7u;
        int first = 1;
        while (pos + 3u <= (size_t)g_rx_len) {
            uint8_t t = g_rx_buf[pos];
            uint16_t l = rd16(g_rx_buf + pos + 1u);
            pos += 3u;
            if (pos + l > (size_t)g_rx_len) break;
            if (!first) printf(",");
            first = 0;
            printf("{\"t\":%u,\"l\":%u,\"hex\":\"", (unsigned)t, (unsigned)l);
            size_t m = l < 64u ? l : 64u;
            for (size_t i = 0u; i < m; ++i) {
                uint8_t b = g_rx_buf[pos + i];
                printf("%c%c", H[b >> 4], H[b & 0xfu]);
            }
            printf("\"}");
            pos += l;
        }
    }
    printf("]}\n");
    fflush(0);
}

static int run_dsd_dump_idl(void) {
    struct idl_svc_msg { uint16_t mid; uint16_t tidx; uint16_t maxlen; };
    struct idl_msg_ent { uint32_t c_sz; const uint8_t *enc; };
    struct idl_type_tbl {
        uint16_t n_types; uint16_t n_msgs; uint8_t n_ref;
        const struct idl_msg_ent *p_types;
        const struct idl_msg_ent *p_msgs;
        const void **p_ref;
    };
    struct idl_svc_obj {
        uint32_t lib_ver; uint32_t idl_ver; uint32_t svc_id; uint32_t max_len;
        uint16_t n_msgs[3];
        const struct idl_svc_msg *msgs[3];
        const struct idl_type_tbl *tt;
        uint32_t minor_ver;
    };
    typedef const struct idl_svc_obj *(*GetSvcFn)(int32_t, int32_t, int32_t);
    void *h = dlopen("/vendor/lib64/libqmiservices.so", 2);
    if (!h) { printf("{\"event\":\"dlopen_fail\"}\n"); return -1; }
    GetSvcFn fn = (GetSvcFn)dlsym(h, "dsd_get_service_object_internal_v01");
    if (!fn) { printf("{\"event\":\"dlsym_fail\"}\n"); return -2; }
    const struct idl_svc_obj *o = fn(1, 24, 6);
    if (!o) {
        for (int32_t m = 0; m <= 48 && !o; ++m) o = fn(1, m, 6);
    }
    if (!o || !o->tt) { printf("{\"event\":\"svc_null\"}\n"); return -3; }
    static const char H[] = "0123456789abcdef";
    printf("{\"event\":\"dsd_idl\",\"svc_id\":%u,\"n_req\":%u,\"n_types\":%u,\"n_msgs\":%u,\"minor\":%u}\n",
           (unsigned)o->svc_id, (unsigned)o->n_msgs[0], (unsigned)o->tt->n_types, (unsigned)o->tt->n_msgs, (unsigned)o->minor_ver);
    for (uint16_t i = 0u; i < o->n_msgs[0]; ++i) {
        uint16_t mid = o->msgs[0][i].mid;
        uint16_t tidx = o->msgs[0][i].tidx;
        uint16_t ml = o->msgs[0][i].maxlen;
        if (mid < 0x0029u || mid > 0x0038u) continue;
        const struct idl_msg_ent *e = (tidx < o->tt->n_msgs) ? &o->tt->p_msgs[tidx] : 0;
        printf("{\"kind\":\"req\",\"mid\":\"0x%04x\",\"tidx\":%u,\"ml\":%u,\"csz\":%u,\"enc\":\"",
               (unsigned)mid, (unsigned)tidx, (unsigned)ml, e ? (unsigned)e->c_sz : 0u);
        if (e && e->enc) {
            for (size_t k = 0u; k < 24u; ++k) {
                uint8_t b = e->enc[k];
                printf("%c%c", H[b >> 4], H[b & 0xfu]);
            }
        }
        printf("\"}\n");
    }
    for (uint16_t t = 0u; t < o->tt->n_types && t < 16u; ++t) {
        const struct idl_msg_ent *e = &o->tt->p_types[t];
        printf("{\"kind\":\"type\",\"idx\":%u,\"csz\":%u,\"enc\":\"", (unsigned)t, (unsigned)e->c_sz);
        if (e->enc) {
            for (size_t k = 0u; k < 24u; ++k) {
                uint8_t b = e->enc[k];
                printf("%c%c", H[b >> 4], H[b & 0xfu]);
            }
        }
        printf("\"}\n");
    }
    fflush(0);
    return 0;
}

static int run_dsd_ops(const QmiPoints *pts, int do_set) {
    void *handle = 0;
    int irc = pts->init(ctl_rx_cb, 0, 0, &handle);
    if (irc != 0 || !handle) return -11;
    unsigned char cl = 0u;
    int aerr = -1, rerr = -1;
    int arc = pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_DSD, &cl, &aerr);
    printf("{\"event\":\"qmi_alloc\",\"service\":42,\"rc\":%d,\"err\":%d,\"client\":%u}\n", arc, aerr, (unsigned)cl);
    fflush(0);
    int ret = -12;
    if (arc == 0 && aerr == 0) {
        uint16_t qr = 0xffffu, qe = 0xffffu;
        int rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_GET_SYS_STATUS, 0, 0u, &qr, &qe);
        dump_rx_tlvs("dsd_get_sys_status_before", rc, qr, qe);

        for (uint8_t at = 0u; at <= 1u; ++at) {
            uint8_t req[7] = { 0x01u, 0x04u, 0x00u, at, 0u, 0u, 0u };
            rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_GET_APN_INFO, req, sizeof(req), &qr, &qe);
            dump_rx_tlvs(at == 0u ? "dsd_get_apn_default" : "dsd_get_apn_ims_before", rc, qr, qe);
        }

        if (do_set) {
            /* 1. QMI_DSD_SET_APN_INFO (0x0032):
             * TLV 0x01 is aggregate type[7]: { u32 apn_type (1=IMS), u8 len (3), "ims" } */
            static const uint8_t SET_APN_AGG_LEN[] = {
                0x01u, 0x08u, 0x00u,
                0x01u, 0x00u, 0x00u, 0x00u,
                0x03u, 'i', 'm', 's'
            };
            rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_SET_APN_INFO, SET_APN_AGG_LEN, sizeof(SET_APN_AGG_LEN), &qr, &qe);
            dump_rx_tlvs("dsd_set_apn_ims_agg_len", rc, qr, qe);
            if (rc != 0 || qr != 0u) {
                /* Fallback: aggregate without length byte (or with NUL) */
                static const uint8_t SET_APN_AGG_RAW[] = {
                    0x01u, 0x07u, 0x00u,
                    0x01u, 0x00u, 0x00u, 0x00u,
                    'i', 'm', 's'
                };
                rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_SET_APN_INFO, SET_APN_AGG_RAW, sizeof(SET_APN_AGG_RAW), &qr, &qe);
                dump_rx_tlvs("dsd_set_apn_ims_agg_raw", rc, qr, qe);
            }
            /* 2. QMI_DSD_SET_APN_PREFERRED_SYSTEM (0x0029):
             * TLV 0x01 is aggregate type[5]: { u8 len (3), "ims", u32 pref_sys (0=WWAN/3GPP) } */
            static const uint8_t SET_PREF_U32[] = {
                0x01u, 0x08u, 0x00u,
                0x03u, 'i', 'm', 's',
                0x00u, 0x00u, 0x00u, 0x00u
            };
            rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_SET_APN_PREF, SET_PREF_U32, sizeof(SET_PREF_U32), &qr, &qe);
            dump_rx_tlvs("dsd_set_apn_pref_u32", rc, qr, qe);
            if (rc != 0 || qr != 0u) {
                static const uint8_t SET_PREF_U64[] = {
                    0x01u, 0x0Cu, 0x00u,
                    0x03u, 'i', 'm', 's',
                    0x00u, 0x00u, 0x00u, 0x00u, 0x00u, 0x00u, 0x00u, 0x00u
                };
                rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_SET_APN_PREF, SET_PREF_U64, sizeof(SET_PREF_U64), &qr, &qe);
                dump_rx_tlvs("dsd_set_apn_pref_u64", rc, qr, qe);
            }

            pause_ms(500u);
            uint8_t greq[7] = { 0x01u, 0x04u, 0x00u, 0x01u, 0u, 0u, 0u };
            rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_GET_APN_INFO, greq, sizeof(greq), &qr, &qe);
            dump_rx_tlvs("dsd_get_apn_ims_after", rc, qr, qe);
            rc = send_qmi_svc(pts, handle, QMI_SVC_DSD, cl, QMI_DSD_GET_SYS_STATUS, 0, 0u, &qr, &qe);
            dump_rx_tlvs("dsd_get_sys_status_after", rc, qr, qe);
        }
        ret = 0;
        (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_DSD, cl, &rerr);
    }
    (void)pts->down(handle);
    return ret;
}

static int run_create_ims(const QmiPoints *pts) {
    void *handle = 0;
    int irc = pts->init(ctl_rx_cb, 0, 0, &handle);
    if (irc != 0 || !handle) return -11;
    unsigned char cl = 0u;
    int aerr = -1, rerr = -1;
    int arc = pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, &cl, &aerr);
    printf("{\"event\":\"qmi_alloc\",\"service\":1,\"rc\":%d,\"err\":%d,\"client\":%u}\n", arc, aerr, (unsigned)cl);
    fflush(0);
    int ret = -12;
    if (arc == 0 && aerr == 0) {
        /* First check if an "ims" profile already exists in 3GPP slots 1..16 */
        int existing_idx = -1;
        for (uint8_t idx = 1u; idx <= 16u; ++idx) {
            uint8_t greq[5] = { 0x01u, 0x02u, 0x00u, 0x00u, idx };
            uint16_t gqr = 0xffffu, gqe = 0xffffu;
            if (send_wds(pts, handle, cl, QMI_WDS_GET_PROFILE_SETTINGS, greq, sizeof(greq), &gqr, &gqe) == 0 && gqr == 0u) {
                WdsProfileDecoded d;
                if (wds_decode_profile(g_rx_buf, (size_t)g_rx_len, &d) == 0 && d.apn_is_ims) {
                    existing_idx = (int)idx;
                    break;
                }
            }
        }

        int created_idx = existing_idx;
        if (existing_idx > 0) {
            printf("{\"event\":\"wds_create_ims\",\"already_exists\":true,\"created_index\":%d,\"rc\":0,\"result\":0,\"error\":0}\n",
                   existing_idx);
            fflush(0);
        } else {
            /* Verified libqmi / MPSS.BO.2.6 QMI_WDS_CREATE_PROFILE (0x0027) TLVs:
             * TLV 0x01 (1B) = 0x00  (profile_type = 3GPP)
             * TLV 0x10 (3B) = "ims" (profile_name)
             * TLV 0x11 (1B) = 0x03  (pdp_type = IPV4V6)
             * TLV 0x14 (3B) = "ims" (apn_name)
             * TLV 0x1F (1B) = 0x01  (pcscf_addr_using_pco = true)
             * TLV 0x22 (1B) = 0x01  (im_cn_flag = true)
             * TLV 0x2F (1B) = 0x00  (apn_disabled_flag = false) */
            static const uint8_t REQ_CREATE[] = {
                0x01u, 0x01u, 0x00u, 0x00u,
                0x10u, 0x03u, 0x00u, 'i', 'm', 's',
                0x11u, 0x01u, 0x00u, 0x03u,
                0x14u, 0x03u, 0x00u, 'i', 'm', 's',
                0x1Fu, 0x01u, 0x00u, 0x01u,
                0x22u, 0x01u, 0x00u, 0x01u,
                0x2Fu, 0x01u, 0x00u, 0x00u
            };
            uint16_t qr = 0xffffu, qe = 0xffffu;
            int rc = send_wds(pts, handle, cl, QMI_WDS_CREATE_PROFILE, REQ_CREATE, sizeof(REQ_CREATE), &qr, &qe);
            uint16_t ext_err = 0u;
            if (rc == 0) {
                const uint8_t *v = 0;
                uint16_t l = 0u;
                if (qmi_find_tlv(g_rx_buf, (size_t)g_rx_len, 0x01u, &v, &l) == 1 && l >= 2u) {
                    created_idx = (int)v[1];
                }
                if (qmi_find_tlv(g_rx_buf, (size_t)g_rx_len, 0xE0u, &v, &l) == 1 && l == 2u) {
                    ext_err = rd16(v);
                }
            }
            printf("{\"event\":\"wds_create_ims\",\"already_exists\":false,\"rc\":%d,\"result\":%u,\"error\":%u,\"ext_err\":%u,\"created_index\":%d}\n",
                   rc, (unsigned)qr, (unsigned)qe, (unsigned)ext_err, created_idx);
            fflush(0);
        }

        if (created_idx > 0) {
            uint8_t get_req[5] = { 0x01u, 0x02u, 0x00u, 0x00u, (uint8_t)created_idx };
            uint16_t gqr = 0xffffu, gqe = 0xffffu;
            int grc = send_wds(pts, handle, cl, QMI_WDS_GET_PROFILE_SETTINGS, get_req, sizeof(get_req), &gqr, &gqe);
            WdsProfileDecoded dec;
            int drc = (grc == 0) ? wds_decode_profile(g_rx_buf, (size_t)g_rx_len, &dec) : -1;
            int pcscf_pco = -1, im_cn = -1, apn_dis = -1;
            const uint8_t *v = 0;
            uint16_t l = 0u;
            if (grc == 0 && gqr == 0u) {
                if (qmi_find_tlv(g_rx_buf, (size_t)g_rx_len, 0x1Fu, &v, &l) == 1 && l >= 1u) pcscf_pco = (int)v[0];
                if (qmi_find_tlv(g_rx_buf, (size_t)g_rx_len, 0x22u, &v, &l) == 1 && l >= 1u) im_cn = (int)v[0];
                if (qmi_find_tlv(g_rx_buf, (size_t)g_rx_len, 0x2Fu, &v, &l) == 1 && l >= 1u) apn_dis = (int)v[0];
            }
            printf("{\"event\":\"wds_verify_created\",\"index\":%d,\"rc\":%d,\"drc\":%d,\"result\":%u,\"error\":%u,"
                   "\"pdp_type\":%d,\"apn_is_ims\":%s,\"prof_name_is_ims\":%s,\"pcscf_pco_0x1f\":%d,\"im_cn_0x22\":%d,\"apn_disabled_0x2f\":%d}\n",
                   created_idx, grc, drc, (unsigned)gqr, (unsigned)gqe,
                   dec.has_pdp_type ? (int)dec.pdp_type : -1,
                   dec.apn_is_ims ? "true" : "false",
                   dec.prof_name_is_ims ? "true" : "false",
                   pcscf_pco, im_cn, apn_dis);
            fflush(0);
            ret = (grc == 0 && gqr == 0u && dec.apn_is_ims) ? 0 : -13;
        }
        (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, cl, &rerr);
    }
    (void)pts->down(handle);
    return ret;
}

static int run_delete_profile(const QmiPoints *pts, uint8_t idx) {
    if (idx < 3u || idx > 16u) {
        printf("{\"event\":\"error\",\"reason\":\"refuse_delete_slot_lt_3\",\"index\":%u}\n", (unsigned)idx);
        fflush(0);
        return -10;
    }
    void *handle = 0;
    int irc = pts->init(ctl_rx_cb, 0, 0, &handle);
    if (irc != 0 || !handle) return -11;
    unsigned char cl = 0u;
    int aerr = -1, rerr = -1;
    int ret = -12;
    if (pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, &cl, &aerr) == 0 && aerr == 0) {
        uint8_t del_req[5] = { 0x01u, 0x02u, 0x00u, 0x00u, idx };
        uint16_t qr = 0xffffu, qe = 0xffffu;
        int rc = send_wds(pts, handle, cl, QMI_WDS_DELETE_PROFILE, del_req, sizeof(del_req), &qr, &qe);
        printf("{\"event\":\"wds_delete_profile\",\"index\":%u,\"rc\":%d,\"result\":%u,\"error\":%u}\n",
               (unsigned)idx, rc, (unsigned)qr, (unsigned)qe);
        fflush(0);
        ret = (rc == 0 && qr == 0u) ? 0 : -14;
        (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, cl, &rerr);
    }
    (void)pts->down(handle);
    return ret;
}

#if defined(QCOM64_FREESTANDING)
int main(int argc, char **argv, char **env) { (void)env;
#else
int main(int argc, char **argv) {
#endif
    int mode = 0;
    uint8_t del_idx = 0u;
    if (argc == 2 && strcmp(argv[1], "--create-ims-profile") == 0) mode = 1;
    else if (argc == 3 && strcmp(argv[1], "--delete-profile") == 0) {
        mode = 2;
        const char *s = argv[2];
        unsigned v = 0u;
        for (size_t i = 0u; s[i] != '\0'; ++i) {
            if (s[i] < '0' || s[i] > '9') return 2;
            v = v * 10u + (unsigned)(s[i] - '0');
        }
        del_idx = (uint8_t)v;
    } else if (argc == 2 && strcmp(argv[1], "--imss-enable-volte") == 0) mode = 3;
    else if (argc == 2 && strcmp(argv[1], "--dsd-probe") == 0) mode = 4;
    else if (argc == 2 && strcmp(argv[1], "--dsd-set-ims-apn") == 0) mode = 5;
    else if (argc == 2 && strcmp(argv[1], "--dsd-dump-idl") == 0) mode = 6;
    else {
        printf("{\"mode\":\"usage_error\"}\n");
        fflush(0);
        return 2;
    }

    alarm(60u);
    if (mode == 6) {
        int rc = run_dsd_dump_idl();
        printf("{\"event\":\"ctl_done\",\"mode\":6,\"rc\":%d}\n", rc);
        fflush(0);
        _exit(rc == 0 ? 0 : 5);
    }
    if (getuid() != 0u) return 3;
    void *lib = dlopen(QMI_QMUX_LIB_PATH, 2);
    if (!lib) return 4;
    QmiPoints pts = {
        (QmiInitFn)dlsym(lib, "qmi_qmux_if_pwr_up_init"),
        (QmiAllocFn)dlsym(lib, "qmi_qmux_if_alloc_service_client"),
        (QmiSendFn)dlsym(lib, "qmi_qmux_if_send_qmi_msg"),
        (QmiReleaseFn)dlsym(lib, "qmi_qmux_if_release_service_client"),
        (QmiDownFn)dlsym(lib, "qmi_qmux_if_pwr_down_release")
    };
    if (!pts.init || !pts.alloc || !pts.send || !pts.release || !pts.down) _exit(4);

    int rc = -1;
    if (mode == 1) rc = run_create_ims(&pts);
    else if (mode == 2) rc = run_delete_profile(&pts, del_idx);
    else if (mode == 3) rc = imsa_run_imss_enable_volte(&pts, pause_ms);
    else if (mode == 4) rc = run_dsd_ops(&pts, 0);
    else if (mode == 5) rc = run_dsd_ops(&pts, 1);

    printf("{\"event\":\"ctl_done\",\"mode\":%d,\"rc\":%d}\n", mode, rc);
    fflush(0);
    _exit(rc == 0 ? 0 : 5);
}
