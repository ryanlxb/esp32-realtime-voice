"""aiohttp app: OTA bootstrap routes + xiaozhi WebSocket endpoint."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import uuid

from aiohttp import web, WSMsgType

from .config import Config
from .ota import DeviceRegistry, activate_post, ota_get, ota_post
from .providers import create_provider
from .session import DeviceSession
from .session_store import SessionStore
from .usage import UsageMeter, is_paid_provider
from .ws_protocol import TYPE_OPUS, server_hello, unpack_binary

log = logging.getLogger(__name__)


async def ws_handler(request: web.Request) -> web.WebSocketResponse:
    cfg: Config = request.app["cfg"]
    registry: DeviceRegistry = request.app["registry"]
    meter: UsageMeter = request.app["meter"]

    auth = request.headers.get("Authorization", "")
    token = auth[len("Bearer "):].strip() if auth.startswith("Bearer ") else auth.strip()
    if not registry.token_valid(token):
        return web.Response(status=401, text="invalid device token")
    if cfg.budget_enforce and is_paid_provider(cfg.provider) and meter.budget_exceeded():
        log.warning("daily budget exceeded; rejecting new device session")
        return web.Response(status=402, text="daily budget exceeded")

    ws = web.WebSocketResponse(heartbeat=30.0, max_msg_size=4 * 1024 * 1024)
    await ws.prepare(request)

    # device hello (10s timeout per protocol)
    try:
        msg = await asyncio.wait_for(ws.receive(), timeout=10.0)
    except asyncio.TimeoutError:
        await ws.close(message=b"hello timeout")
        return ws
    if msg.type != WSMsgType.TEXT:
        await ws.close(message=b"expected hello")
        return ws
    try:
        hello = json.loads(msg.data)
    except Exception:
        await ws.close(message=b"bad hello")
        return ws
    if hello.get("type") != "hello" or hello.get("transport") != "websocket":
        await ws.close(message=b"bad hello")
        return ws

    device_key = request.headers.get("Device-Id") or request.headers.get("Client-Id") or ""
    store: SessionStore = request.app["session_store"]
    resume = store.load(device_key) if device_key else None
    conn_id = uuid.uuid4().hex
    gateway_id = (resume or {}).get("gateway_session_id") or conn_id
    suffix = store.resume_suffix(resume)
    session_cfg = dataclasses.replace(cfg, instructions=cfg.instructions + suffix) if suffix else cfg

    await ws.send_json(server_hello(conn_id, sample_rate=24000, frame_duration=60))

    session = DeviceSession(ws, session_cfg, conn_id, meter,
                            lambda c, e: create_provider(c, e, stack=request.app.get("local_stack")),
                            device_key=device_key, session_store=store,
                            gateway_session_id=gateway_id)
    await session.start()
    request.app["sessions"][conn_id] = session
    log.info("device session %s started (gateway=%s device=%s client=%s)",
             conn_id, gateway_id, request.headers.get("Device-Id"), request.headers.get("Client-Id"))

    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                try:
                    await session.on_text(json.loads(msg.data))
                except json.JSONDecodeError:
                    log.warning("bad JSON from device")
            elif msg.type == WSMsgType.BINARY:
                mtype, payload, ts = unpack_binary(cfg.binary_version, msg.data)
                if mtype == TYPE_OPUS:
                    await session.on_binary(payload, ts)
                else:
                    try:
                        await session.on_text(json.loads(payload))
                    except json.JSONDecodeError:
                        log.warning("bad binary JSON from device")
            elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSED, WSMsgType.CLOSING):
                break
    finally:
        request.app["stats_holder"]["last"] = session.stats
        await session.close()
        request.app["sessions"].pop(conn_id, None)
        log.info("device session %s closed: %s", conn_id, session.stats)
    return ws


async def healthz(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "provider": request.app["cfg"].provider})


async def _on_cleanup(app: web.Application) -> None:
    for s in list(app["sessions"].values()):
        await s.close()
    stack = app.get("local_stack")
    if stack:
        await stack.close()


def create_app(cfg: Config, meter: UsageMeter | None = None,
               registry: DeviceRegistry | None = None) -> web.Application:
    app = web.Application()
    app["cfg"] = cfg
    app["registry"] = registry or DeviceRegistry(cfg)
    app["meter"] = meter or UsageMeter(cfg.log_dir, cfg.daily_budget_cny)
    app["session_store"] = SessionStore(cfg.data_dir / "sessions.json")
    app["sessions"] = {}
    app["stats_holder"] = {}
    if cfg.provider == "local":
        from .local_stack import LocalStack
        app["local_stack"] = LocalStack(cfg)
    app.router.add_post("/xiaozhi/ota/", ota_post)
    app.router.add_get("/xiaozhi/ota/", ota_get)
    app.router.add_post("/xiaozhi/ota/activate", activate_post)
    app.router.add_get("/xiaozhi/v1/", ws_handler)
    app.router.add_get("/healthz", healthz)
    from .demo import demo_page, demo_ws, providers_info
    app.router.add_get("/demo", demo_page)
    app.router.add_get("/demo/ws", demo_ws)
    app.router.add_get("/providers", providers_info)
    app.on_cleanup.append(_on_cleanup)
    return app
