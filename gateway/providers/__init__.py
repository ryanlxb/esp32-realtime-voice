from .base import RealtimeProvider
from .mock import MockProvider


def create_provider(cfg, emit, stack=None) -> RealtimeProvider:
    if cfg.provider == "mock":
        return MockProvider(cfg, emit)
    if cfg.provider == "local":
        from .local import LocalProvider
        return LocalProvider(cfg, emit, stack)
    if cfg.provider == "doubao":
        from .doubao import DoubaoProvider
        return DoubaoProvider(cfg, emit)
    if cfg.provider == "qwen":
        from .qwen import QwenProvider
        return QwenProvider(cfg, emit)
    raise ValueError(f"unknown provider {cfg.provider}")


__all__ = ["RealtimeProvider", "MockProvider", "create_provider"]
