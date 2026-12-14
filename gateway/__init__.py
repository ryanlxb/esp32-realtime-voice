"""Lightweight Realtime Gateway for xiaozhi-esp32 devices.

Implements the v1.2.1 solution doc:
  §4.1 XiaoZhi compatibility layer (OTA/Activation bootstrap + WS hello + binary framing)
  §4.2 bidirectional audio transcode (Opus 16k uplink <-> PCM providers <-> Opus 24k downlink)
  §4.3 four-dimension device state machine / full-duplex path
  §4.4 normalized provider events
  §4.9 usage metering (per-modality cost formula + daily budget)
"""

__version__ = "0.1.0-poc"
