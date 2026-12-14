import aiohttp

from gateway.config import Config
from gateway.server import create_app
from aiohttp import web


async def test_ota_auto_activate(gateway):
    cfg, port, app = gateway
    async with aiohttp.ClientSession() as s:
        async with s.post(f"http://127.0.0.1:{port}/xiaozhi/ota/",
                          headers={"Client-Id": "test-client-1"},
                          json={"version": 2, "device_id": "sim", "mac_address": "aa:bb"}) as r:
            assert r.status == 200
            d = await r.json()
    assert "websocket" in d
    assert d["websocket"]["url"].endswith("/xiaozhi/v1/")
    assert d["websocket"]["token"]
    assert d["websocket"]["version"] == cfg.binary_version
    assert "activation" not in d


async def test_ota_requires_client_id(gateway):
    cfg, port, app = gateway
    async with aiohttp.ClientSession() as s:
        async with s.post(f"http://127.0.0.1:{port}/xiaozhi/ota/", json={}) as r:
            assert r.status == 400


async def test_activation_flow(tmp_path):
    cfg = Config(provider="mock", auto_activate=False,
                 log_dir=tmp_path / "logs", data_dir=tmp_path / "data")
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    cfg.public_url = f"ws://127.0.0.1:{port}"
    cid = "test-client-activate"
    try:
        async with aiohttp.ClientSession() as s:
            base = f"http://127.0.0.1:{port}"
            async with s.post(f"{base}/xiaozhi/ota/", headers={"Client-Id": cid},
                              json={"version": 2}) as r:
                d = await r.json()
            assert "activation" in d and "websocket" not in d
            challenge = d["activation"]["challenge"]
            async with s.post(f"{base}/xiaozhi/ota/activate", headers={"Client-Id": cid},
                              json={"challenge": "wrong"}) as r:
                assert r.status == 403
            async with s.post(f"{base}/xiaozhi/ota/activate", headers={"Client-Id": cid},
                              json={"challenge": challenge}) as r:
                assert r.status == 200
            async with s.post(f"{base}/xiaozhi/ota/", headers={"Client-Id": cid},
                              json={"version": 2}) as r:
                d2 = await r.json()
            assert "websocket" in d2 and "activation" not in d2
    finally:
        await runner.cleanup()
