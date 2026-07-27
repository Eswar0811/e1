"""One-off capture: read node3's live ECDH benchmark serial output and save
it straight to experiment2/results/node3_ecdh.csv (no manual copy/paste).

Usage:
    .venv/bin/python experiment2/scripts/capture_node3_ecdh.py <port>

Example:
    .venv/bin/python experiment2/scripts/capture_node3_ecdh.py /dev/cu.usbserial-0001

Reset/power-cycle the board right before (or just after) starting this
script so the "===== EXPERIMENT 2 PRIMITIVE BENCHMARK STARTED =====" banner
and the full 1000-iteration run are captured from the top. The script exits
on its own once the "========== SUMMARY ==========" line appears.
"""

from __future__ import annotations

import sys
from pathlib import Path

import serial

OUTPUT_PATH = Path(__file__).resolve().parent.parent / "results" / "node3_ecdh.csv"
BAUDRATE = 115200
TIMEOUT_S = 10


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <serial-port>", file=sys.stderr)
        return 2
    port = sys.argv[1]

    print(f"Opening {port} @ {BAUDRATE} baud...")
    try:
        ser = serial.Serial(port=port, baudrate=BAUDRATE, timeout=TIMEOUT_S)
    except serial.SerialException as exc:
        print(f"failed to open {port}: {exc}", file=sys.stderr)
        return 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    csv_rows = 0
    saw_banner = False
    saw_summary = False

    with ser, OUTPUT_PATH.open("w", encoding="utf-8", newline="\n") as out:
        print("Waiting for firmware output (reset the board now if you haven't)...")
        while True:
            raw = ser.readline()
            if not raw:
                print("timed out waiting for more serial data.", file=sys.stderr)
                break
            line = raw.decode("utf-8", errors="ignore").rstrip("\r\n")
            if not line:
                continue

            print(line)
            out.write(line + "\n")
            out.flush()

            if "EXPERIMENT 2 PRIMITIVE BENCHMARK STARTED" in line:
                saw_banner = True
            if line.startswith("CSV,") and line[4].isdigit():
                csv_rows += 1
            if "========== SUMMARY ==========" in line:
                saw_summary = True
                break

    print()
    print(f"Saved to {OUTPUT_PATH}")
    print(f"Banner seen: {saw_banner} | CSV data rows: {csv_rows} | Summary seen: {saw_summary}")
    if not saw_banner:
        print("WARNING: never saw the startup banner -- capture may be mid-run. Reset the board and re-run.", file=sys.stderr)
    if csv_rows < 100:
        print(f"WARNING: only {csv_rows} CSV rows captured, expected ~1000.", file=sys.stderr)
    return 0 if saw_summary else 1


if __name__ == "__main__":
    raise SystemExit(main())
