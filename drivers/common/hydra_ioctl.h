/*++

Module Name:
    hydra_ioctl.h

Abstract:
    Single source of truth for the HydraDesk Control Driver Suite binary IOCTL ABI.
    Shared identically across:
      - drivers/hydra_input_filter (KMDF 1.15 Upper Filter: kbdclass & mouclass)
      - drivers/hydra_vdisplay     (UMDF 2.0 + IddCx 1.4 Indirect Display Driver)
      - drivers/hydra_net_wfp      (WFP ALE Bind/Connect Redirect v4 Callout)
      - engine/drivers/ioctl_defs.py (Python user-mode ctypes mirror)

    All wire structures are packed to 1-byte alignment (#pragma pack(push, 1))
    and target little-endian Windows x64.

--*/

#ifndef HYDRA_IOCTL_H
#define HYDRA_IOCTL_H

#pragma once

#if defined(_KERNEL_MODE)
#include <ntddk.h>
#if !defined(_STDINT) && !defined(UINT8_MAX)
typedef unsigned char       uint8_t;
typedef unsigned short      uint16_t;
typedef unsigned int        uint32_t;
typedef unsigned __int64    uint64_t;
typedef signed int          int32_t;
#endif
#else
#include <stdint.h>
#if defined(_WIN32)
#include <winioctl.h>
#endif
#endif

/* Fallback CTL_CODE definition for static analyzers / non-Win32 parsers */
#ifndef METHOD_BUFFERED
#define METHOD_BUFFERED                 0
#endif

#ifndef FILE_ANY_ACCESS
#define FILE_ANY_ACCESS                 0
#endif

#ifndef CTL_CODE
#define CTL_CODE(DeviceType, Function, Method, Access) \
    ((((uint32_t)(DeviceType)) << 16) | (((uint32_t)(Access)) << 14) | \
     (((uint32_t)(Function)) << 2) | ((uint32_t)(Method)))
#endif

/* Portable compile-time size assertion */
#define HYDRA_CONCAT_IMPL(a, b)         a##b
#define HYDRA_CONCAT(a, b)              HYDRA_CONCAT_IMPL(a, b)

#if defined(__cplusplus)
#define HYDRA_STATIC_ASSERT(expr, msg)  static_assert((expr), msg)
#elif defined(__STDC_VERSION__) && (__STDC_VERSION__ >= 201112L)
#define HYDRA_STATIC_ASSERT(expr, msg)  _Static_assert((expr), msg)
#elif defined(C_ASSERT)
#define HYDRA_STATIC_ASSERT(expr, msg)  C_ASSERT(expr)
#else
#define HYDRA_STATIC_ASSERT(expr, msg) \
    typedef char HYDRA_CONCAT(hydra_static_assert_line_, __LINE__)[(expr) ? 1 : -1]
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* =========================================================================
 * Device Type, ABI Version, and Global Limits
 * ========================================================================= */

#define FILE_DEVICE_HYDRA               0x8000
#define HYDRA_IOCTL_ABI_VERSION         0x00010000UL
#define HYDRA_DRIVER_VERSION_1_0        0x00010000UL

#define HYDRA_CTL(fn) \
    CTL_CODE(FILE_DEVICE_HYDRA, (fn), METHOD_BUFFERED, FILE_ANY_ACCESS)

#define HYDRA_MAX_SEATS                 12
#define HYDRA_MAX_DEVICES               128
#define HYDRA_MAX_PATH_CHARS            260
#define HYDRA_MAX_VDISPLAYS             12
#define HYDRA_MAX_IP_APPS               128
#define HYDRA_EVENT_RING_SIZE           256
#define HYDRA_EDID_SIZE                 128

/* =========================================================================
 * Device Names & Win32 Symbolic Links
 * ========================================================================= */

#define HYDRA_INPUT_NT_DEVICE_NAME      L"\\Device\\HydraInputFilter"
#define HYDRA_INPUT_DOS_DEVICE_NAME     L"\\DosDevices\\HydraInputFilter"
#define HYDRA_INPUT_WIN32_LINK_W        L"\\\\.\\HydraInputFilter"
#define HYDRA_INPUT_WIN32_LINK_A        "\\\\.\\HydraInputFilter"

