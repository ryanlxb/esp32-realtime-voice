"""Entry point: python -m gateway

Serves HTTP (device/OTA/healthz) and, when certs exist in ./certs, HTTPS for the
browser demo (microphone requires a secure context on LAN IPs).
Generate certs once:  bash deploy/gen-certs.sh
"""
import asyncio
import logging
import ssl

from aiohttp import web

from .config import Config
from .server import create_app


def _ssl_context(cfg: Config):
    cert = cfg.cert_dir / "cert.pem"
    key = cfg.cert_dir / "key.pem"
    if cert.exists() and key.exists():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        return ctx
    return None


async def _run(cfg: Config) -> None:
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, cfg.host, cfg.port).start()
    logging.info("gateway http://%s:%s provider=%s binary_v%s downlink=%sms",
                 cfg.host, cfg.port, cfg.provider, cfg.binary_version, cfg.downlink_frame_ms)
    ctx = _ssl_context(cfg)
    if ctx:
        await web.TCPSite(runner, cfg.host, cfg.tls_port, ssl_context=ctx).start()
        logging.info("gateway https://%s:%s (browser demo: mic works after accepting self-signed cert)",
                     cfg.host, cfg.tls_port)
    else:
        logging.info("TLS off (no certs in %s); for LAN browser mic run deploy/gen-certs.sh", cfg.cert_dir)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = Config.from_env()
    cfg.validate()
    try:
        asyncio.run(_run(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
