# API Documentation

Full API reference is generated from docstrings via Sphinx
(`autodoc` + `napoleon`, Google-style docstrings) — see
[`developer_guide.md`](developer_guide.md#building-the-sphinx-api-docs) for
the build command. This page is a map of what's where; the generated HTML
is the authoritative per-class/per-method reference.

## Module index

| Package | Key public API | Reference |
|---|---|---|
| `fog.protocol` | `Packet`, `PacketType`, `AuthLevel`, `AuthResult`, `AckGenerator`, `crc16_ccitt` | [`fog/protocol/README.md`](../protocol/README.md) |
| `fog.config` | `load_full_config`, `FogConfig`, every `*Config` pydantic model | [`fog/config/README.md`](../config/README.md), [`configuration_guide.md`](configuration_guide.md) |
| `fog.io` | `PacketSource` (ABC), `RawFrame`, `create_packet_source`, six concrete sources | [`fog/io/README.md`](../io/README.md) |
| `fog.parser` | `PacketParser`, `ParseResult`, format auto-detection | [`fog/parser/README.md`](../parser/README.md) |
| `fog.auth` | `AuthEngine`, `AuthDecision`, `KeyStore`, `KeyProvider` (ABC) | [`fog/auth/README.md`](../auth/README.md) |
| `fog.replay` | `ReplayProtector`, `SlidingWindow`, `NonceCache`, `SequenceCache` | [`fog/replay/README.md`](../replay/README.md) |
| `fog.simulator` | `TrafficGenerator`, `SimulatedNode`, `GeneratedFrame` | [`fog/simulator/README.md`](../simulator/README.md) |
| `fog.core` | `PacketProcessor`, `ProcessingOutcome`, `build_stack`, `FogStack` | [`fog/core/README.md`](../core/README.md) |
| `fog.database` | `PacketRepository`, `PacketRecord`, `export_csv`/`export_json` | [`fog/database/README.md`](../database/README.md) |
| `fog.database.testbed_repository` | `TestbedRepository`, `ScenarioRunRecord`, `TestbedEventRecord` | this page |
| `fog.database.migrations` | `apply_migrations`, `discover_migrations` | this page |
| `fog.logger` | `configure_logging`, `get_logger` | [`fog/logger/README.md`](../logger/README.md) |
| `fog.analytics` | `StatisticsEngine`, `DetectionMetrics` | [`fog/analytics/README.md`](../analytics/README.md) |
| `fog.visualization` | Six `plot_*` chart functions, `save_all` | [`fog/visualization/README.md`](../visualization/README.md) |
| `fog.testbed` | `VirtualNode`, `PacketKind`, `TestbedPacketGenerator`, `ChannelModel`, `SimulationEngine`, `Scenario`, `ScenarioRunner`, `TestbedAnalytics`, `ReportGenerator` | [`fog/testbed/README.md`](../testbed/README.md), [`simulation_guide.md`](simulation_guide.md) |
| `fog.dashboard` | `main()` — Streamlit entrypoint | [`fog/dashboard/README.md`](../dashboard/README.md) |
| `fog.app` | `app` — the Typer CLI object | [`fog/app/README.md`](../app/README.md), [`user_guide.md`](user_guide.md) |

## Docstring conventions

Every public class and function has at minimum a one-line summary; anything
non-obvious (a hidden constraint, an intentional simplification, a subtle
invariant) gets a longer Google-style docstring with an `Args`/`Returns`
section where the parameter meaning isn't already clear from its type and
name. `autodoc` renders these directly — there is no separate hand-maintained
API doc to keep in sync.
