/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* ARM64 (aarch64) 100% READ-ONLY QMI_WDS / QMI_IMSS / QMI_IMSA probe entrypoint.
 *
 * Links directly with unmodified `src/qmi-imsa-probe/imsa_probe_v3.c` and dynamically loads
 * `/vendor/lib64/libqmi_client_qmux.so` (verified present with all 5 `qmi_qmux_if_*` symbols
 * in BBAndroids/android_vendor_blackberry_venice lineage-18.1).
 *
 * Phase 0 Read-Only Guarantee:
 *   Only `--probe-all`, `--probe-pdc-wds` (strictly read-only GET/LIST queries), and default plan-only
 *   mode are exposed. No WDS create/delete/iface start/stop, PDC set/load/activate, or IMSS SET requests
 *   are invoked.
 */
#if !defined(QCOM64_FREESTANDING) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "imsa_probe_v3.h"

#if defined(QCOM64_FREESTANDING)
struct Timespec64 {
    long sec;
    long nsec;
};
_Static_assert(sizeof(void *) == 8 && sizeof(long) == 8 && sizeof(struct Timespec64) == 16,
               "ARM64 LP64 ABI required");

extern unsigned getuid(void);
extern int getpid(void);
extern unsigned alarm(unsigned);
extern int open(const char *, int, ...);
extern long read(int, void *, unsigned long);
extern int close(int);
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
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#ifdef __ANDROID__
#include <sys/system_properties.h>
#else
extern int __system_property_get(const char *, char *);
#endif

static void pause_ms(unsigned ms) {
    struct timespec t;
    t.tv_sec = (time_t)(ms / 1000u);
    t.tv_nsec = (long)(ms % 1000u) * 1000000L;
    (void)nanosleep(&t, NULL);
}
#endif

#if defined(__aarch64__) || defined(__x86_64__) || (defined(__SIZEOF_POINTER__) && __SIZEOF_POINTER__ == 8)
#define QMI_QMUX_LIB_PATH "/vendor/lib64/libqmi_client_qmux.so"
#else
#define QMI_QMUX_LIB_PATH "/vendor/lib/libqmi_client_qmux.so"
#endif

/* ---- Stage 0.5 Read-Only WDS Profile List + PDC Config List + DMS/NAS Explorer ---- */
#define QMI_SVC_DMS 2
#define QMI_SVC_NAS 3
#define QMI_SVC_PDC 36

#define RX_SLOT_CAP 16
#define RX_MSG_MAX  2048

/* 3-state atomic slot ownership: 0 = free, 1 = writing, 2 = ready, 3 = reading */
typedef struct {
    int state;
    int conn;
    int service;
    int client;
    unsigned char flags;
    int len;
    uint8_t buf[RX_MSG_MAX];
} RxSlot;

static RxSlot g_rx_slots[RX_SLOT_CAP];
static unsigned g_rx_write_idx = 0u;

static uint16_t loc_u16(const uint8_t *p) {
    return (uint16_t)((unsigned)p[0] | ((unsigned)p[1] << 8));
}

static uint32_t loc_u32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void loc_wr_u32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xffu);
    p[1] = (uint8_t)((v >> 8) & 0xffu);
    p[2] = (uint8_t)((v >> 16) & 0xffu);
    p[3] = (uint8_t)((v >> 24) & 0xffu);
}

static void loc_hex(const uint8_t *buf, size_t len, char *out, size_t cap) {
    static const char H[] = "0123456789abcdef";
    if (!out || cap == 0u) return;
    size_t maxb = (cap - 1u) / 2u;
    if (len > maxb) len = maxb;
    for (size_t i = 0u; i < len; ++i) {
        out[i * 2u] = H[buf[i] >> 4];
        out[i * 2u + 1u] = H[buf[i] & 0x0fu];
    }
    out[len * 2u] = '\0';
}

/* Accepts both QMI response (0x02) and indication (0x04) SDUs. */
static int sdu_find_tlv_any(const uint8_t *sdu, size_t n, uint8_t target,
                            const uint8_t **val_out, uint16_t *len_out) {
    if (!sdu || n < 7u) return -1;
    if (sdu[0] != 0x02u && sdu[0] != 0x04u) return -2;
    uint16_t total = loc_u16(sdu + 5u);
    if ((size_t)total != n - 7u) return -3;
    size_t at = 7u;
    while (at + 3u <= n) {
        uint8_t t = sdu[at];
        uint16_t l = loc_u16(sdu + at + 1u);
        at += 3u;
        if (l > n - at) return -4;
        if (t == target) {
            if (val_out) *val_out = sdu + at;
            if (len_out) *len_out = l;
            return 1;
        }
        at += l;
    }
    return 0;
}

