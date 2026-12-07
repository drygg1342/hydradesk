"""Real Windows DPAPI (crypt32.dll CryptProtectData / CryptUnprotectData) credential vault."""

from __future__ import annotations

import base64
import ctypes
from ctypes import POINTER, Structure, byref, c_byte, c_void_p, wintypes
import json
from pathlib import Path
import threading
import uuid
from typing import Any

CRYPTPROTECT_UI_FORBIDDEN = 0x01


class DATA_BLOB(Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", POINTER(c_byte)),
    ]


_crypt32 = ctypes.windll.crypt32
_crypt32.CryptProtectData.argtypes = [
    POINTER(DATA_BLOB),
    wintypes.LPCWSTR,
    POINTER(DATA_BLOB),
    c_void_p,
    c_void_p,
    wintypes.DWORD,
    POINTER(DATA_BLOB),
]
_crypt32.CryptProtectData.restype = wintypes.BOOL

_crypt32.CryptUnprotectData.argtypes = [
    POINTER(DATA_BLOB),
    POINTER(wintypes.LPWSTR),
    POINTER(DATA_BLOB),
    c_void_p,
    c_void_p,
    wintypes.DWORD,
    POINTER(DATA_BLOB),
]
_crypt32.CryptUnprotectData.restype = wintypes.BOOL

_kernel32 = ctypes.windll.kernel32
_kernel32.LocalFree.argtypes = [c_void_p]
_kernel32.LocalFree.restype = c_void_p

_ENTROPY = b"HydraDesk-DPAPI-Vault-v1"


def _make_blob(data: bytes) -> tuple[DATA_BLOB, ctypes.Array]:
    buf = (c_byte * max(1, len(data)))()
    if data:
        ctypes.memmove(buf, data, len(data))
    blob = DATA_BLOB(cbData=len(data), pbData=ctypes.cast(buf, POINTER(c_byte)))
    return blob, buf


def dpapi_protect(plaintext: bytes, description: str = "HydraDeskSecret") -> bytes:
    """Encrypt raw bytes using real Windows DPAPI CryptProtectData."""
    in_blob, _in_buf = _make_blob(plaintext)
    ent_blob, _ent_buf = _make_blob(_ENTROPY)
    out_blob = DATA_BLOB()

    ok = _crypt32.CryptProtectData(
        byref(in_blob),
        description,
        byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptProtectData failed with Win32 error {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            _kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(ciphertext: bytes) -> bytes:
    """Decrypt DPAPI-protected bytes using real Windows CryptUnprotectData."""
    in_blob, _in_buf = _make_blob(ciphertext)
    ent_blob, _ent_buf = _make_blob(_ENTROPY)
    out_blob = DATA_BLOB()

    ok = _crypt32.CryptUnprotectData(
        byref(in_blob),
        None,
        byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptUnprotectData failed with Win32 error {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            _kernel32.LocalFree(out_blob.pbData)


class DpapiVault:
    """Thread-safe DPAPI-encrypted secret store persisted to <data_dir>/vault.dpapi."""

    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "vault.dpapi"
        self._lock = threading.RLock()
        self._entries: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            if not self._path.exists():
                self._entries = {}
                return
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._entries = {str(k): str(v) for k, v in raw.items()}
            except Exception:
                self._entries = {}

    def _save(self) -> None:
        tmp = self._path.with_suffix(".dpapi.tmp")
        tmp.write_text(json.dumps(self._entries, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def store_secret(self, plaintext: str, ref_id: str | None = None) -> str:
        """Encrypt `plaintext` with DPAPI and return its opaque vault reference ID."""
        key = ref_id or f"vault:{uuid.uuid4().hex[:16]}"
        cipher = dpapi_protect(plaintext.encode("utf-8"), description=key)
        b64 = base64.b64encode(cipher).decode("ascii")
        with self._lock:
            self._entries[key] = b64
            self._save()
        return key

    def retrieve_secret(self, ref_id: str) -> str | None:
        """Decrypt and return the plaintext secret for `ref_id`, or None if absent."""
        if not ref_id:
            return None
        with self._lock:
            b64 = self._entries.get(ref_id)
        if not b64:
            return None
        cipher = base64.b64decode(b64.encode("ascii"))
        return dpapi_unprotect(cipher).decode("utf-8")

    def delete_secret(self, ref_id: str) -> bool:
        with self._lock:
            removed = self._entries.pop(ref_id, None) is not None
            if removed:
                self._save()
            return removed

    def has_secret(self, ref_id: str) -> bool:
        with self._lock:
            return ref_id in self._entries

    def list_refs(self) -> list[str]:
        with self._lock:
            return sorted(self._entries.keys())