#define HYDRA_VDISP_NT_DEVICE_NAME      L"\\Device\\HydraVDisplay"
#define HYDRA_VDISP_DOS_DEVICE_NAME     L"\\DosDevices\\HydraVDisplay"
#define HYDRA_VDISP_WIN32_LINK_W        L"\\\\.\\HydraVDisplay"
#define HYDRA_VDISP_WIN32_LINK_A        "\\\\.\\HydraVDisplay"

#define HYDRA_NET_NT_DEVICE_NAME        L"\\Device\\HydraNetWfp"
#define HYDRA_NET_DOS_DEVICE_NAME       L"\\DosDevices\\HydraNetWfp"
#define HYDRA_NET_WIN32_LINK_W          L"\\\\.\\HydraNetWfp"
#define HYDRA_NET_WIN32_LINK_A          "\\\\.\\HydraNetWfp"

/* SDDL granting access exclusively to LocalSystem (SY) and Built-in Admins (BA) */
#define HYDRA_ADMIN_ONLY_SDDL           L"D:P(A;;GA;;;SY)(A;;GA;;;BA)"

/* =========================================================================
 * IOCTL Control Codes (15 Frozen Codes)
 * ========================================================================= */

/* Input Filter Driver (0x800..0x80F) */
#define IOCTL_HYDRA_INPUT_GET_VERSION    HYDRA_CTL(0x800) /* 0x80002000 */
#define IOCTL_HYDRA_INPUT_SET_ROUTES     HYDRA_CTL(0x801) /* 0x80002004 */
#define IOCTL_HYDRA_INPUT_GET_STATS      HYDRA_CTL(0x802) /* 0x80002008 */
#define IOCTL_HYDRA_INPUT_LOCK_SEAT      HYDRA_CTL(0x803) /* 0x8000200C */
#define IOCTL_HYDRA_INPUT_POLL_EVENTS    HYDRA_CTL(0x804) /* 0x80002010 */
#define IOCTL_HYDRA_INPUT_SET_HOTKEY     HYDRA_CTL(0x805) /* 0x80002014 */

/* Virtual Display Driver (0x820..0x82F) */
#define IOCTL_HYDRA_VDISP_GET_VERSION    HYDRA_CTL(0x820) /* 0x80002080 */
#define IOCTL_HYDRA_VDISP_ADD_MONITOR    HYDRA_CTL(0x821) /* 0x80002084 */
#define IOCTL_HYDRA_VDISP_REMOVE_MONITOR HYDRA_CTL(0x822) /* 0x80002088 */
#define IOCTL_HYDRA_VDISP_SET_SPLIT      HYDRA_CTL(0x823) /* 0x8000208C */
#define IOCTL_HYDRA_VDISP_LIST           HYDRA_CTL(0x824) /* 0x80002090 */

/* Network WFP Redirect Driver (0x840..0x84F) */
#define IOCTL_HYDRA_NET_GET_VERSION      HYDRA_CTL(0x840) /* 0x80002100 */
#define IOCTL_HYDRA_NET_SET_RULES        HYDRA_CTL(0x841) /* 0x80002104 */
#define IOCTL_HYDRA_NET_CLEAR_RULES      HYDRA_CTL(0x842) /* 0x80002108 */
#define IOCTL_HYDRA_NET_GET_STATS        HYDRA_CTL(0x843) /* 0x8000210C */

/* =========================================================================
 * Enumerations & Bitflags
 * ========================================================================= */

/* Input Device Types */
#define HYDRA_DEV_UNKNOWN                0UL
#define HYDRA_DEV_KEYBOARD               1UL
#define HYDRA_DEV_MOUSE                  2UL
#define HYDRA_DEV_HID                    3UL
#define HYDRA_DEV_TOUCH                  4UL