static void loc_print_tlvs_any(const uint8_t *sdu, size_t n) {
    printf("\"tlvs\":[");
    if (sdu && n >= 7u) {
        size_t at = 7u;
        int first = 1;
        while (at + 3u <= n) {
            uint8_t t = sdu[at];
            uint16_t l = loc_u16(sdu + at + 1u);
            at += 3u;
            if (l > n - at) break;
            if (!first) printf(",");
            first = 0;
            if (l <= 8u) {
                char hx[17];
                loc_hex(sdu + at, l, hx, sizeof(hx));
                printf("{\"t\":%u,\"l\":%u,\"hex\":\"%s\"}", (unsigned)t, (unsigned)l, hx);
            } else {
                printf("{\"t\":%u,\"l\":%u}", (unsigned)t, (unsigned)l);
            }
            at += l;
        }
    }
    printf("]");
}

static int sdu_parse_result_tlv_any(const uint8_t *sdu, size_t n, uint16_t *qr_out, uint16_t *qe_out) {
    const uint8_t *v = 0;
    uint16_t l = 0u;
    if (sdu_find_tlv_any(sdu, n, 0x02u, &v, &l) != 1 || l != 4u) return -1;
    if (qr_out) *qr_out = loc_u16(v);
    if (qe_out) *qe_out = loc_u16(v + 2u);
    return 0;
}

