/* SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 */
/* Linux 3.10 MSM8992 (BlackBerry Priv / venice) /dev/diag read-only transport adapter.
 *
 * Verified against BBAndroids/android_kernel_blackberry_msm8992 (lineage-18.1):
 *   - drivers/char/diag/diagchar_core.c:
 *       * DIAG_IOCTL_SWITCH_LOGGING (7) calls copy_from_user(&req_mode, (void __user *)ioarg, sizeof(int)).
 *         Passing a scalar integer returns -EFAULT; callers MUST pass `int *`.
 *       * MEMORY_DEVICE_MODE (2) sets driver->mask_check = 1, causing mask_request_validate()
 *         to reject all EFS2 commands (0x4B/0x13) except ss_cmd 0 and 1 with -EFAULT.
 *       * CALLBACK_MODE (6) sets driver->mask_check = 0 and switches driver->logging_mode to
 *         MEMORY_DEVICE_MODE (2), enabling read-only EFS2 STAT/GET/OPEN/READ/CLOSE.
 *       * diag_switch_logging() returns 1 on mode transition, 0 if already in requested mode,
 *         or negative errno on error.
 *   - drivers/char/diag/diag_debugfs.c:
 *       * /sys/kernel/debug/diag/status reports `logging_mode: %d`, `usb_connected: %d`,
 *         and `real_time proc: 0: %d` (whereas MSM8974 reported `real_time_mode: %d`).
 */
#ifndef PRIV_DIAG_TRANSPORT_MSM8992_H
#define PRIV_DIAG_TRANSPORT_MSM8992_H

#include <stddef.h>
#include <stdint.h>

#define MSM8992_DIAG_IOCTL_SWITCH_LOGGING 7ul

#define MSM8992_DIAG_MODE_USB             1
#define MSM8992_DIAG_MODE_MEMORY_DEVICE   2
#define MSM8992_DIAG_MODE_NO_LOGGING      3
#define MSM8992_DIAG_MODE_UART            4
#define MSM8992_DIAG_MODE_SOCKET          5
#define MSM8992_DIAG_MODE_CALLBACK        6

typedef struct {
    int parsed;
    int logging_mode;
    int usb_connected;
    int real_time_local;
    int has_real_time_local;
} msm8992_diag_status_t;

typedef struct {
    int (*open_fn)(const char *path, int flags);
    int (*close_fn)(int fd);
    int (*read_fn)(int fd, void *buf, size_t len);
    int (*write_fn)(int fd, const void *buf, size_t len);
    int (*ioctl_ptr_fn)(int fd, unsigned long req, int *arg);
    void (*sleep_us_fn)(unsigned usec);
} msm8992_diag_ops_t;

/* Parse /sys/kernel/debug/diag/status content (supports both MSM8992 `real_time proc: 0:`
 * and MSM8974 `real_time_mode:` lines). Returns 0 on valid parse, negative on error. */
int msm8992_parse_diag_status_text(const char *text, msm8992_diag_status_t *out);

/* Read and parse /sys/kernel/debug/diag/status through injected ops.
 * Returns 0 if readable & parsed, -1 if open failed (e.g. debugfs unmounted),
 * -2 if read/close failed, -3 if parse failed. */
int msm8992_read_diag_status(const msm8992_diag_ops_t *ops, msm8992_diag_status_t *out);

/* Switch /dev/diag logging mode via Linux 3.10 pointer ioctl(fd, 7, &mode).
 * Returns 0 on success (kernel return >= 0), or negative error code on failure.
 * Note: to bypass mask_check=1 on MSM8992, pass MSM8992_DIAG_MODE_CALLBACK (6). */
int msm8992_switch_logging_mode(const msm8992_diag_ops_t *ops, int fd, int requested_mode, int *raw_rc_out);

/* Send one HDLC-framed DIAG command over /dev/diag and collect the matching 0x4B/0x13/<cmd>/0x00 reply.
 * Returns 0 on correlated reply, or non-zero diagnostic error code. */
int msm8992_diag_exchange(const msm8992_diag_ops_t *ops,
                          int fd,
                          uint8_t subcmd,
                          const uint8_t *req_raw,
                          size_t req_len,
                          uint8_t *rsp_out,
                          size_t rsp_cap,
                          size_t *rsp_len_out,
                          int *diag_err_pkt_out);

#endif
