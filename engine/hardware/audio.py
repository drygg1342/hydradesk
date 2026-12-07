"""Real Windows WASAPI Core Audio discovery, PolicyConfig switching, and test chime."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, byref, c_int, c_uint, c_ulong, c_void_p, wintypes
import io
import math
import struct
import threading
import wave
import winsound
from typing import Any

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

from engine.hardware.usb_topology import get_ancestor_chain
from engine.models import HardwareDevice

# Audio DataFlow
E_RENDER = 0
E_CAPTURE = 1
E_ALL = 2

# Audio Roles
E_CONSOLE = 0
E_MULTIMEDIA = 1
E_COMMUNICATIONS = 2

# Device states
DEVICE_STATE_ACTIVE = 0x00000001
DEVICE_STATE_DISABLED = 0x00000002
DEVICE_STATE_NOTPRESENT = 0x00000004
DEVICE_STATE_UNPLUGGED = 0x00000008
DEVICE_STATEMASK_RELEVANT = DEVICE_STATE_ACTIVE | DEVICE_STATE_UNPLUGGED | DEVICE_STATE_DISABLED

STGM_READ = 0x00000000

CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_IMMDeviceEnumerator = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_IMMDeviceCollection = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
IID_IMMDevice = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
IID_IPropertyStore = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")

CLSID_PolicyConfigClient = GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}")
IID_IPolicyConfig = GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")

VT_LPWSTR = 31
VT_CLSID = 72


class PROPERTYKEY(Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(Structure):
    _fields_ = [
        ("vt", wintypes.USHORT),
        ("wReserved1", wintypes.USHORT),
        ("wReserved2", wintypes.USHORT),
        ("wReserved3", wintypes.USHORT),
        ("pwszVal", ctypes.c_void_p),
        ("pad", ctypes.c_ulonglong),
    ]


PKEY_Device_FriendlyName = PROPERTYKEY(
    GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14
)
PKEY_Device_DeviceDesc = PROPERTYKEY(
    GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 2
)
PKEY_Device_ContainerId = PROPERTYKEY(
    GUID("{8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C}"), 2
)
PKEY_Device_InstanceId = PROPERTYKEY(
    GUID("{78C34FC8-104A-4ACA-9EA4-524D52996E57}"), 256
)


class IPropertyStore(IUnknown):
    _iid_ = IID_IPropertyStore
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(wintypes.DWORD), "cProps")),
        COMMETHOD(
            [],
            HRESULT,
            "GetAt",
            (["in"], wintypes.DWORD, "iProp"),
            (["out"], POINTER(PROPERTYKEY), "pkey"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "GetValue",
            (["in"], POINTER(PROPERTYKEY), "key"),
            (["in"], POINTER(PROPVARIANT), "pv"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "SetValue",
            (["in"], POINTER(PROPERTYKEY), "key"),
            (["in"], POINTER(PROPVARIANT), "propvar"),
        ),
        COMMETHOD([], HRESULT, "Commit"),
    ]


class IMMDevice(IUnknown):
    _iid_ = IID_IMMDevice
    _methods_ = [
        COMMETHOD(
            [],
            HRESULT,
            "Activate",
            (["in"], POINTER(GUID), "iid"),
            (["in"], wintypes.DWORD, "dwClsCtx"),
            (["in"], c_void_p, "pActivationParams"),
            (["out"], POINTER(c_void_p), "ppInterface"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "OpenPropertyStore",
            (["in"], wintypes.DWORD, "stgmAccess"),
            (["out"], POINTER(POINTER(IPropertyStore)), "ppProperties"),
        ),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(wintypes.LPWSTR), "ppstrId")),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(wintypes.DWORD), "pdwState")),
    ]


class IMMDeviceCollection(IUnknown):
    _iid_ = IID_IMMDeviceCollection
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint), "pcDevices")),
        COMMETHOD(
            [],
            HRESULT,
            "Item",
            (["in"], c_uint, "nDevice"),
            (["out"], POINTER(POINTER(IMMDevice)), "ppDevice"),
        ),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = IID_IMMDeviceEnumerator
    _methods_ = [
        COMMETHOD(
            [],
            HRESULT,
            "EnumAudioEndpoints",
            (["in"], c_int, "dataFlow"),
            (["in"], wintypes.DWORD, "dwStateMask"),
            (["out"], POINTER(POINTER(IMMDeviceCollection)), "ppDevices"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "GetDefaultAudioEndpoint",
            (["in"], c_int, "dataFlow"),
            (["in"], c_int, "role"),
            (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "GetDevice",
            (["in"], wintypes.LPCWSTR, "pwstrId"),
            (["out"], POINTER(POINTER(IMMDevice)), "ppDevice"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "RegisterEndpointNotificationCallback",
            (["in"], c_void_p, "pClient"),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "UnregisterEndpointNotificationCallback",
            (["in"], c_void_p, "pClient"),
        ),
    ]


class IPolicyConfig(IUnknown):
    _iid_ = IID_IPolicyConfig
    _methods_ = [
        COMMETHOD([], HRESULT, "GetMixFormat", (["in"], wintypes.LPCWSTR, "pwstr"), (["out"], POINTER(c_void_p), "pp")),
        COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], c_int, "bDef"), (["out"], POINTER(c_void_p), "pp")),
        COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstr")),
        COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], c_void_p, "p1"), (["in"], c_void_p, "p2")),
        COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], c_int, "bDef"), (["out"], POINTER(ctypes.c_longlong), "p1"), (["out"], POINTER(ctypes.c_longlong), "p2")),
        COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], POINTER(ctypes.c_longlong), "p1")),
        COMMETHOD([], HRESULT, "GetShareMode", (["in"], wintypes.LPCWSTR, "pwstr"), (["out"], c_void_p, "pMode")),
        COMMETHOD([], HRESULT, "SetShareMode", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], c_void_p, "pMode")),
        COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], POINTER(PROPERTYKEY), "key"), (["out"], POINTER(PROPVARIANT), "pv")),
        COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], wintypes.LPCWSTR, "pwstr"), (["in"], POINTER(PROPERTYKEY), "key"), (["in"], POINTER(PROPVARIANT), "pv")),
        COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], wintypes.LPCWSTR, "wszDeviceId"), (["in"], c_int, "eRole")),
        COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], wintypes.LPCWSTR, "wszDeviceId"), (["in"], c_int, "bVisible")),
    ]


_ole32 = ctypes.windll.ole32
_ole32.PropVariantClear.argtypes = [POINTER(PROPVARIANT)]
_ole32.PropVariantClear.restype = ctypes.c_long


def _read_prop_string(store: Any, pkey: PROPERTYKEY) -> str:
    pv = PROPVARIANT()
    try:
        store.GetValue(byref(pkey), byref(pv))
        if pv.vt == VT_LPWSTR and pv.pwszVal:
            return ctypes.wstring_at(pv.pwszVal)
        if pv.vt == VT_CLSID and pv.pwszVal:
            g = ctypes.cast(pv.pwszVal, POINTER(GUID)).contents
            return str(g)
    except Exception:
        return ""
    finally:
        try:
            _ole32.PropVariantClear(byref(pv))
        except Exception:
            pass
    return ""


def _state_label(state: int) -> str:
    if state == DEVICE_STATE_ACTIVE:
        return "active"
    if state == DEVICE_STATE_UNPLUGGED:
        return "unplugged"
    if state == DEVICE_STATE_DISABLED:
        return "disabled"
    return "notpresent"


def enumerate_audio_endpoints(
    device_to_parent_hub: dict[str, str] | None = None,
) -> tuple[list[HardwareDevice], list[HardwareDevice]]:
    """Enumerate active & disconnected WASAPI render and capture endpoints via COM IMMDeviceEnumerator."""
    hub_map = device_to_parent_hub or {}
    render_devices: list[HardwareDevice] = []
    capture_devices: list[HardwareDevice] = []

    comtypes.CoInitialize()
    try:
        enumerator = comtypes.CoCreateInstance(
            CLSID_MMDeviceEnumerator,
            interface=IMMDeviceEnumerator,
            clsctx=comtypes.CLSCTX_ALL,
        )

        # Find current default render & capture IDs
        default_ids: dict[int, str] = {}
        for flow in (E_RENDER, E_CAPTURE):
            try:
                def_dev = enumerator.GetDefaultAudioEndpoint(flow, E_CONSOLE)
                default_ids[flow] = str(def_dev.GetId() or "")
            except Exception:
                default_ids[flow] = ""

        for flow, out_list, dev_class, flow_label in (
            (E_RENDER, render_devices, "audio_render", "render"),
            (E_CAPTURE, capture_devices, "audio_capture", "capture"),
        ):
            try:
                collection = enumerator.EnumAudioEndpoints(flow, DEVICE_STATEMASK_RELEVANT)
                count = collection.GetCount()
            except Exception:
                continue

            for idx in range(count):
                try:
                    dev = collection.Item(idx)
                    endpoint_id = str(dev.GetId() or "")
                    if not endpoint_id:
                        continue
                    state_val = int(dev.GetState())
                    state_str = _state_label(state_val)
                    store = dev.OpenPropertyStore(STGM_READ)
                    friendly = _read_prop_string(store, PKEY_Device_FriendlyName)
                    desc = _read_prop_string(store, PKEY_Device_DeviceDesc)
                    container_id = _read_prop_string(store, PKEY_Device_ContainerId)
                    pnp_id = _read_prop_string(store, PKEY_Device_InstanceId)
                except Exception:
                    continue

                # Link audio endpoint to USB hub if USB audio device
                parent_hub = ""
                if pnp_id:
                    parent_hub = hub_map.get(pnp_id.upper(), "")
                    if not parent_hub:
                        for anc in get_ancestor_chain(pnp_id, max_depth=8):
                            if anc.upper() in hub_map:
                                parent_hub = hub_map[anc.upper()]
                                break

                is_active = state_val == DEVICE_STATE_ACTIVE
                is_default = endpoint_id.lower() == default_ids.get(flow, "").lower() and is_active
                name = friendly or desc or f"Audio Endpoint {idx + 1}"

                out_list.append(
                    HardwareDevice(
                        id=endpoint_id,
                        device_class=dev_class,  # type: ignore[arg-type]
                        name=desc or name,
                        friendly_name=name,
                        shareable=True,
                        connected=is_active,
                        is_default=is_default,
                        can_indicate=(flow == E_RENDER and is_active),
                        pnp_instance_id=pnp_id,
                        container_id=container_id,
                        composite_group_id=container_id.upper() if container_id else "",
                        parent_hub_id=parent_hub,
                        audio_flow=flow_label,
                        audio_state=state_str,
                        extra={"state_code": state_val},
                    )
                )
    except Exception:
        pass
    finally:
        comtypes.CoUninitialize()

    render_devices.sort(key=lambda d: (not d.is_default, not d.connected, d.friendly_name.lower()))
    capture_devices.sort(key=lambda d: (not d.is_default, not d.connected, d.friendly_name.lower()))
    return render_devices, capture_devices


def set_default_audio_endpoint(endpoint_id: str) -> dict[str, Any]:
    """Switch Windows default audio endpoint using COM PolicyConfigClient::SetDefaultEndpoint."""
    if not endpoint_id:
        return {"ok": False, "error": "endpoint_id is required"}

    comtypes.CoInitialize()
    try:
        policy = comtypes.CoCreateInstance(
            CLSID_PolicyConfigClient,
            interface=IPolicyConfig,
            clsctx=comtypes.CLSCTX_ALL,
        )
        for role in (E_CONSOLE, E_MULTIMEDIA, E_COMMUNICATIONS):
            policy.SetDefaultEndpoint(endpoint_id, role)
        return {"ok": True, "endpoint_id": endpoint_id, "roles": ["console", "multimedia", "communications"]}
    except Exception as exc:
        return {"ok": False, "endpoint_id": endpoint_id, "error": str(exc)}
    finally:
        comtypes.CoUninitialize()


def synthesize_stereo_chime_wav(duration_s: float = 1.4, sample_rate: int = 44100) -> bytes:
    """Generate a pleasant stereo arpeggio test chime WAV buffer in memory (HydraDesk audio indication)."""
    notes = [523.25, 659.25, 783.99, 1046.50]  # C5 - E5 - G5 - C6
    total_frames = int(duration_s * sample_rate)
    note_len = max(1, total_frames // len(notes))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        pcm = bytearray()
        for i in range(total_frames):
            t = i / sample_rate
            note_idx = min(len(notes) - 1, i // note_len)
            local_t = (i - note_idx * note_len) / note_len
            freq = notes[note_idx]
            # Smooth envelope per note
            env = math.sin(min(1.0, local_t * 8.0) * math.pi * 0.5) * math.exp(-3.2 * local_t)
            # Gentle stereo pan sweep left -> right
            pan = i / max(1, total_frames - 1)
            sig = (
                0.55 * math.sin(2.0 * math.pi * freq * t)
                + 0.20 * math.sin(2.0 * math.pi * freq * 2.0 * t)
            ) * env * 0.45
            left = int(max(-32767, min(32767, sig * math.cos(pan * math.pi * 0.5) * 32767)))
            right = int(max(-32767, min(32767, sig * math.sin(pan * math.pi * 0.5) * 32767)))
            pcm.extend(struct.pack("<hh", left, right))
        wf.writeframes(bytes(pcm))
    return buf.getvalue()


def play_audio_indication(endpoint_id: str | None = None, async_play: bool = True) -> dict[str, Any]:
    """Play stereo test chime on the requested WASAPI endpoint (briefly switching default if specified)."""
    wav_bytes = synthesize_stereo_chime_wav(duration_s=1.2)

    def _worker() -> None:
        prev_default = ""
        switched = False
        if endpoint_id:
            try:
                comtypes.CoInitialize()
                try:
                    enum = comtypes.CoCreateInstance(
                        CLSID_MMDeviceEnumerator,
                        interface=IMMDeviceEnumerator,
                        clsctx=comtypes.CLSCTX_ALL,
                    )
                    prev_dev = enum.GetDefaultAudioEndpoint(E_RENDER, E_CONSOLE)
                    prev_default = str(prev_dev.GetId() or "")
                finally:
                    comtypes.CoUninitialize()
            except Exception:
                prev_default = ""

            if prev_default and prev_default.lower() != endpoint_id.lower():
                res = set_default_audio_endpoint(endpoint_id)
                switched = bool(res.get("ok"))
        try:
            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
        except Exception:
            pass
        finally:
            if switched and prev_default:
                set_default_audio_endpoint(prev_default)

    if async_play:
        t = threading.Thread(target=_worker, name="HydraAudioChime", daemon=True)
        t.start()
        return {"ok": True, "endpoint_id": endpoint_id or "default", "playing": True}
    _worker()
    return {"ok": True, "endpoint_id": endpoint_id or "default", "playing": False}
