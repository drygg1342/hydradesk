"""Exact ctypes mirror of drivers/common/hydra_ioctl.h + VESA EDID 1.4 128-byte generator.

Every structure uses `_pack_ = 1` (matching `#pragma pack(push, 1)`) and exact fixed-width
little-endian types matching `drivers/common/hydra_ioctl.h` byte-for-byte.
"""

from __future__ import annotations

import ctypes
import struct

# ============================================================================
# Device Type, ABI Version, and Global Limits
# ============================================================================

FILE_DEVICE_HYDRA = 0x8000
HYDRA_IOCTL_ABI_VERSION = 0x00010000
HYDRA_DRIVER_VERSION_1_0 = 0x00010000

METHOD_BUFFERED = 0
FILE_ANY_ACCESS = 0


def CTL_CODE(device_type: int, function: int, method: int, access: int) -> int:
    return (
        ((device_type & 0xFFFF) << 16)
        | ((access & 0x3) << 14)
        | ((function & 0xFFF) << 2)
        | (method & 0x3)
    )


def HYDRA_CTL(fn: int) -> int:
    return CTL_CODE(FILE_DEVICE_HYDRA, fn, METHOD_BUFFERED, FILE_ANY_ACCESS)


HYDRA_MAX_SEATS = 12
HYDRA_MAX_DEVICES = 128
HYDRA_MAX_PATH_CHARS = 260
HYDRA_MAX_VDISPLAYS = 12
HYDRA_MAX_IP_APPS = 128
HYDRA_EVENT_RING_SIZE = 256
HYDRA_EDID_SIZE = 128

# Win32 Symbolic Links
HYDRA_INPUT_WIN32_LINK = r"\\.\HydraInputFilter"
HYDRA_VDISP_WIN32_LINK = r"\\.\HydraVDisplay"
HYDRA_NET_WIN32_LINK = r"\\.\HydraNetWfp"

# ============================================================================
# IOCTL Control Codes (15 Frozen Codes)
# ============================================================================

# Input Filter Driver (0x800..0x805)
IOCTL_HYDRA_INPUT_GET_VERSION = HYDRA_CTL(0x800)  # 0x80002000
IOCTL_HYDRA_INPUT_SET_ROUTES = HYDRA_CTL(0x801)  # 0x80002004
IOCTL_HYDRA_INPUT_GET_STATS = HYDRA_CTL(0x802)  # 0x80002008
IOCTL_HYDRA_INPUT_LOCK_SEAT = HYDRA_CTL(0x803)  # 0x8000200C
IOCTL_HYDRA_INPUT_POLL_EVENTS = HYDRA_CTL(0x804)  # 0x80002010
IOCTL_HYDRA_INPUT_SET_HOTKEY = HYDRA_CTL(0x805)  # 0x80002014

# Virtual Display Driver (0x820..0x824)
IOCTL_HYDRA_VDISP_GET_VERSION = HYDRA_CTL(0x820)  # 0x80002080
IOCTL_HYDRA_VDISP_ADD_MONITOR = HYDRA_CTL(0x821)  # 0x80002084
IOCTL_HYDRA_VDISP_REMOVE_MONITOR = HYDRA_CTL(0x822)  # 0x80002088
IOCTL_HYDRA_VDISP_SET_SPLIT = HYDRA_CTL(0x823)  # 0x8000208C
IOCTL_HYDRA_VDISP_LIST = HYDRA_CTL(0x824)  # 0x80002090

# Network WFP Redirect Driver (0x840..0x843)
IOCTL_HYDRA_NET_GET_VERSION = HYDRA_CTL(0x840)  # 0x80002100
IOCTL_HYDRA_NET_SET_RULES = HYDRA_CTL(0x841)  # 0x80002104
IOCTL_HYDRA_NET_CLEAR_RULES = HYDRA_CTL(0x842)  # 0x80002108
IOCTL_HYDRA_NET_GET_STATS = HYDRA_CTL(0x843)  # 0x8000210C

# ============================================================================
# Enumerations & Bitflags
# ============================================================================

HYDRA_DEV_UNKNOWN = 0
HYDRA_DEV_KEYBOARD = 1
HYDRA_DEV_MOUSE = 2
HYDRA_DEV_HID = 3
HYDRA_DEV_TOUCH = 4

