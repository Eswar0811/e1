#!/usr/bin/env python3
"""Example: drive the pipeline programmatically (no CLI/Typer involved).

python -m fog.scripts.run_simulation [duration_seconds]
"""

from __future__ import annotations

import sys

from fog.config.loader import load_full_config
from fog.config.schema import SourceType
from fog.core.bootstrap import build_stack


def main() -> None:
    duration_s = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0

    config = load_full_config()
    config.app.source.type = SourceType.SIMULATION
    config.simulation.duration_s = duration_s

    stack = build_stack(config)
    try:
        processed = stack.processor.run(stack.source)
    finally:
        stack.close()

    print(f"processed {processed} packets into {config.database.path}")
    print("run `python -m fog.app.cli stats` or `... plots` to inspect the results")


if __name__ == "__main__":
    main()
