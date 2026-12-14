"""XiaoZhi OTA / Activation bootstrap (doc v1.2.1 §4.1; docs/ota.md verified).

POST /xiaozhi/ota/          -> connection settings (websocket.url/token/version),
                               optional firmware URL, optional activation object.
POST /xiaozhi/ota/activate  -> complete binding (challenge); 200 = activated.
GET  /xiaozhi/ota/          -> health (not the POST configuration).

Client-Id header (persisted UUID v4 of the firmware client) is required.
Bound devices normally receive no `activation` object. Configuration is saved
in device NVS and reused on reconnect.
"""
from __future__ import annotations

import json
import random
import time
import uuid

from aiohttp import web

from .config import Config

CHALLENGE_TTL_S = 600  # activation challenge lifetime (seconds)


class DeviceRegistry:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.devices: dict[str, dict] = {}
        self._path = cfg.data_dir / "devices.json"
        if self._path.exists():
            try:
                self.devices = json.loads(self._path.read_text(encoding="utf-8"))
            except Exception:
                self.devices = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self.devices, ensure_ascii=False, indent=2),
                              encoding="utf-8")

    def get_or_create(self, client_id: str, device_id: str = "", mac: str = "") -> dict:
        rec = self.devices.get(client_id)
        if rec is None:
            rec = {
                "client_id": client_id,
                "device_id": device_id,
                "mac": mac,
                "bound": self.cfg.auto_activate,
                "token": uuid.uuid4().hex,
                "code": f"{random.randint(0, 999999):06d}",
                "challenge": uuid.uuid4().hex,
                "challenge_created": time.time(),
                "created": time.time(),
            }
            self.devices[client_id] = rec
            self._save()
        return rec

    def ota_response(self, client_id: str, body: dict) -> dict:
        rec = self.get_or_create(
            client_id,
            device_id=body.get("device_id", ""),
            mac=body.get("mac_address", ""),
        )
        server_time = {"timestamp": int(time.time() * 1000), "timezone": "Asia/Shanghai"}
        if not rec["bound"]:
            created = rec.get("challenge_created", rec.get("created", 0))
            if not rec.get("challenge") or time.time() - created > CHALLENGE_TTL_S:
                rec["challenge"] = uuid.uuid4().hex
                rec["challenge_created"] = time.time()
                self._save()
            return {
                "server_time": server_time,
                "activation": {
                    "code": rec["code"],
                    "message": f"请绑定设备，激活码：{rec['code']}",
                    "challenge": rec["challenge"],
                },
            }
        return {
            "server_time": server_time,
            "firmware": {"version": "1.0.0-poc", "url": ""},
            "websocket": {
                "url": self.cfg.ws_public_url + "/xiaozhi/v1/",
                "token": rec["token"],
                "version": self.cfg.binary_version,
            },
        }

    def activate(self, client_id: str, challenge: str | None) -> bool:
        rec = self.devices.get(client_id)
        if rec is None:
            return False
        if rec["bound"]:
            return True
        if not challenge:
            return False
        if challenge != rec["challenge"]:
            return False
        created = rec.get("challenge_created", rec.get("created", 0))
        if time.time() - created > CHALLENGE_TTL_S:
            rec["challenge"] = uuid.uuid4().hex
            rec["challenge_created"] = time.time()
            self._save()
            return False
        rec["bound"] = True
        rec["challenge"] = ""  # one-time use
        self._save()
        return True

    def token_valid(self, token: str) -> bool:
        return any(r["token"] == token and r["bound"] for r in self.devices.values())


async def ota_post(request: web.Request) -> web.Response:
    registry: DeviceRegistry = request.app["registry"]
    client_id = request.headers.get("Client-Id", "")
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not client_id:
        client_id = body.get("uuid") or body.get("device_id") or ""
    if not client_id:
        return web.json_response({"error": "Client-Id header required"}, status=400)
    return web.json_response(registry.ota_response(client_id, body))


async def ota_get(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


async def activate_post(request: web.Request) -> web.Response:
    registry: DeviceRegistry = request.app["registry"]
    client_id = request.headers.get("Client-Id", "")
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not client_id:
        client_id = body.get("uuid") or ""
    ok = registry.activate(client_id, body.get("challenge"))
    if ok:
        return web.json_response({"success": True, "message": "Device activated"})
    return web.json_response({"success": False, "message": "invalid challenge"}, status=403)