static void pdc_wds_rx_cb(int conn, int service, int client, unsigned char flags,
                          unsigned char *buf, int len) {
    if (!buf || len <= 0) return;
    unsigned start = __atomic_fetch_add(&g_rx_write_idx, 1u, __ATOMIC_ACQ_REL);
    RxSlot *sl = 0;
    for (unsigned probe = 0u; probe < (unsigned)RX_SLOT_CAP; ++probe) {
        RxSlot *cand = &g_rx_slots[(start + probe) % (unsigned)RX_SLOT_CAP];
        int exp0 = 0;
        if (__atomic_compare_exchange_n(&cand->state, &exp0, 1, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
            sl = cand;
            break;
        }
        int exp2 = 2;
        if (__atomic_compare_exchange_n(&cand->state, &exp2, 1, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
            sl = cand;
            break;
        }
    }
    if (!sl) return;
    sl->conn = conn;
    sl->service = service;
    sl->client = client;
    sl->flags = flags;
    int cp = (len > RX_MSG_MAX) ? RX_MSG_MAX : len;
    sl->len = cp;
    for (int i = 0; i < cp; ++i) sl->buf[i] = buf[i];
    __atomic_store_n(&sl->state, 2, __ATOMIC_RELEASE);
}

static void clear_rx_slots(void) {
    for (int i = 0; i < RX_SLOT_CAP; ++i) {
        int exp = 2;
        (void)__atomic_compare_exchange_n(&g_rx_slots[i].state, &exp, 0, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
    }
}

static uint16_t g_loc_txn = 1u;

static int loc_qmi_send_and_wait(const QmiPoints *pts, void *handle, int conn, int svc,
                                 unsigned char client, uint16_t msg_id,
                                 const uint8_t *tlvs, size_t tlvs_len,
                                 int want_ind, uint8_t *rsp_out, size_t rsp_cap, int *rsp_len_out,
                                 uint8_t *ind_out, size_t ind_cap, int *ind_len_out, unsigned wait_ticks) {
    typedef struct {
        uint32_t prefix[QMI_SEND_HEADROOM / 4];
        uint8_t request[256];
    } BigTxBuf;
    BigTxBuf tx;
    for (size_t i = 0u; i < sizeof(tx.prefix) / sizeof(tx.prefix[0]); ++i) tx.prefix[i] = 0u;
    uint16_t txn = g_loc_txn++;
    if (txn == 0u) txn = g_loc_txn++;
    int req_len = qmi_build_sdu_req(tx.request, sizeof(tx.request), txn, msg_id, tlvs, tlvs_len);
    if (req_len <= 0) return -1;

    clear_rx_slots();
    if (rsp_len_out) *rsp_len_out = 0;
    if (ind_len_out) *ind_len_out = 0;

    int src = pts->send(handle, conn, svc, client, tx.request, req_len);
    if (src != 0) return src;

    int got_rsp = 0;
    int got_ind = 0;
    for (unsigned t = 0u; t < wait_ticks; ++t) {
        for (int i = 0; i < RX_SLOT_CAP; ++i) {
            RxSlot *sl = &g_rx_slots[i];
            int exp = 2;
            if (!__atomic_compare_exchange_n(&sl->state, &exp, 3, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
                continue;
            }
            int consumed = 0;
            if (sl->conn == conn && sl->service == svc && sl->client == (int)client && sl->len >= 7) {
                uint8_t ctl = sl->buf[0];
                uint16_t rx_txn = loc_u16(sl->buf + 1u);
                uint16_t rx_msg = loc_u16(sl->buf + 3u);
                if (!got_rsp && ctl == 0x02u && rx_txn == txn && rx_msg == msg_id) {
                    if (rsp_out && rsp_len_out) {
                        int cp = ((size_t)sl->len > rsp_cap) ? (int)rsp_cap : sl->len;
                        for (int k = 0; k < cp; ++k) rsp_out[k] = sl->buf[k];
                        *rsp_len_out = cp;
                    }
                    got_rsp = 1;
                    consumed = 1;
                } else if (want_ind && !got_ind && ctl == 0x04u && rx_msg == msg_id) {
                    if (ind_out && ind_len_out) {
                        int cp = ((size_t)sl->len > ind_cap) ? (int)ind_cap : sl->len;
                        for (int k = 0; k < cp; ++k) ind_out[k] = sl->buf[k];
                        *ind_len_out = cp;
                    }
                    got_ind = 1;
                    consumed = 1;
                }
            }
            __atomic_store_n(&sl->state, consumed ? 0 : 2, __ATOMIC_RELEASE);
        }
        if (got_rsp && (!want_ind || got_ind)) break;
        pause_ms(25u);
    }
    return got_rsp ? 0 : -20;
}

static int run_probe_pdc_wds(const QmiPoints *pts) {
    void *handle = 0;
    int irc = pts->init(pdc_wds_rx_cb, 0, 0, &handle);
    printf("{\"event\":\"qmux_init\",\"mode\":\"probe_pdc_wds\",\"rc\":%d,\"handle_present\":%s}\n",
           irc, handle ? "true" : "false");
    fflush(0);
    if (irc != 0 || !handle) {
        if (handle) (void)pts->down(handle);
        return -11;
    }

    static uint8_t rsp[RX_MSG_MAX];
    static uint8_t ind[RX_MSG_MAX];
    int rsp_len = 0, ind_len = 0;

    /* 1. QMI_WDS (service=1): strictly read-only GET_PROFILE_LIST (0x002A) + GET_PROFILE_SETTINGS (0x002B) */
    {
        unsigned char cl = 0u;
        int aerr = -1, rerr = -1;
        int arc = pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, &cl, &aerr);
        printf("{\"event\":\"qmi_alloc\",\"service\":1,\"name\":\"WDS\",\"rc\":%d,\"err\":%d,\"client\":%u}\n",
               arc, aerr, (unsigned)cl);
        fflush(0);
        if (arc == 0 && aerr == 0) {
            uint8_t seen_idx[64];
            unsigned seen_cnt = 0u;
            /* TLV 0x10 len 1 = 0x00 (3GPP) */
            uint8_t req_list[4] = { 0x10u, 0x01u, 0x00u, 0x00u };
            int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, cl, 0x002Au,
                                           req_list, sizeof(req_list), 0, rsp, sizeof(rsp), &rsp_len, 0, 0u, 0, 80u);
            uint16_t qr = 0xffffu, qe = 0xffffu;
            if (rc == 0) (void)sdu_parse_result_tlv_any(rsp, (size_t)rsp_len, &qr, &qe);
            printf("{\"event\":\"wds_profile_list\",\"rc\":%d,\"result\":%u,\"error\":%u,\"rsp_len\":%d}\n",
                   rc, (unsigned)qr, (unsigned)qe, rsp_len);
            fflush(0);
            if (rc == 0 && qr == 0u) {
                const uint8_t *v = 0;
                uint16_t l = 0u;
                if (sdu_find_tlv_any(rsp, (size_t)rsp_len, 0x01u, &v, &l) == 1 && l >= 1u) {
                    unsigned ninst = v[0];
                    size_t pos = 1u;
                    for (unsigned i = 0u; i < ninst && pos + 3u <= l; ++i) {
                        uint8_t ptype = v[pos];
                        uint8_t pidx = v[pos + 1u];
                        uint8_t nlen = v[pos + 2u];
                        pos += 3u;
                        if (pos + nlen > l) break;
                        char pname[64];
                        qmi_redact_ascii(v + pos, nlen, pname, sizeof(pname));
                        pos += nlen;
                        printf("{\"event\":\"wds_profile_list_item\",\"type\":%u,\"index\":%u,\"name\":\"%s\"}\n",
                               (unsigned)ptype, (unsigned)pidx, pname);
                        fflush(0);
                        if (ptype == 0u && seen_cnt < 64u) seen_idx[seen_cnt++] = pidx;
                    }
                }
            }
            /* Also probe indices 1..8 if not already in seen_idx */
            for (uint8_t idx = 1u; idx <= 8u; ++idx) {
                int dup = 0;
                for (unsigned k = 0u; k < seen_cnt; ++k) if (seen_idx[k] == idx) dup = 1;
                if (!dup && seen_cnt < 64u) seen_idx[seen_cnt++] = idx;
            }
            for (unsigned k = 0u; k < seen_cnt; ++k) {
                uint8_t pidx = seen_idx[k];
                uint8_t req_set[5] = { 0x01u, 0x02u, 0x00u, 0x00u, pidx };
                rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, cl, 0x002Bu,
                                           req_set, sizeof(req_set), 0, rsp, sizeof(rsp), &rsp_len, 0, 0u, 0, 60u);
                qr = 0xffffu; qe = 0xffffu;
                if (rc == 0) (void)sdu_parse_result_tlv_any(rsp, (size_t)rsp_len, &qr, &qe);
                char pname[64] = "";
                char apn[64] = "";
                int pdp_type = -1;
                if (rc == 0 && qr == 0u) {
                    const uint8_t *v = 0;
                    uint16_t l = 0u;
                    if (sdu_find_tlv_any(rsp, (size_t)rsp_len, 0x10u, &v, &l) == 1)
                        qmi_redact_ascii(v, l, pname, sizeof(pname));
                    if (sdu_find_tlv_any(rsp, (size_t)rsp_len, 0x11u, &v, &l) == 1 && l >= 1u)
                        pdp_type = (int)v[0];
                    if (sdu_find_tlv_any(rsp, (size_t)rsp_len, 0x14u, &v, &l) == 1)
                        qmi_redact_ascii(v, l, apn, sizeof(apn));
                }
                printf("{\"event\":\"wds_profile_settings\",\"index\":%u,\"rc\":%d,\"result\":%u,\"error\":%u,"
                       "\"pdp_type\":%d,\"name\":\"%s\",\"apn\":\"%s\",",
                       (unsigned)pidx, rc, (unsigned)qr, (unsigned)qe, pdp_type, pname, apn);
                if (rc == 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
                else printf("\"tlvs\":[]");
                printf("}\n");
                fflush(0);
            }
            (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_WDS, cl, &rerr);
        }
    }

    /* 2. QMI_DMS (service=2) + QMI_NAS (service=3) read-only state */
    {
        unsigned char cl = 0u;
        int aerr = -1, rerr = -1;
        if (pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_DMS, &cl, &aerr) == 0 && aerr == 0) {
            int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_DMS, cl, 0x002Du,
                                           0, 0u, 0, rsp, sizeof(rsp), &rsp_len, 0, 0u, 0, 60u);
            printf("{\"event\":\"dms_operating_mode\",\"rc\":%d,", rc);
            if (rc == 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
            else printf("\"tlvs\":[]");
            printf("}\n");
            fflush(0);
            (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_DMS, cl, &rerr);
        }
    }
    {
        unsigned char cl = 0u;
        int aerr = -1, rerr = -1;
        if (pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_NAS, &cl, &aerr) == 0 && aerr == 0) {
            int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_NAS, cl, 0x0034u,
                                           0, 0u, 0, rsp, sizeof(rsp), &rsp_len, 0, 0u, 0, 60u);
            printf("{\"event\":\"nas_sys_sel_pref\",\"rc\":%d,", rc);
            if (rc == 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
            else printf("\"tlvs\":[]");
            printf("}\n");
            fflush(0);
            rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_NAS, cl, 0x004Du,
                                       0, 0u, 0, rsp, sizeof(rsp), &rsp_len, 0, 0u, 0, 60u);
            printf("{\"event\":\"nas_sys_info\",\"rc\":%d,", rc);
            if (rc == 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
            else printf("\"tlvs\":[]");
            printf("}\n");
            fflush(0);
            (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_NAS, cl, &rerr);
        }
    }

    /* 3. QMI_PDC (service=36): strictly read-only GET_SELECTED_CONFIG (0x0022), LIST_CONFIGS (0x0024),
     *    GET_CONFIG_INFO (0x0028), GET_FEATURE (0x002E). NEVER sends mutating 0x0023/0x0025/0x0026/0x0027. */
    {
        unsigned char cl = 0u;
        int aerr = -1, rerr = -1;
        int arc = pts->alloc(handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, &cl, &aerr);
        printf("{\"event\":\"qmi_alloc\",\"service\":36,\"name\":\"PDC\",\"rc\":%d,\"err\":%d,\"client\":%u}\n",
               arc, aerr, (unsigned)cl);
        fflush(0);
        if (arc == 0 && aerr == 0) {
            /* 3a. GET_FEATURE (0x002E): TLV 0x01 u32 slot_id=0 */
            {
                uint8_t req[7] = { 0x01u, 0x04u, 0x00u, 0u, 0u, 0u, 0u };
                int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, cl, 0x002Eu,
                                               req, sizeof(req), 1, rsp, sizeof(rsp), &rsp_len, ind, sizeof(ind), &ind_len, 80u);
                printf("{\"event\":\"pdc_get_feature\",\"rc\":%d,\"rsp_len\":%d,\"ind_len\":%d,", rc, rsp_len, ind_len);
                if (ind_len > 0) loc_print_tlvs_any(ind, (size_t)ind_len);
                else if (rsp_len > 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
                else printf("\"tlvs\":[]");
                printf("}\n");
                fflush(0);
            }

            /* 3b. GET_SELECTED_CONFIG (0x0022) for HW (0) and SW (1) */
            for (uint32_t ctype = 0u; ctype <= 1u; ++ctype) {
                uint8_t req[14] = {
                    0x01u, 0x04u, 0x00u, (uint8_t)ctype, 0u, 0u, 0u,
                    0x10u, 0x04u, 0x00u, 0u, 0u, 0u, 0u
                };
                int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, cl, 0x0022u,
                                               req, sizeof(req), 1, rsp, sizeof(rsp), &rsp_len, ind, sizeof(ind), &ind_len, 80u);
                char act_hex[129] = "";
                char pend_hex[129] = "";
                if (ind_len > 0) {
                    const uint8_t *v = 0;
                    uint16_t l = 0u;
                    if (sdu_find_tlv_any(ind, (size_t)ind_len, 0x10u, &v, &l) == 1)
                        loc_hex(v, l, act_hex, sizeof(act_hex));
                    if (sdu_find_tlv_any(ind, (size_t)ind_len, 0x11u, &v, &l) == 1)
                        loc_hex(v, l, pend_hex, sizeof(pend_hex));
                }
                printf("{\"event\":\"pdc_selected\",\"config_type\":%u,\"rc\":%d,\"rsp_len\":%d,\"ind_len\":%d,"
                       "\"active_id_hex\":\"%s\",\"pending_id_hex\":\"%s\",",
                       (unsigned)ctype, rc, rsp_len, ind_len, act_hex, pend_hex);
                if (ind_len > 0) loc_print_tlvs_any(ind, (size_t)ind_len);
                else if (rsp_len > 0) loc_print_tlvs_any(rsp, (size_t)rsp_len);
                else printf("\"tlvs\":[]");
                printf("}\n");
                fflush(0);
            }

            /* 3c. LIST_CONFIGS (0x0024) for HW (0) and SW (1) */
            for (uint32_t ctype = 0u; ctype <= 1u; ++ctype) {
                uint8_t req[21];
                req[0] = 0x10u; req[1] = 0x04u; req[2] = 0x00u; loc_wr_u32(req + 3u, 100u + ctype);
                req[7] = 0x11u; req[8] = 0x04u; req[9] = 0x00u; loc_wr_u32(req + 10u, 64u);
                req[14] = 0x12u; req[15] = 0x04u; req[16] = 0x00u; loc_wr_u32(req + 17u, ctype);
                int rc = loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, cl, 0x0024u,
                                               req, sizeof(req), 1, rsp, sizeof(rsp), &rsp_len, ind, sizeof(ind), &ind_len, 80u);
                printf("{\"event\":\"pdc_list\",\"config_type\":%u,\"rc\":%d,\"rsp_len\":%d,\"ind_len\":%d}\n",
                       (unsigned)ctype, rc, rsp_len, ind_len);
                fflush(0);
                if (ind_len > 0) {
                    const uint8_t *v = 0;
                    uint16_t l = 0u;
                    if (sdu_find_tlv_any(ind, (size_t)ind_len, 0x11u, &v, &l) == 1 && l >= 1u) {
                        unsigned cnt = v[0];
                        size_t pos = 1u;
                        for (unsigned i = 0u; i < cnt && i < 32u && pos + 5u <= l; ++i) {
                            uint32_t item_type = loc_u32(v + pos);
                            uint8_t id_len = v[pos + 4u];
                            pos += 5u;
                            if (pos + id_len > l) break;
                            char id_hex[129];
                            loc_hex(v + pos, id_len, id_hex, sizeof(id_hex));
                            /* Query GET_CONFIG_INFO (0x0028) for this config ID */
                            char desc[128] = "";
                            uint32_t cver = 0u, csize = 0u;
                            if (id_len <= 128u) {
                                uint8_t ireq[160];
                                uint16_t t01_len = (uint16_t)(5u + id_len);
                                ireq[0] = 0x01u;
                                ireq[1] = (uint8_t)(t01_len & 0xffu);
                                ireq[2] = (uint8_t)((t01_len >> 8) & 0xffu);
                                loc_wr_u32(ireq + 3u, item_type);
                                ireq[7] = id_len;
                                for (unsigned b = 0u; b < id_len; ++b) ireq[8u + b] = v[pos + b];
                                size_t off = 8u + id_len;
                                ireq[off] = 0x10u; ireq[off + 1u] = 0x04u; ireq[off + 2u] = 0x00u;
                                loc_wr_u32(ireq + off + 3u, 200u + i);
                                static uint8_t irsp[RX_MSG_MAX];
                                static uint8_t iind[RX_MSG_MAX];
                                int irlen = 0, iilen = 0;
                                (void)loc_qmi_send_and_wait(pts, handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, cl, 0x0028u,
                                                            ireq, off + 7u, 1, irsp, sizeof(irsp), &irlen, iind, sizeof(iind), &iilen, 60u);
                                if (iilen > 0) {
                                    const uint8_t *iv = 0;
                                    uint16_t il = 0u;
                                    if (sdu_find_tlv_any(iind, (size_t)iilen, 0x11u, &iv, &il) == 1 && il == 4u)
                                        csize = loc_u32(iv);
                                    if (sdu_find_tlv_any(iind, (size_t)iilen, 0x12u, &iv, &il) == 1)
                                        qmi_redact_ascii(iv, il, desc, sizeof(desc));
                                    if (sdu_find_tlv_any(iind, (size_t)iilen, 0x13u, &iv, &il) == 1 && il == 4u)
                                        cver = loc_u32(iv);
                                }
                            }
                            printf("{\"event\":\"pdc_config_item\",\"config_type\":%u,\"id_len\":%u,"
                                   "\"id_hex\":\"%s\",\"size\":%u,\"version\":%u,\"desc\":\"%s\"}\n",
                                   (unsigned)item_type, (unsigned)id_len, id_hex,
                                   (unsigned)csize, (unsigned)cver, desc);
                            fflush(0);
                            pos += id_len;
                        }
                    }
                }
            }
            (void)pts->release(handle, QMI_CONN_RMNET_0, QMI_SVC_PDC, cl, &rerr);
        }
    }

    int drc = pts->down(handle);
    printf("{\"event\":\"qmux_down\",\"rc\":%d}\n", drc);
    fflush(0);
    return (drc == 0) ? 0 : -12;
}

