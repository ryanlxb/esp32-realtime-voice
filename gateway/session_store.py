"""Small JSON session store for reconnect context.

Persists the gateway session id and a short transcript per device so a
reconnect can reuse the same gateway session and inject a context suffix into
the new provider session. Vendor realtime sessions are not resumable; the
transcript summary is the continuity mechanism.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


class SessionStore:
    def __init__(self, path: Path, max_age_s: int = 7200):
        self._path = Path(path)
        self._max_age_s = max_age_s
        self._data: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
        except Exception:
            self._data = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(self._path)

    def save(self, device_key: str, gateway_session_id: str,
             transcript: list[str]) -> None:
        if not device_key:
            return
        self._data[device_key] = {
            "gateway_session_id": gateway_session_id,
            "transcript": list(transcript)[-20:],
            "updated_at": time.time(),
        }
        self._save()

    def load(self, device_key: str) -> dict | None:
        if not device_key:
            return None
        rec = self._data.get(device_key)
        if not rec:
            return None
        if time.time() - float(rec.get("updated_at", 0)) > self._max_age_s:
            self._data.pop(device_key, None)
            self._save()
            return None
        return rec

    @staticmethod
    def resume_suffix(rec: dict | None) -> str:
        if not rec:
            return ""
        lines = rec.get("transcript") or []
        if not lines:
            return ""
        return "\n\n设备重连前的最近对话（请延续上下文）：\n" + "\n".join(lines[-10:])