HYDRA_ROUTE_FLAG_NONE = 0x00000000
HYDRA_ROUTE_FLAG_ENABLED = 0x00000001
HYDRA_ROUTE_FLAG_SHARED = 0x00000002
HYDRA_ROUTE_FLAG_LOCKED = 0x00000004
HYDRA_ROUTE_FLAG_MATCH_HASH = 0x00000008
HYDRA_ROUTE_FLAG_MATCH_PREFIX = 0x00000010

HYDRA_INPUT_EVENT_KEY_MAKE = 0x00000001
HYDRA_INPUT_EVENT_KEY_BREAK = 0x00000002
HYDRA_INPUT_EVENT_KEY_E0 = 0x00000004
HYDRA_INPUT_EVENT_MOUSE_MOVE = 0x00000010
HYDRA_INPUT_EVENT_MOUSE_BUTTON = 0x00000020
HYDRA_INPUT_EVENT_MOUSE_WHEEL = 0x00000040
HYDRA_INPUT_EVENT_SWITCHED = 0x00000100
HYDRA_INPUT_EVENT_EMERGENCY = 0x00000200
HYDRA_INPUT_EVENT_DROPPED_LOCK = 0x00000400

HYDRA_MOD_NONE = 0x00000000
HYDRA_MOD_CTRL = 0x00000001
HYDRA_MOD_ALT = 0x00000002
HYDRA_MOD_SHIFT = 0x00000004
HYDRA_MOD_WIN = 0x00000008
HYDRA_DEFAULT_SWITCH_SCANCODE = 0x58
HYDRA_DEFAULT_SWITCH_VKEY = 0x7B

HYDRA_SPLIT_NONE = 0
HYDRA_SPLIT_2X1 = 1
HYDRA_SPLIT_1X2 = 2
HYDRA_SPLIT_2X2 = 3

HYDRA_VDISP_FLAG_ACTIVE = 0x00000001
HYDRA_VDISP_FLAG_CUSTOM_EDID = 0x00000002
HYDRA_VDISP_FLAG_SPLIT_TILE = 0x00000004
HYDRA_VDISP_FLAG_HW_CURSOR = 0x00000008

HYDRA_IP_MODE_ALL_APPS = 0
HYDRA_IP_MODE_SELECTED_ONLY = 1
HYDRA_IP_MODE_ALL_EXCEPT_SELECTED = 2

HYDRA_NET_RULE_KIND_APP = 0
HYDRA_NET_RULE_KIND_FOLDER = 1

HYDRA_NET_RULE_FLAG_ENABLED = 0x00000001
HYDRA_NET_SEAT_FLAG_ENABLED = 0x00000001
HYDRA_NET_SEAT_FLAG_BIND = 0x00000002
HYDRA_NET_SEAT_FLAG_CONNECT = 0x00000004

HYDRA_FNV1A_64_OFFSET_BASIS = 0xCBF29CE484222325
HYDRA_FNV1A_64_PRIME = 0x00000100000001B3


# ============================================================================
# Packed Binary ABI Structures (_pack_ = 1)
# ============================================================================


