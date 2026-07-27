#!/usr/bin/env python3
"""Example: capture a simulated session to a file that ReplayPacketSource can
replay later with the original timing preserved.

    python -m fog.scripts.capture_session [duration_seconds] [out_path]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from fog.config.loader import load_full_config
from fog.io.simulation_source import SimulationPacketSource


def main() -> None:
    duration_s = float(sys.argv[1]) if len(sys.argv) > 1 else 10.0
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("fog/data/samples/captured_session.jsonl")

    config = load_full_config()
    config.simulation.duration_s = duration_s

    source = SimulationPacketSource(config.simulation, config.auth)
    source.connect()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    count = 0
    with out_path.open("w", encoding="utf-8") as fh:
        while True:
            frame = source.receive()
            if frame is None:
                break
            fh.write(frame.to_capture_line(time.time() - start) + "\n")
            count += 1
    source.disconnect()

    print(f"captured {count} frames to {out_path}")
    print(f"replay it via config.yaml: source.type=replay, source.params.path={out_path}")


if __name__ == "__main__":
    main()
