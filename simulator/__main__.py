"""CLI: python -m simulator --gateway http://127.0.0.1:8000 --input q.wav --out r.wav"""
import argparse
import asyncio
import json
import logging
from pathlib import Path

from .device import SimDevice


def main() -> None:
    p = argparse.ArgumentParser(description="PC xiaozhi device simulator")
    p.add_argument("--gateway", default="http://127.0.0.1:8000")
    p.add_argument("--input", required=True, help="16kHz mono WAV question")
    p.add_argument("--out", required=True, help="output 24kHz mono WAV")
    p.add_argument("--mode", default="realtime", choices=["realtime", "auto", "manual"])
    p.add_argument("--barge-in-at", type=float, default=None,
                   help="seconds after playback start to interrupt")
    p.add_argument("--barge-input", default=None, help="16kHz mono WAV second question")
    p.add_argument("--fast", action="store_true", help="accelerated pacing for tests")
    p.add_argument("--timeout", type=float, default=30.0)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    dev = SimDevice(args.gateway, Path(args.input), Path(args.out),
                    mode=args.mode, barge_in_at=args.barge_in_at,
                    barge_input_wav=Path(args.barge_input) if args.barge_input else None,
                    fast=args.fast, timeout=args.timeout)
    stats = asyncio.run(dev.run())
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