class HYDRA_VERSION_INFO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("abi_version", ctypes.c_uint32),
        ("driver_version", ctypes.c_uint32),
        ("capabilities", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class HYDRA_INPUT_ROUTE_ENTRY(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("device_hash", ctypes.c_uint64),
        ("device_type", ctypes.c_uint32),
        ("seat_id", ctypes.c_uint32),
        ("target_session_id", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("instance_id", ctypes.c_uint16 * HYDRA_MAX_PATH_CHARS),
    ]


class HYDRA_INPUT_ROUTE_TABLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("abi_version", ctypes.c_uint32),
        ("entry_count", ctypes.c_uint32),
        ("active_seat_mask", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("entries", HYDRA_INPUT_ROUTE_ENTRY * HYDRA_MAX_DEVICES),
    ]


class HYDRA_INPUT_STATS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("kbd_packets_total", ctypes.c_uint64),
        ("mou_packets_total", ctypes.c_uint64),
        ("packets_redirected", ctypes.c_uint64),
        ("packets_dropped_locked", ctypes.c_uint64),
        ("hotkey_switches", ctypes.c_uint64),
        ("ring_overflows", ctypes.c_uint64),
        ("attached_keyboards", ctypes.c_uint32),
        ("attached_mice", ctypes.c_uint32),
        ("active_route_count", ctypes.c_uint32),
        ("locked_seat_mask", ctypes.c_uint32),
        ("safe_mode_bypass", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


class HYDRA_SEAT_LOCK_REQ(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("seat_id", ctypes.c_uint32),
        ("locked", ctypes.c_uint32),
    ]


class HYDRA_INPUT_EVENT(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("timestamp_qpc", ctypes.c_uint64),
        ("device_hash", ctypes.c_uint64),
        ("device_type", ctypes.c_uint32),
        ("seat_id", ctypes.c_uint32),
        ("code", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class HYDRA_INPUT_EVENT_BATCH(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("event_count", ctypes.c_uint32),
        ("dropped_count", ctypes.c_uint32),
        ("events", HYDRA_INPUT_EVENT * HYDRA_EVENT_RING_SIZE),
    ]


class HYDRA_HOTKEY_CONFIG(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("enabled", ctypes.c_uint32),
        ("modifiers", ctypes.c_uint32),
        ("scan_code", ctypes.c_uint32),
        ("vkey", ctypes.c_uint32),
    ]


class HYDRA_VDISP_CREATE_REQ(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("connector_index", ctypes.c_uint32),
        ("seat_id", ctypes.c_uint32),
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("refresh_hz", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("edid", ctypes.c_uint8 * HYDRA_EDID_SIZE),
        ("parent_x", ctypes.c_uint32),
        ("parent_y", ctypes.c_uint32),
    ]


class HYDRA_VDISP_REMOVE_REQ(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("connector_index", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class HYDRA_VDISP_SPLIT_REQ(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("layout", ctypes.c_uint32),
        ("total_width", ctypes.c_uint32),
        ("total_height", ctypes.c_uint32),
        ("refresh_hz", ctypes.c_uint32),
        ("base_connector", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("seat_ids", ctypes.c_uint32 * 4),
    ]


class HYDRA_VDISP_INFO(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("connector_index", ctypes.c_uint32),
        ("seat_id", ctypes.c_uint32),
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("refresh_hz", ctypes.c_uint32),
        ("active", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("parent_x", ctypes.c_uint32),
        ("parent_y", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("frames_presented", ctypes.c_uint64),
    ]


class HYDRA_VDISP_LIST_RESP(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("count", ctypes.c_uint32),
        ("max_connectors", ctypes.c_uint32),
        ("monitors", HYDRA_VDISP_INFO * HYDRA_MAX_VDISPLAYS),
    ]


class HYDRA_NET_SEAT_RULE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("seat_id", ctypes.c_uint32),
        ("session_id", ctypes.c_uint32),
        ("ipv4_host_order", ctypes.c_uint32),
        ("binding_mode", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
    ]


class HYDRA_NET_APP_RULE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("kind", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("path", ctypes.c_uint16 * HYDRA_MAX_PATH_CHARS),
    ]


class HYDRA_NET_RULES_TABLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("abi_version", ctypes.c_uint32),
        ("seat_rule_count", ctypes.c_uint32),
        ("app_rule_count", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
        ("seat_rules", HYDRA_NET_SEAT_RULE * HYDRA_MAX_SEATS),
        ("app_rules", HYDRA_NET_APP_RULE * HYDRA_MAX_IP_APPS),
    ]


class HYDRA_NET_STATS(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("bind_redirected_total", ctypes.c_uint64),
        ("connect_redirected_total", ctypes.c_uint64),
        ("flows_evaluated_total", ctypes.c_uint64),
        ("flows_bypassed_total", ctypes.c_uint64),
        ("active_seat_rules", ctypes.c_uint32),
        ("active_app_rules", ctypes.c_uint32),
        ("callouts_registered", ctypes.c_uint32),
        ("safe_mode_bypass", ctypes.c_uint32),
        ("per_seat_redirects", ctypes.c_uint64 * HYDRA_MAX_SEATS),
    ]


EXPECTED_STRUCT_SIZES: dict[str, tuple[type[ctypes.Structure], int]] = {
    "HYDRA_VERSION_INFO": (HYDRA_VERSION_INFO, 16),
    "HYDRA_INPUT_ROUTE_ENTRY": (HYDRA_INPUT_ROUTE_ENTRY, 544),
    "HYDRA_INPUT_ROUTE_TABLE": (HYDRA_INPUT_ROUTE_TABLE, 69648),
    "HYDRA_INPUT_STATS": (HYDRA_INPUT_STATS, 72),
    "HYDRA_SEAT_LOCK_REQ": (HYDRA_SEAT_LOCK_REQ, 8),
    "HYDRA_INPUT_EVENT": (HYDRA_INPUT_EVENT, 32),
    "HYDRA_INPUT_EVENT_BATCH": (HYDRA_INPUT_EVENT_BATCH, 8200),
    "HYDRA_HOTKEY_CONFIG": (HYDRA_HOTKEY_CONFIG, 16),
    "HYDRA_VDISP_CREATE_REQ": (HYDRA_VDISP_CREATE_REQ, 160),
    "HYDRA_VDISP_REMOVE_REQ": (HYDRA_VDISP_REMOVE_REQ, 8),
    "HYDRA_VDISP_SPLIT_REQ": (HYDRA_VDISP_SPLIT_REQ, 40),
    "HYDRA_VDISP_INFO": (HYDRA_VDISP_INFO, 48),
    "HYDRA_VDISP_LIST_RESP": (HYDRA_VDISP_LIST_RESP, 584),
    "HYDRA_NET_SEAT_RULE": (HYDRA_NET_SEAT_RULE, 20),
    "HYDRA_NET_APP_RULE": (HYDRA_NET_APP_RULE, 528),
    "HYDRA_NET_RULES_TABLE": (HYDRA_NET_RULES_TABLE, 67840),
    "HYDRA_NET_STATS": (HYDRA_NET_STATS, 144),
}

for _name, (_cls, _expected_size) in EXPECTED_STRUCT_SIZES.items():
    assert ctypes.sizeof(_cls) == _expected_size, (
        f"ABI mismatch for {_name}: got {ctypes.sizeof(_cls)}, expected {_expected_size}"
    )


def pack_utf16_array(text: str, max_chars: int = HYDRA_MAX_PATH_CHARS) -> ctypes.Array:
    """Pack a Python str into a null-terminated uint16_t[max_chars] array."""
    arr = (ctypes.c_uint16 * max_chars)()
    encoded = text.encode("utf-16-le")
    units = min(max_chars - 1, len(encoded) // 2)
    for i in range(units):
        arr[i] = encoded[2 * i] | (encoded[2 * i + 1] << 8)
    arr[units] = 0
    return arr


def hydra_hash_wide_string_fnv1a(text: str, max_chars: int = HYDRA_MAX_PATH_CHARS) -> int:
    """Exact Python equivalent of HydraHashWideStringFnv1a in drivers/common/hydra_ioctl.h."""
    if not text:
        return 0
    mask64 = 0xFFFFFFFFFFFFFFFF
    h = HYDRA_FNV1A_64_OFFSET_BASIS
    encoded = text.encode("utf-16-le")
    count = min(max_chars, len(encoded) // 2)
    for i in range(count):
        ch = encoded[2 * i] | (encoded[2 * i + 1] << 8)
        if ch == 0:
            break
        if ord("a") <= ch <= ord("z"):
            ch = ch - (ord("a") - ord("A"))
        h ^= ch & 0xFF
        h = (h * HYDRA_FNV1A_64_PRIME) & mask64
        h ^= (ch >> 8) & 0xFF
        h = (h * HYDRA_FNV1A_64_PRIME) & mask64
    return h


def build_vesa_edid_14(
    width: int = 1920,
    height: int = 1080,
    refresh_hz: int = 60,
    monitor_name: str = "HydraDesk Virtual",
    serial_num: int = 1,
) -> bytes:
    """Generate a standards-compliant 128-byte VESA EDID 1.4 block for virtual display creation."""
    width = max(640, min(4095, int(width)))
    height = max(480, min(4095, int(height)))
    refresh_hz = max(24, min(240, int(refresh_hz)))

    edid = bytearray(HYDRA_EDID_SIZE)

    # 0..7: Fixed VESA EDID header
    edid[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"

    # 8..9: Manufacturer PnP ID "HYD" (5-bit ASCII offset by 'A'-1 = 0x40)
    # H=8, Y=25, D=4 -> (8 << 10) | (25 << 5) | 4 = 0x2324 (big-endian)
    mfg = ((ord("H") - 0x40) << 10) | ((ord("Y") - 0x40) << 5) | (ord("D") - 0x40)
    edid[8] = (mfg >> 8) & 0xFF
    edid[9] = mfg & 0xFF

    # 10..11: Product code (LE)
    struct.pack_into("<H", edid, 10, 0x2706)
    # 12..15: 32-bit Serial Number (LE)
    struct.pack_into("<I", edid, 12, serial_num & 0xFFFFFFFF)
    # 16..17: Week 1, Year 2026 (2026 - 1990 = 36)
    edid[16] = 1
    edid[17] = 36
    # 18..19: EDID Version 1.4
    edid[18] = 1
    edid[19] = 4

    # 20..24: Basic display parameters (Digital, 8-bit, DisplayPort, ~53x30cm, gamma 2.2)
    edid[20] = 0xA5  # Digital input, 8 bits per color, DisplayPort
    edid[21] = 53  # Horizontal screen size (cm)
    edid[22] = 30  # Vertical screen size (cm)
    edid[23] = 120  # Gamma 2.20 = (120 + 100) / 100
    edid[24] = 0x06  # RGB 4:4:4 + Preferred timing mode includes native pixel format

    # 25..34: Standard sRGB chromaticity coordinates
    edid[25:35] = bytes([0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54])

    # 35..37: Established timings
    edid[35:38] = bytes([0x21, 0x08, 0x00])

    # 38..53: Standard timings (unused slots = 0x01 0x01)
    for off in range(38, 54, 2):
        edid[off] = 0x01
        edid[off + 1] = 0x01

    # 54..71: Descriptor 1 — Detailed Timing Descriptor (CVT-RB style blanking)
    h_blank = 160
    v_blank = 45
    h_front_porch = 48
    h_sync = 32
    v_front_porch = 3
    v_sync = 5

    pixel_clock_hz = (width + h_blank) * (height + v_blank) * refresh_hz
    pixel_clock_10khz = max(1, min(65535, pixel_clock_hz // 10000))
    struct.pack_into("<H", edid, 54, pixel_clock_10khz)
    edid[56] = width & 0xFF
    edid[57] = h_blank & 0xFF
    edid[58] = (((width >> 8) & 0x0F) << 4) | ((h_blank >> 8) & 0x0F)
    edid[59] = height & 0xFF
    edid[60] = v_blank & 0xFF
    edid[61] = (((height >> 8) & 0x0F) << 4) | ((v_blank >> 8) & 0x0F)
    edid[62] = h_front_porch & 0xFF
    edid[63] = h_sync & 0xFF
    edid[64] = ((v_front_porch & 0x0F) << 4) | (v_sync & 0x0F)
    edid[65] = (
        (((h_front_porch >> 8) & 0x03) << 6)
        | (((h_sync >> 8) & 0x03) << 4)
        | (((v_front_porch >> 4) & 0x03) << 2)
        | ((v_sync >> 4) & 0x03)
    )
    # Image size mm (530x300)
    edid[66] = 530 & 0xFF
    edid[67] = 300 & 0xFF
    edid[68] = (((530 >> 8) & 0x0F) << 4) | ((300 >> 8) & 0x0F)
    edid[69] = 0
    edid[70] = 0
    edid[71] = 0x1E  # Non-interlaced, digital separate sync (+H, +V)

    # 72..89: Descriptor 2 — Monitor Name Descriptor (tag 0xFC)
    edid[72:77] = bytes([0x00, 0x00, 0x00, 0xFC, 0x00])
    clean_name = (monitor_name or "HydraDesk Virtual").encode("ascii", errors="ignore")[:13]
    name_block = bytearray(b"\x20" * 13)
    name_block[: len(clean_name)] = clean_name
    if len(clean_name) < 13:
        name_block[len(clean_name)] = 0x0A  # LF terminator per VESA spec
    edid[77:90] = name_block

    # 90..107: Descriptor 3 — Display Range Limits (tag 0xFD)
    edid[90:95] = bytes([0x00, 0x00, 0x00, 0xFD, 0x00])
    edid[95] = 24  # min V-rate Hz
    edid[96] = 240  # max V-rate Hz
    edid[97] = 15  # min H-rate kHz
    edid[98] = 255  # max H-rate kHz
    edid[99] = 60  # max pixel clock 600 MHz
    edid[100] = 0x00
    edid[101:108] = bytes([0x0A, 0x20, 0x20, 0x20, 0x20, 0x20, 0x20])

    # 108..125: Descriptor 4 — Serial Number String (tag 0xFF)
    edid[108:113] = bytes([0x00, 0x00, 0x00, 0xFF, 0x00])
    ser_txt = f"HYD{serial_num:08d}".encode("ascii")[:13]
    ser_block = bytearray(b"\x20" * 13)
    ser_block[: len(ser_txt)] = ser_txt
    if len(ser_txt) < 13:
        ser_block[len(ser_txt)] = 0x0A
    edid[113:126] = ser_block

    # 126: Extension block count = 0
    edid[126] = 0

    # 127: Checksum such that sum(edid[0..127]) % 256 == 0
    edid[127] = (256 - (sum(edid[:127]) % 256)) % 256
    return bytes(edid)
