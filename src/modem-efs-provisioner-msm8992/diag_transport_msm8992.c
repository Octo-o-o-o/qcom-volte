/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
#include "diag_transport_msm8992.h"
#include "wide_diag_codec.h"

#include <stdio.h>
#include <string.h>

static int parse_int_after_prefix(const char *text, const char *prefix, int *val_out) {
    if (!text || !prefix || !val_out) return 0;
    size_t plen = strlen(prefix);
    const char *p = text;
    while (*p) {
        const char *line_start = p;
        if (strncmp(line_start, prefix, plen) == 0) {
            const char *q = line_start + plen;
            while (*q == ' ' || *q == '\t') ++q;
            int neg = 0;
            if (*q == '-') {
                neg = 1;
                ++q;
            }
            if (*q < '0' || *q > '9') return 0;
            int v = 0;
            while (*q >= '0' && *q <= '9') {
                if (v > 200000000) return 0;
                v = v * 10 + (*q - '0');
                ++q;
            }
            *val_out = neg ? -v : v;
            return 1;
        }
        while (*p && *p != '\n') ++p;
        if (*p == '\n') ++p;
    }
    return 0;
}

int msm8992_parse_diag_status_text(const char *text, msm8992_diag_status_t *out) {
    if (!out) return -1;
    memset(out, 0, sizeof(*out));
    out->logging_mode = -1;
    out->usb_connected = -1;
    out->real_time_local = -1;
    if (!text || !*text) return -2;

    int got_mode = parse_int_after_prefix(text, "logging_mode:", &out->logging_mode);
    int got_usb = parse_int_after_prefix(text, "usb_connected:", &out->usb_connected);
    int got_rt = parse_int_after_prefix(text, "real_time proc: 0:", &out->real_time_local);
    if (!got_rt) {
        got_rt = parse_int_after_prefix(text, "real_time_mode:", &out->real_time_local);
    }
    out->has_real_time_local = got_rt ? 1 : 0;

    if (!got_mode) return -3;
    (void)got_usb; /* CONFIG_DIAG_OVER_USB may omit usb_connected on some builds */
    out->parsed = 1;
    return 0;
}

int msm8992_read_diag_status(const msm8992_diag_ops_t *ops, msm8992_diag_status_t *out) {
    char buf[16384];
    if (!ops || !ops->open_fn || !ops->read_fn || !ops->close_fn || !out) return -1;
    memset(out, 0, sizeof(*out));
    out->logging_mode = -1;
    out->usb_connected = -1;
    out->real_time_local = -1;

    int fd = ops->open_fn("/sys/kernel/debug/diag/status", 0);
    if (fd < 0) return -1;

    size_t total = 0u;
    while (total + 1u < sizeof(buf)) {
        int n = ops->read_fn(fd, buf + total, sizeof(buf) - 1u - total);
        if (n < 0) {
            (void)ops->close_fn(fd);
            return -2;
        }
        if (n == 0) break;
        total += (size_t)n;
    }
    int cr = ops->close_fn(fd);
    if (total == 0u || cr != 0) return -2;
    buf[total] = '\0';

    return msm8992_parse_diag_status_text(buf, out) == 0 ? 0 : -3;
}

int msm8992_switch_logging_mode(const msm8992_diag_ops_t *ops, int fd, int requested_mode, int *raw_rc_out) {
    if (!ops || !ops->ioctl_ptr_fn || fd < 0) return -1;
    if (requested_mode != MSM8992_DIAG_MODE_USB &&
        requested_mode != MSM8992_DIAG_MODE_MEMORY_DEVICE &&
        requested_mode != MSM8992_DIAG_MODE_NO_LOGGING &&
        requested_mode != MSM8992_DIAG_MODE_UART &&
        requested_mode != MSM8992_DIAG_MODE_SOCKET &&
        requested_mode != MSM8992_DIAG_MODE_CALLBACK) {
        return -2;
    }
    int mode_arg = requested_mode;
    int rc = ops->ioctl_ptr_fn(fd, MSM8992_DIAG_IOCTL_SWITCH_LOGGING, &mode_arg);
    if (raw_rc_out) *raw_rc_out = rc;
    /* Kernel diag_switch_logging returns 1 on transition, 0 if unchanged, <0 on error */
    return (rc >= 0) ? 0 : -3;
}

typedef struct {
    uint8_t wanted_subcmd;
    uint8_t *rsp_out;
    size_t rsp_cap;
    size_t rsp_len;
    int got_reply;
    int err_code;
    int diag_err_pkt;
} msm8992_rx_ctx_t;

