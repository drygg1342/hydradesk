"""Real Win32 Job Object and SetProcessAffinityMask per-workplace CPU core assignment."""

from __future__ import annotations

import ctypes
from ctypes import Structure, byref, wintypes
import os
import threading
from typing import Any

JobObjectBasicLimitInformation = 2
JOB_OBJECT_LIMIT_AFFINITY = 0x00000010
PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001


class LARGE_INTEGER(Structure):
    _fields_ = [("QuadPart", ctypes.c_longlong)]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", LARGE_INTEGER),
        ("PerJobUserTimeLimit", LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


_kernel32 = ctypes.windll.kernel32
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE

_kernel32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
]
_kernel32.SetInformationJobObject.restype = wintypes.BOOL

_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel32.AssignProcessToJobObject.restype = wintypes.BOOL

_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE

_kernel32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
_kernel32.SetProcessAffinityMask.restype = wintypes.BOOL

_kernel32.GetProcessAffinityMask.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(ctypes.c_size_t),
    ctypes.POINTER(ctypes.c_size_t),
]
_kernel32.GetProcessAffinityMask.restype = wintypes.BOOL

_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


def cores_to_bitmask(cores: list[int], max_cpus: int | None = None) -> int:
    total = max_cpus or os.cpu_count() or 1
    mask = 0
    for c in cores:
        if 0 <= int(c) < total:
            mask |= 1 << int(c)
    if mask == 0:
        # Fallback to all CPUs so Windows never rejects zero affinity mask
        mask = (1 << min(total, 64)) - 1
    return mask


def set_process_affinity(pid: int, cores: list[int]) -> dict[str, Any]:
    """Directly apply SetProcessAffinityMask to a live Windows PID."""
    mask = cores_to_bitmask(cores)
    hproc = _kernel32.OpenProcess(
        PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
    )
    if not hproc:
        return {"ok": False, "pid": pid, "mask": hex(mask), "error": f"OpenProcess error {ctypes.GetLastError()}"}
    try:
        ok = bool(_kernel32.SetProcessAffinityMask(hproc, ctypes.c_size_t(mask)))
        err = 0 if ok else ctypes.GetLastError()
        return {"ok": ok, "pid": pid, "mask": hex(mask), "error": "" if ok else f"Win32 error {err}"}
    finally:
        _kernel32.CloseHandle(hproc)


class SeatAffinityManager:
    """Maintains a real Win32 Job Object per workplace enforcing configured CPU core affinity."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[int, int] = {}  # seat_id -> HANDLE
        self._masks: dict[int, int] = {}

    def configure_seat(self, seat_id: int, cores: list[int]) -> dict[str, Any]:
        mask = cores_to_bitmask(cores)
        with self._lock:
            hjob = self._jobs.get(seat_id)
            if not hjob:
                hjob = int(_kernel32.CreateJobObjectW(None, None) or 0)
                if not hjob:
                    return {
                        "ok": False,
                        "seat_id": seat_id,
                        "error": f"CreateJobObjectW failed ({ctypes.GetLastError()})",
                    }
                self._jobs[seat_id] = hjob

            info = JOBOBJECT_BASIC_LIMIT_INFORMATION()
            info.LimitFlags = JOB_OBJECT_LIMIT_AFFINITY
            info.Affinity = ctypes.c_size_t(mask).value

            ok = bool(
                _kernel32.SetInformationJobObject(
                    hjob,
                    JobObjectBasicLimitInformation,
                    byref(info),
                    ctypes.sizeof(info),
                )
            )
            if ok:
                self._masks[seat_id] = mask
                return {"ok": True, "seat_id": seat_id, "mask": hex(mask), "cores": list(cores)}
            return {
                "ok": False,
                "seat_id": seat_id,
                "mask": hex(mask),
                "error": f"SetInformationJobObject failed ({ctypes.GetLastError()})",
            }

    def assign_pid_to_seat(self, seat_id: int, pid: int) -> dict[str, Any]:
        with self._lock:
            hjob = self._jobs.get(seat_id)
            mask = self._masks.get(seat_id)
        if not hjob:
            return {"ok": False, "seat_id": seat_id, "pid": pid, "error": "Seat job not configured"}

        hproc = _kernel32.OpenProcess(
            PROCESS_SET_INFORMATION | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            int(pid),
        )
        if not hproc:
            return {"ok": False, "seat_id": seat_id, "pid": pid, "error": f"OpenProcess failed ({ctypes.GetLastError()})"}
        try:
            ok = bool(_kernel32.AssignProcessToJobObject(hjob, hproc))
            if not ok and mask:
                # Fallback to direct SetProcessAffinityMask if process is already in a non-nested job
                ok = bool(_kernel32.SetProcessAffinityMask(hproc, ctypes.c_size_t(mask)))
            return {"ok": ok, "seat_id": seat_id, "pid": pid, "mask": hex(mask or 0)}
        finally:
            _kernel32.CloseHandle(hproc)

    def get_summary(self) -> dict[int, str]:
        with self._lock:
            return {sid: hex(mask) for sid, mask in self._masks.items()}

    def close_all(self) -> None:
        with self._lock:
            for hjob in self._jobs.values():
                try:
                    _kernel32.CloseHandle(hjob)
                except Exception:
                    pass
            self._jobs.clear()
            self._masks.clear()