#if defined(QCOM64_FREESTANDING)
int main(int argc, char **argv, char **env) {
    (void)env;
#else
int main(int argc, char **argv) {
#endif
    int mode = 0; /* 0=plan, 1=probe-all, 2=probe-pdc-wds */
    if (argc == 2 && strcmp(argv[1], "--probe-all") == 0) {
        mode = 1;
    } else if (argc == 2 && strcmp(argv[1], "--probe-pdc-wds") == 0) {
        mode = 2;
    } else if (argc != 1) {
        printf("{\"mode\":\"usage_error\",\"device_accessed\":false,\"readonly_only\":true,\"abi\":\"arm64-v8a\"}\n");
        fflush(0);
        return 2;
    }

    if (mode == 0) {
        printf("{\"mode\":\"plan_only\",\"device_accessed\":false,\"readonly_only\":true,"
               "\"probe_version\":3,\"abi\":\"arm64-v8a\",\"ptr_size\":%zu,\"qmux_lib\":\"%s\"}\n",
               sizeof(void *), QMI_QMUX_LIB_PATH);
        fflush(0);
        return 0;
    }

    alarm(50u);
    char context[128] = {0};
    char baseband[128] = {0};
    int fd = open("/proc/self/attr/current", 0);
    int n = (fd >= 0) ? (int)read(fd, context, sizeof(context) - 1u) : -1;
    if (fd >= 0) (void)close(fd);
    if (n > 0 && context[n - 1] == '\n') context[n - 1] = 0;
    for (int i = 0; i < n; ++i) {
        if (context[i] == '"' || context[i] == '\\') context[i] = '_';
    }
    __system_property_get("ro.baseband", baseband);
    for (size_t i = 0u; i < sizeof(baseband) - 1u && baseband[i] != '\0'; ++i) {
        if (baseband[i] == '"' || baseband[i] == '\\' || (unsigned char)baseband[i] < 32u) baseband[i] = '_';
    }

    unsigned uid = getuid();
    int allowed_id = (strcmp(baseband, "msm") == 0) &&
                     (uid == 0u || (uid == 1001u && strcmp(context, "u:r:radio:s0") == 0));
    printf("{\"event\":\"probe_identity\",\"version\":3,\"abi\":\"arm64-v8a\",\"readonly_only\":true,"
           "\"uid\":%u,\"pid\":%d,\"domain\":\"%s\",\"baseband\":\"%s\",\"allowed\":%s}\n",
           uid, getpid(), context, baseband, allowed_id ? "true" : "false");
    fflush(0);
    if (!allowed_id) return 3;

    void *lib = dlopen(QMI_QMUX_LIB_PATH, 2);
    if (!lib) {
        printf("{\"event\":\"probe_library\",\"path\":\"%s\",\"available\":false}\n", QMI_QMUX_LIB_PATH);
        fflush(0);
        _exit(4);
    }

    QmiPoints pts = {
        (QmiInitFn)dlsym(lib, "qmi_qmux_if_pwr_up_init"),
        (QmiAllocFn)dlsym(lib, "qmi_qmux_if_alloc_service_client"),
        (QmiSendFn)dlsym(lib, "qmi_qmux_if_send_qmi_msg"),
        (QmiReleaseFn)dlsym(lib, "qmi_qmux_if_release_service_client"),
        (QmiDownFn)dlsym(lib, "qmi_qmux_if_pwr_down_release")
    };
    int symbols_ok = pts.init && pts.alloc && pts.send && pts.release && pts.down;
    printf("{\"event\":\"probe_library\",\"path\":\"%s\",\"available\":true,\"symbols_ok\":%s}\n",
           QMI_QMUX_LIB_PATH, symbols_ok ? "true" : "false");
    fflush(0);
    if (!symbols_ok) _exit(4);

    int rc = (mode == 2) ? run_probe_pdc_wds(&pts) : imsa_run_probe_all(&pts, pause_ms);
    printf("{\"event\":\"probe_done\",\"version\":3,\"abi\":\"arm64-v8a\",\"readonly_only\":true,\"mode\":%d,\"rc\":%d}\n", mode, rc);
    fflush(0);
    _exit(rc == 0 ? 0 : 5);
}