static void on_diag_packet(const uint8_t *p, size_t n, void *opaque) {
    msm8992_rx_ctx_t *ctx = (msm8992_rx_ctx_t *)opaque;
    int corr_err = n >= 5u &&
        (p[0] == 0x13u || p[0] == 0x14u || p[0] == 0x15u ||
         p[0] == 0x18u || p[0] == 0x42u || p[0] == 0x47u) &&
        p[1] == 0x4bu && p[2] == 0x13u && p[3] == ctx->wanted_subcmd && p[4] == 0u;
    int direct = n >= 4u &&
        p[0] == 0x4bu && p[1] == 0x13u && p[2] == ctx->wanted_subcmd && p[3] == 0u;
    if (!corr_err && !direct) return;

    if (ctx->got_reply) {
        ctx->err_code = -90;
        return;
    }
    ctx->got_reply = 1;
    if (corr_err) {
        ctx->diag_err_pkt = (int)p[0];
        ctx->err_code = -100 - (int)p[0];
        return;
    }
    if (n > ctx->rsp_cap) {
        ctx->err_code = -91;
        return;
    }
    memcpy(ctx->rsp_out, p, n);
    ctx->rsp_len = n;
}

int msm8992_diag_exchange(const msm8992_diag_ops_t *ops,
                          int fd,
                          uint8_t subcmd,
                          const uint8_t *req_raw,
                          size_t req_len,
                          uint8_t *rsp_out,
                          size_t rsp_cap,
                          size_t *rsp_len_out,
                          int *diag_err_pkt_out) {
    uint8_t framed[4600];
    static uint8_t incoming[65536];
    pp_wide_stream stream;
    msm8992_rx_ctx_t ctx;

    if (rsp_len_out) *rsp_len_out = 0u;
    if (diag_err_pkt_out) *diag_err_pkt_out = 0;
    if (!ops || !ops->read_fn || !ops->write_fn || fd < 0 || !req_raw || req_len == 0u || !rsp_out || rsp_cap == 0u) {
        return 20;
    }

    int fsize = pp_wide_frame(req_raw, req_len, framed, sizeof(framed));
    if (fsize <= 0) return 21;

    memset(&stream, 0, sizeof(stream));
    memset(&ctx, 0, sizeof(ctx));
    ctx.wanted_subcmd = subcmd;
    ctx.rsp_out = rsp_out;
    ctx.rsp_cap = rsp_cap;

    int sent = ops->write_fn(fd, framed, (size_t)fsize);
    /* MSM8992 diagchar_write returns 0 on USER_SPACE_DATA_TYPE success (line 1784) */
    if (sent != 0 && sent != fsize) return 22;

    for (unsigned tries = 0u; tries < 128u && !ctx.got_reply; ++tries) {
        int n = ops->read_fn(fd, incoming, sizeof(incoming));
        if (n <= 0) return 23;
        if (n >= 4) {
            uint32_t dtype = (uint32_t)incoming[0]
                           | ((uint32_t)incoming[1] << 8)
                           | ((uint32_t)incoming[2] << 16)
                           | ((uint32_t)incoming[3] << 24);
            /* MSM8992 diagchar_read can emit MSG/LOG/EVENT/PKT/DEINIT/DCI mask notices before USER_SPACE_DATA_TYPE (0x20) */
            if (dtype != 0x20u) {
                continue;
            }
        }
        int dec = pp_wide_receive(&stream, incoming, (size_t)n, on_diag_packet, &ctx);
        /* If a valid CRC-verified matching reply was captured in this read, do not let
         * a residual F3 chunk earlier in the same buffer discard it. */
        if (ctx.got_reply && ctx.err_code == 0 && dec >= 0) {
            break;
        }
        if ((dec < 0 && dec != -2) || stream.bad_crc || stream.malformed || stream.oversized) {
            if (!ctx.got_reply && tries < 16u && (dec >= 0 || dec == -2)) {
                /* Residual truncated/malformed/oversized unsolicited F3 chunk left in kernel diag ring.
                 * Safe to discard and resync: on_diag_packet only accepts CRC-verified 4B 13 <subcmd> replies. */
                memset(&stream, 0, sizeof(stream));
                continue;
            }
            uint32_t chunks = (n >= 8)
                ? ((uint32_t)incoming[4] | ((uint32_t)incoming[5] << 8) |
                   ((uint32_t)incoming[6] << 16) | ((uint32_t)incoming[7] << 24))
                : 0u;
            char head_hex[49];
            static const char HEX[] = "0123456789abcdef";
            size_t hlen = ((size_t)n < 24u) ? (size_t)n : 24u;
            for (size_t i = 0u; i < hlen; ++i) {
                head_hex[i * 2u] = HEX[incoming[i] >> 4];
                head_hex[i * 2u + 1u] = HEX[incoming[i] & 0x0fu];
            }
            head_hex[hlen * 2u] = '\0';
            printf("{\"event\":\"diag_rx_error\",\"try\":%u,\"n\":%d,\"chunks\":%u,\"dec\":%d,"
                   "\"bad_crc\":%u,\"malformed\":%u,\"oversized\":%u,\"head_hex\":\"%s\"}\n",
                   tries, n, chunks, dec,
                   stream.bad_crc, stream.malformed, stream.oversized, head_hex);
            fflush(stdout);
            return 24;
        }
    }

    if (diag_err_pkt_out) *diag_err_pkt_out = ctx.diag_err_pkt;
    if (!ctx.got_reply || ctx.err_code != 0) return 25;
    if (rsp_len_out) *rsp_len_out = ctx.rsp_len;
    return 0;
}
