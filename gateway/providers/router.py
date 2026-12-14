"""Runtime provider failover router.

Keeps one active provider and switches to PROVIDER_FALLBACK on a ProviderError.
Vendor realtime sessions are not resumed; the DeviceSession/session store keeps
the business context and the next turn uses the fallback provider.
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging

from ..events import ProviderError

log = logging.getLogger(__name__)


class ProviderRouter:
    def __init__(self, cfg, emit, factory, on_switch=None):
        self._cfg = cfg
        self._emit_outer = emit
        self._factory = factory
        self._on_switch = on_switch
        self._primary = cfg.provider
        self._fallback = cfg.provider_fallback
        self._active = None
        self._switching = False
        self._closed = False

    @property
    def name(self) -> str:
        return self._active.name if self._active else self._primary

    @property
    def uplink_frame_bytes(self) -> int:
        return self._active.uplink_frame_bytes if self._active else 3200

    @property
    def uplink_frame_ms(self) -> int:
        return self._active.uplink_frame_ms if self._active else 100

    @property
    def strict_pacing(self) -> bool:
        return self._active.strict_pacing if self._active else False

    async def connect(self) -> None:
        if await self._connect_one(self._primary):
            return
        if self._fallback and await self._connect_one(self._fallback):
            log.warning("primary %s unavailable; using fallback %s",
                        self._primary, self._fallback)
            return
        raise RuntimeError("no provider available")

    async def _connect_one(self, name: str) -> bool:
        if not name:
            return False
        cfg = dataclasses.replace(self._cfg, provider=name)
        provider = self._factory(cfg, self._emit)
        try:
            await provider.connect()
        except Exception as e:
            log.warning("provider %s connect failed: %s", name, e)
            try:
                await provider.close()
            except Exception:
                pass
            return False
        self._active = provider
        log.info("provider active: %s", name)
        return True

    def _emit(self, ev) -> None:
        if isinstance(ev, ProviderError):
            self._schedule_failover(ev)
        self._emit_outer(ev)

    def _schedule_failover(self, ev) -> None:
        # Only a connected active provider can be failed over; ignore errors
        # emitted while the primary/fallback is still connecting.
        if self._closed or self._switching or self._active is None or not self._fallback:
            return
        if self._active.name == self._fallback:
            return
        asyncio.create_task(self._failover(ev))

    async def _failover(self, ev) -> None:
        if self._switching or self._closed:
            return
        self._switching = True
        old = self._active
        old_name = old.name if old else self._primary
        try:
            if old:
                try:
                    await old.close()
                except Exception as e:
                    log.warning("old provider close error: %s", e)
            self._active = None
            if self._closed:
                return
            if await self._connect_one(self._fallback):
                if self._closed:
                    if self._active:
                        await self._active.close()
                        self._active = None
                    return
                log.warning("provider failover %s -> %s", old_name, self._fallback)
                if self._on_switch:
                    try:
                        self._on_switch(old_name, self._fallback)
                    except Exception as e:
                        log.warning("provider switch callback error: %s", e)
            else:
                log.error("provider failover %s -> %s failed",
                          old_name, self._fallback)
        finally:
            self._switching = False

    async def send_audio(self, pcm: bytes) -> None:
        if self._active:
            await self._active.send_audio(pcm)

    async def send_image(self, jpeg: bytes) -> None:
        if self._active:
            await self._active.send_image(jpeg)

    async def cancel_response(self) -> None:
        if self._active:
            await self._active.cancel_response()

    async def set_mute(self, muted: bool) -> None:
        if self._active:
            await self._active.set_mute(muted)

    async def close(self) -> None:
        self._closed = True
        if self._active:
            await self._active.close()
            self._active = None
