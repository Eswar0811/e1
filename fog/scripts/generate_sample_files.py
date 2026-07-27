#!/usr/bin/env python3
"""Example: generate small binary/JSON/CSV sample files under fog/data/samples/
so BinaryFilePacketSource / JsonPacketSource / CsvPacketSource have something
to read without needing the simulator or hardware.

    python -m fog.scripts.generate_sample_files
"""

from __future__ import annotations

import time
from pathlib import Path

from fog.auth.crypto import compute_tag
from fog.config.loader import load_full_config
from fog.io.binary_file_source import write_binary_frames
from fog.io.csv_source import write_csv_rows
from fog.io.json_source import write_json_lines
from fog.protocol.enums import AuthLevel, PacketType
from fog.protocol.packet import Packet

OUT_DIR = Path("fog/data/samples")


def _build_packets(node_id: int, key_hex: str, count: int = 5) -> list[Packet]:
    key = bytes.fromhex(key_hex)
    packets = []
    for i in range(count):
        packet = Packet(
            node_id=node_id,
            packet_type=PacketType.DATA,
            auth_level=AuthLevel.HMAC_SHA256,
            timestamp=int(time.time()),
            sequence_number=i + 1,
            nonce=(i + 1).to_bytes(8, "big"),
            payload=f"sample-reading-{i}".encode(),
            rssi=-70.0 + i,
            snr=5.0,
        )
        packet.auth_tag = compute_tag(key, packet, 16).ljust(16, b"\x00")
        packet.serialize()
        packets.append(packet)
    return packets


def main() -> None:
    config = load_full_config()
    node_id, key_hex = next(iter(config.auth.simulated_keys.items()))
    packets = _build_packets(node_id, key_hex)

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    write_binary_frames(OUT_DIR / "sample_session.bin", [p.serialize() for p in packets])
    write_json_lines(OUT_DIR / "sample_session.jsonl", [p.toJSON() for p in packets])
    write_csv_rows(OUT_DIR / "sample_session.csv", [p._to_jsonable() for p in packets])

    print(f"wrote {len(packets)} packets to each of:")
    for name in ("sample_session.bin", "sample_session.jsonl", "sample_session.csv"):
        print(f"  {OUT_DIR / name}")
    print("point config.yaml's source.params.path at one of these to try it out")


if __name__ == "__main__":
    main()