/* Input Route Flags */
#define HYDRA_ROUTE_FLAG_NONE            0x00000000UL
#define HYDRA_ROUTE_FLAG_ENABLED         0x00000001UL
#define HYDRA_ROUTE_FLAG_SHARED          0x00000002UL
#define HYDRA_ROUTE_FLAG_LOCKED          0x00000004UL
#define HYDRA_ROUTE_FLAG_MATCH_HASH      0x00000008UL
#define HYDRA_ROUTE_FLAG_MATCH_PREFIX    0x00000010UL

/* Input Telemetry Event Flags */
#define HYDRA_INPUT_EVENT_KEY_MAKE       0x00000001UL
#define HYDRA_INPUT_EVENT_KEY_BREAK      0x00000002UL
#define HYDRA_INPUT_EVENT_KEY_E0         0x00000004UL
#define HYDRA_INPUT_EVENT_MOUSE_MOVE     0x00000010UL
#define HYDRA_INPUT_EVENT_MOUSE_BUTTON   0x00000020UL
#define HYDRA_INPUT_EVENT_MOUSE_WHEEL    0x00000040UL
#define HYDRA_INPUT_EVENT_SWITCHED       0x00000100UL
#define HYDRA_INPUT_EVENT_EMERGENCY      0x00000200UL
#define HYDRA_INPUT_EVENT_DROPPED_LOCK   0x00000400UL

/* Hotkey Modifiers & Defaults (Ctrl+F12 switcher, Ctrl+Alt+F12 emergency) */
#define HYDRA_MOD_NONE                   0x00000000UL
#define HYDRA_MOD_CTRL                   0x00000001UL
#define HYDRA_MOD_ALT                    0x00000002UL
#define HYDRA_MOD_SHIFT                  0x00000004UL
#define HYDRA_MOD_WIN                    0x00000008UL
#define HYDRA_DEFAULT_SWITCH_SCANCODE    0x58UL   /* Set-1 make code for F12 */
#define HYDRA_DEFAULT_SWITCH_VKEY        0x7BUL   /* VK_F12 */

/* Driver Capability Bits */
#define HYDRA_CAP_INPUT_KBD_FILTER       0x00000001UL
#define HYDRA_CAP_INPUT_MOU_FILTER       0x00000002UL
#define HYDRA_CAP_INPUT_HOTKEY_SWITCH    0x00000004UL
#define HYDRA_CAP_INPUT_SEAT_LOCK        0x00000008UL
#define HYDRA_CAP_INPUT_TELEMETRY        0x00000010UL
#define HYDRA_CAP_INPUT_SAFEMODE_BYPASS  0x00000020UL

#define HYDRA_CAP_VDISP_IDDCX_14         0x00000001UL
#define HYDRA_CAP_VDISP_CUSTOM_EDID      0x00000002UL
#define HYDRA_CAP_VDISP_SPLIT_MODE       0x00000004UL
#define HYDRA_CAP_VDISP_D3D11_SWAPCHAIN  0x00000008UL

#define HYDRA_CAP_NET_BIND_REDIRECT_V4   0x00000001UL
#define HYDRA_CAP_NET_CONN_REDIRECT_V4   0x00000002UL
#define HYDRA_CAP_NET_APP_RULES          0x00000004UL
#define HYDRA_CAP_NET_FOLDER_RULES       0x00000008UL
#define HYDRA_CAP_NET_SAFEMODE_BYPASS    0x00000010UL

/* Virtual Display Split Layouts & Flags */
#define HYDRA_SPLIT_NONE                 0UL
#define HYDRA_SPLIT_2X1                  1UL
#define HYDRA_SPLIT_1X2                  2UL
#define HYDRA_SPLIT_2X2                  3UL

#define HYDRA_VDISP_FLAG_ACTIVE          0x00000001UL
#define HYDRA_VDISP_FLAG_CUSTOM_EDID     0x00000002UL
#define HYDRA_VDISP_FLAG_SPLIT_TILE      0x00000004UL
#define HYDRA_VDISP_FLAG_HW_CURSOR       0x00000008UL

