# Architecture

## Pipeline

```
receive -> parse -> authenticate -> replay-check -> statistics ->
database -> ack -> logging -> (optional) dashboard/callback hook
```

This sequence lives in exactly one place: `fog.core.processor.PacketProcessor.process_frame`.
Nothing above the transport layer re-implements it — the CLI, tests, and the
dashboard all drive the same `PacketProcessor` instance.

## Wire format (`fog.protocol.packet.Packet`)

Big-endian binary layout:

```
+----------+----------------------------------------------------+
| bytes    | field                                              |
+----------+----------------------------------------------------+
| 1        | version                                            |
| 2        | node_id                                            |
| 1        | packet_type                                        |
| 1        | auth_level                                         |
| 4        | timestamp (unix epoch seconds)                     |
| 4        | sequence_number                                    |
| 8        | nonce                                              |
| 2        | rssi (dBm * 10, signed)                            |
| 2        | snr  (dB  * 10, signed)                            |
| 2        | payload_length                                     |
| N        | payload                                            |
| 16       | auth_tag                                           |
| 2        | crc16 (CRC-16/CCITT-FALSE, over every byte above)  |
+----------+----------------------------------------------------+
```

RSSI/SNR are excluded from the HMAC-signed region (`Packet.signing_bytes()`)
because they're measured by the *receiving* radio, not produced by the
sender — a real node cannot sign a value it doesn't know yet. The CRC covers
everything, including the auth tag, so tag tampering is also caught at the
parser stage before authentication even runs.

The same `Packet` object serializes to binary, JSON (`toJSON`/`fromJSON`),
and CSV (`fog.protocol.packet.CSV_FIELDS`) — see `fog/parser/` for the
corresponding decoders and `fog/io/` for the sources that produce each form.

## Moving from simulation to real hardware

1. Flip `fog/config/config.yaml`'s `source.type` to `serial` and set
   `source.params.port` / `baudrate` / `timeout_s`.
2. If firmware provisions its own keys, flip `fog/config/authentication.yaml`'s
   `key_provider` to `firmware` and point `firmware_key_store_path` at the
   JSON file the key-exchange flow writes (`{"<node_id>": "<hex key>"}` —
   identical shape to `simulated_keys`).
3. Nothing else changes. `fog.io.factory.create_packet_source` is the only
   place that branches on source type; `fog.auth.keystore.build_key_store` is
   the only place that branches on key provider. Every other module
   (`parser`, `auth.engine`, `replay`, `core.processor`, `database`,
   `analytics`, `dashboard`) only ever sees `RawFrame` / `Packet` / `KeyStore`
   objects and has no idea whether the data behind them is simulated or real.

## The Phase C multi-node testbed (`fog.testbed`)

A second, separate simulation layer sits alongside everything above:
`fog.testbed` emulates a *network* of independently scheduled nodes plus a
lossy/jittery channel, driven by a virtual-clock discrete-event engine, and
still funnels every delivered frame through the exact same
`PacketProcessor.process_frame` described in "Pipeline" above — no
authentication or replay logic is duplicated. It has its own persistence
(`scenario_runs` / `testbed_events`, separate from `packets`), its own
analytics, and its own auto-generated report bundle (CSV/Markdown/LaTeX/
PNG/Excel/PDF) per run. See `fog/testbed/README.md` for the module map and
`fog/docs/simulation_guide.md` for the ten scenarios, the virtual-time
tradeoff, and how to extend it.

## Detection-accuracy evaluation

The simulator (`fog.simulator.traffic_generator.TrafficGenerator`) labels
every frame it emits with a `ground_truth_attack` (`None`, `"replay"`,
`"bad_crc"`, `"bad_key"`, or `"stale_timestamp"`) carried out-of-band in
`RawFrame.source_meta` — never on the wire, since the fog node must detect
attacks without being told. `fog.core.processor.PacketProcessor` copies that
label into `Packet.metadata.ground_truth_attack` purely for later analysis,
and `fog.analytics.statistics.StatisticsEngine.detection_metrics()` turns it
into precision/recall/F1/accuracy against the pipeline's actual
accept/reject decisions — useful for reporting EH-CLAP's defense
effectiveness without needing hardware in the loop.
