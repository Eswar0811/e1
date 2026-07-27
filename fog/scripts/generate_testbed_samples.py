#!/usr/bin/env python3
"""Generate small, deterministic sample datasets for the Phase C testbed under
``fog/data/samples/testbed/`` — one example of each of the ten packet kinds
(JSON capture + binary + a CSV label sidecar) plus one short example run's
event log, so the testbed's parser/analytics/report paths have something
concrete to validate against without running a full simulation first.

    python -m fog.scripts.generate_testbed_samples

The JSON capture file reuses :meth:`fog.io.base.RawFrame.to_capture_line` —
the exact format :class:`fog.io.replay_source.ReplayPacketSource` reads — so
it can be replayed directly by pointing ``config.yaml``'s ``source.params.path``
at it with ``source.type: replay``.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

from fog.config.loader import load_full_config
from fog.io.base import RawFrame
from fog.io.binary_file_source import write_binary_frames
from fog.protocol.enums import ParserFormat
from fog.testbed.analytics import TestbedAnalytics
from fog.testbed.factory import NodeFactory
from fog.testbed.packet_generator import TestbedPacketGenerator
from fog.testbed.packet_types import GeneratedPacket, PacketKind
from fog.testbed.scenarios import ScenarioRunner

OUT_DIR = Path("fog/data/samples/testbed")


def _generate_one_of_each_kind(seed: int = 20260101) -> list[tuple[PacketKind, GeneratedPacket]]:
    config = load_full_config()
    rng = random.Random(seed)
    node_factory = NodeFactory(config.testbed, hmac_digest_size=config.auth.hmac_digest_size)
    nodes = node_factory.build_nodes(rng, node_count=1)
    node = nodes[0]
    generator = TestbedPacketGenerator(
        config.testbed.packet_mix,
        rng,
        hmac_digest_size=config.auth.hmac_digest_size,
        payload_size_min=config.simulation.payload_size_min,
        payload_size_max=config.simulation.payload_size_max,
    )

    # A couple of "normal" frames first so replay/duplicate have real history to draw from.
    samples = []
    for _ in range(3):
        generator.generate(node, kind=PacketKind.NORMAL)
    for kind in PacketKind:
        generated = generator.generate(node, kind=kind)
        samples.append((kind, generated))
    return samples


def _write_packet_kind_samples() -> None:
    samples = _generate_one_of_each_kind()

    capture_lines = []
    for index, (kind, generated) in enumerate(samples):
        frame = RawFrame(
            data=generated.raw,
            format_hint=ParserFormat.BINARY,
            source_meta={
                "node_id": generated.node_id,
                "packet_kind": kind.value,
                "ground_truth_attack": generated.ground_truth_attack,
            },
        )
        capture_lines.append(frame.to_capture_line(relative_t=index * 0.5))

    (OUT_DIR / "packet_kinds_capture.jsonl").write_text("\n".join(capture_lines) + "\n", encoding="utf-8")
    write_binary_frames(OUT_DIR / "packet_kinds.bin", [generated.raw for _, generated in samples])

    with (OUT_DIR / "packet_kinds_labels.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["index", "packet_kind", "ground_truth_attack", "parseable", "size_bytes"]
        )
        writer.writeheader()
        for index, (kind, generated) in enumerate(samples):
            writer.writerow(
                {
                    "index": index,
                    "packet_kind": kind.value,
                    "ground_truth_attack": generated.ground_truth_attack or "",
                    "parseable": generated.parseable,
                    "size_bytes": len(generated.raw),
                }
            )


def _write_example_run_events() -> None:
    config = load_full_config()
    result = ScenarioRunner(config).run("replay_attack", node_count=3, duration_s=20.0, seed=7, formats=[])

    # Re-fetch straight from the repository so this sample doesn't depend on report file paths.
    from fog.database.testbed_repository import TestbedRepository

    repo = TestbedRepository(config.testbed)
    repo.connect()
    events = repo.fetch_events(result.run_id)
    repo.close()
    analytics = TestbedAnalytics(events)
    analytics.dataframe.to_csv(OUT_DIR / "example_replay_attack_events.csv", index=False)
    analytics.node_activity().to_csv(OUT_DIR / "example_replay_attack_node_activity.csv", index=False)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _write_packet_kind_samples()
    _write_example_run_events()

    print(f"wrote testbed sample datasets to {OUT_DIR}:")
    for path in sorted(OUT_DIR.glob("*")):
        print(f"  {path}")
    print("replay the JSON capture with source.type=replay, source.params.path=<packet_kinds_capture.jsonl>")


if __name__ == "__main__":
    main()