/* Network WFP Binding Modes & Flags */
#define HYDRA_IP_MODE_ALL_APPS           0UL
#define HYDRA_IP_MODE_SELECTED_ONLY      1UL
#define HYDRA_IP_MODE_ALL_EXCEPT_SELECTED 2UL

#define HYDRA_NET_RULE_KIND_APP          0UL
#define HYDRA_NET_RULE_KIND_FOLDER       1UL

#define HYDRA_NET_RULE_FLAG_ENABLED      0x00000001UL
#define HYDRA_NET_SEAT_FLAG_ENABLED      0x00000001UL
#define HYDRA_NET_SEAT_FLAG_BIND         0x00000002UL
#define HYDRA_NET_SEAT_FLAG_CONNECT      0x00000004UL

/* FNV-1a 64-bit Constants (shared hardware ID hashing) */
#define HYDRA_FNV1A_64_OFFSET_BASIS      0xCBF29CE484222325ULL
#define HYDRA_FNV1A_64_PRIME             0x00000100000001B3ULL

/* =========================================================================
 * Packed Binary ABI Structures (#pragma pack(push, 1))
 * ========================================================================= */

#pragma pack(push, 1)

/* Common Version Info (16 bytes) */
typedef struct _HYDRA_VERSION_INFO {
    uint32_t abi_version;
    uint32_t driver_version;
    uint32_t capabilities;
    uint32_t reserved;
} HYDRA_VERSION_INFO, *PHYDRA_VERSION_INFO;

/* Input Filter: Single Route Entry (544 bytes) */
typedef struct _HYDRA_INPUT_ROUTE_ENTRY {
    uint64_t device_hash;
    uint32_t device_type;
    uint32_t seat_id;
    uint32_t target_session_id;
    uint32_t flags;
    uint16_t instance_id[HYDRA_MAX_PATH_CHARS];
} HYDRA_INPUT_ROUTE_ENTRY, *PHYDRA_INPUT_ROUTE_ENTRY;

/* Input Filter: Atomic Route Table Replacement (69648 bytes) */
typedef struct _HYDRA_INPUT_ROUTE_TABLE {
    uint32_t abi_version;
    uint32_t entry_count;
    uint32_t active_seat_mask;
    uint32_t reserved;
    HYDRA_INPUT_ROUTE_ENTRY entries[HYDRA_MAX_DEVICES];
} HYDRA_INPUT_ROUTE_TABLE, *PHYDRA_INPUT_ROUTE_TABLE;

/* Input Filter: Runtime Statistics (72 bytes) */
typedef struct _HYDRA_INPUT_STATS {
    uint64_t kbd_packets_total;
    uint64_t mou_packets_total;
    uint64_t packets_redirected;
    uint64_t packets_dropped_locked;
    uint64_t hotkey_switches;
    uint64_t ring_overflows;
    uint32_t attached_keyboards;
    uint32_t attached_mice;
    uint32_t active_route_count;
    uint32_t locked_seat_mask;
    uint32_t safe_mode_bypass;
    uint32_t reserved;
} HYDRA_INPUT_STATS, *PHYDRA_INPUT_STATS;

/* Input Filter: Lock / Unlock Seat Request (8 bytes) */
typedef struct _HYDRA_SEAT_LOCK_REQ {
    uint32_t seat_id;
    uint32_t locked;
} HYDRA_SEAT_LOCK_REQ, *PHYDRA_SEAT_LOCK_REQ;

/* Input Filter: Single Telemetry Event (32 bytes) */
typedef struct _HYDRA_INPUT_EVENT {
    uint64_t timestamp_qpc;
    uint64_t device_hash;
    uint32_t device_type;
    uint32_t seat_id;
    uint32_t code;
    uint32_t flags;
} HYDRA_INPUT_EVENT, *PHYDRA_INPUT_EVENT;

/* Input Filter: Polled Telemetry Batch (8200 bytes) */
typedef struct _HYDRA_INPUT_EVENT_BATCH {
    uint32_t event_count;
    uint32_t dropped_count;
    HYDRA_INPUT_EVENT events[HYDRA_EVENT_RING_SIZE];
} HYDRA_INPUT_EVENT_BATCH, *PHYDRA_INPUT_EVENT_BATCH;

