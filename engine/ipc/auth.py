"""Cryptographic random Bearer token generation, persistence, and verification."""

from __future__ import annotations

import hmac
from pathlib import Path
import secrets


class TokenAuthenticator:
    """Manages local IPC Bearer token stored in `<data_dir>/auth.token`."""

    def __init__(self, data_dir: Path, token_override: str | None = None) -> None:
        self._token_path = data_dir / "auth.token"
        if token_override:
            self._token = token_override.strip()
        else:
            self._token = secrets.token_urlsafe(32)
        self._persist()

    @property
    def token(self) -> str:
        return self._token

    @property
    def token_path(self) -> Path:
        return self._token_path

    def _persist(self) -> None:
        tmp = self._token_path.with_suffix(".token.tmp")
        tmp.write_text(self._token, encoding="utf-8")
        tmp.replace(self._token_path)

    def verify(self, candidate: str | None) -> bool:
        if not candidate:
            return False
        return hmac.compare_digest(candidate.strip(), self._token)

    def extract_from_headers_or_query(
        self, auth_header: str | None, query_token: str | None = None
    ) -> str | None:
        if auth_header:
            parts = auth_header.strip().split(" ", 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                return parts[1].strip()
        if query_token:
            return query_token.strip()
        return None