/* Input Filter: Kernel Switcher Hotkey Configuration (16 bytes) */
typedef struct _HYDRA_HOTKEY_CONFIG {
    uint32_t enabled;
    uint32_t modifiers;
    uint32_t scan_code;
    uint32_t vkey;
} HYDRA_HOTKEY_CONFIG, *PHYDRA_HOTKEY_CONFIG;

/* Virtual Display: Create / Plug Monitor Request (160 bytes) */
typedef struct _HYDRA_VDISP_CREATE_REQ {
    uint32_t connector_index;
    uint32_t seat_id;
    uint32_t width;
    uint32_t height;
    uint32_t refresh_hz;
    uint32_t flags;
    uint8_t  edid[HYDRA_EDID_SIZE];
    uint32_t parent_x;
    uint32_t parent_y;
} HYDRA_VDISP_CREATE_REQ, *PHYDRA_VDISP_CREATE_REQ;

/* Virtual Display: Remove / Unplug Monitor Request (8 bytes) */
typedef struct _HYDRA_VDISP_REMOVE_REQ {
    uint32_t connector_index;
    uint32_t flags;
} HYDRA_VDISP_REMOVE_REQ, *PHYDRA_VDISP_REMOVE_REQ;

/* Virtual Display: Split Physical Monitor Request (40 bytes) */
typedef struct _HYDRA_VDISP_SPLIT_REQ {
    uint32_t layout;
    uint32_t total_width;
    uint32_t total_height;
    uint32_t refresh_hz;
    uint32_t base_connector;
    uint32_t flags;
    uint32_t seat_ids[4];
} HYDRA_VDISP_SPLIT_REQ, *PHYDRA_VDISP_SPLIT_REQ;

/* Virtual Display: Active Connector Info (48 bytes) */
typedef struct _HYDRA_VDISP_INFO {
    uint32_t connector_index;
    uint32_t seat_id;
    uint32_t width;
    uint32_t height;
    uint32_t refresh_hz;
    uint32_t active;
    uint32_t flags;
    uint32_t parent_x;
    uint32_t parent_y;
    uint32_t reserved;
    uint64_t frames_presented;
} HYDRA_VDISP_INFO, *PHYDRA_VDISP_INFO;

/* Virtual Display: Enumerate Monitors Response (584 bytes) */
typedef struct _HYDRA_VDISP_LIST_RESP {
    uint32_t count;
    uint32_t max_connectors;
    HYDRA_VDISP_INFO monitors[HYDRA_MAX_VDISPLAYS];
} HYDRA_VDISP_LIST_RESP, *PHYDRA_VDISP_LIST_RESP;

/* Network WFP: Per-Seat IPv4 Redirect Rule (20 bytes) */
typedef struct _HYDRA_NET_SEAT_RULE {
    uint32_t seat_id;
    uint32_t session_id;
    uint32_t ipv4_host_order;
    uint32_t binding_mode;
    uint32_t flags;
} HYDRA_NET_SEAT_RULE, *PHYDRA_NET_SEAT_RULE;

/* Network WFP: Shared Application / Folder Rule (528 bytes) */
typedef struct _HYDRA_NET_APP_RULE {
    uint32_t kind;
    uint32_t flags;
    uint16_t path[HYDRA_MAX_PATH_CHARS];
} HYDRA_NET_APP_RULE, *PHYDRA_NET_APP_RULE;

/* Network WFP: Atomic Rules Table Update (67840 bytes) */
typedef struct _HYDRA_NET_RULES_TABLE {
    uint32_t abi_version;
    uint32_t seat_rule_count;
    uint32_t app_rule_count;
    uint32_t reserved;
    HYDRA_NET_SEAT_RULE seat_rules[HYDRA_MAX_SEATS];
    HYDRA_NET_APP_RULE  app_rules[HYDRA_MAX_IP_APPS];
} HYDRA_NET_RULES_TABLE, *PHYDRA_NET_RULES_TABLE;

/* Network WFP: Redirect Telemetry Statistics (144 bytes) */
typedef struct _HYDRA_NET_STATS {
    uint64_t bind_redirected_total;
    uint64_t connect_redirected_total;
    uint64_t flows_evaluated_total;
    uint64_t flows_bypassed_total;
    uint32_t active_seat_rules;
    uint32_t active_app_rules;
    uint32_t callouts_registered;
    uint32_t safe_mode_bypass;
    uint64_t per_seat_redirects[HYDRA_MAX_SEATS];
} HYDRA_NET_STATS, *PHYDRA_NET_STATS;

#pragma pack(pop)

/* =========================================================================
 * Compile-Time ABI Layout Assertions
 * ========================================================================= */

HYDRA_STATIC_ASSERT(sizeof(HYDRA_VERSION_INFO)      == 16,    "HYDRA_VERSION_INFO must be 16 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_INPUT_ROUTE_ENTRY) == 544,   "HYDRA_INPUT_ROUTE_ENTRY must be 544 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_INPUT_ROUTE_TABLE) == 69648, "HYDRA_INPUT_ROUTE_TABLE must be 69648 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_INPUT_STATS)       == 72,    "HYDRA_INPUT_STATS must be 72 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_SEAT_LOCK_REQ)     == 8,     "HYDRA_SEAT_LOCK_REQ must be 8 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_INPUT_EVENT)       == 32,    "HYDRA_INPUT_EVENT must be 32 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_INPUT_EVENT_BATCH) == 8200,  "HYDRA_INPUT_EVENT_BATCH must be 8200 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_HOTKEY_CONFIG)     == 16,    "HYDRA_HOTKEY_CONFIG must be 16 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_VDISP_CREATE_REQ)  == 160,   "HYDRA_VDISP_CREATE_REQ must be 160 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_VDISP_REMOVE_REQ)  == 8,     "HYDRA_VDISP_REMOVE_REQ must be 8 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_VDISP_SPLIT_REQ)   == 40,    "HYDRA_VDISP_SPLIT_REQ must be 40 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_VDISP_INFO)        == 48,    "HYDRA_VDISP_INFO must be 48 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_VDISP_LIST_RESP)   == 584,   "HYDRA_VDISP_LIST_RESP must be 584 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_NET_SEAT_RULE)     == 20,    "HYDRA_NET_SEAT_RULE must be 20 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_NET_APP_RULE)      == 528,   "HYDRA_NET_APP_RULE must be 528 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_NET_RULES_TABLE)   == 67840, "HYDRA_NET_RULES_TABLE must be 67840 bytes");
HYDRA_STATIC_ASSERT(sizeof(HYDRA_NET_STATS)         == 144,   "HYDRA_NET_STATS must be 144 bytes");

/* =========================================================================
 * Inline FNV-1a 64-bit Hardware ID Hash Helper (Case-Insensitive ASCII/UTF-16)
 * ========================================================================= */

static __inline uint64_t
HydraHashWideStringFnv1a(
    const uint16_t* Str,
    uint32_t MaxChars
    )
{
    uint64_t hash = HYDRA_FNV1A_64_OFFSET_BASIS;
    uint32_t i;

    if (Str == 0) {
        return 0;
    }

    for (i = 0; i < MaxChars && Str[i] != 0; ++i) {
        uint16_t ch = Str[i];
        if (ch >= (uint16_t)'a' && ch <= (uint16_t)'z') {
            ch = (uint16_t)(ch - ((uint16_t)'a' - (uint16_t)'A'));
        }
        hash ^= (uint64_t)(ch & 0xFFU);
        hash *= HYDRA_FNV1A_64_PRIME;
        hash ^= (uint64_t)((ch >> 8) & 0xFFU);
        hash *= HYDRA_FNV1A_64_PRIME;
    }

    return hash;
}

#ifdef __cplusplus
}
#endif

#endif /* HYDRA_IOCTL_H */
