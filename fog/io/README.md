# fog/io

The transport abstraction. Every implementation below extends
`PacketSource` (`base.py`) and produces/consumes `RawFrame`s — nothing
above this layer knows or cares which one is active.

| Source | `source.type` | `params` |
|---|---|---|
| `SimulationPacketSource` | `simulation` | none (uses `simulation.yaml` + `authentication.yaml`) |
| `BinaryFilePacketSource` | `binary_file` | `path` (length-prefixed binary frames), optional `ack_path` |
| `JsonPacketSource` | `json_file` | `path` (JSON Lines, one `Packet.toJSON()` per line) |
| `CsvPacketSource` | `csv_file` | `path` (CSV with header `fog.protocol.packet.CSV_FIELDS`) |
| `SerialPacketSource` | `serial` | `port`, `baudrate`, `timeout_s` — **the only file real hardware touches** |
| `ReplayPacketSource` | `replay` | `path` (session capture, see `RawFrame.to_capture_line`), `speed_factor`, `loop` |

`factory.create_packet_source(source_config, ...)` is the single choke point
that switches on `SourceType` — see `fog/config/config.yaml`'s `source:` block.

`BinaryFilePacketSource` vs `ReplayPacketSource`: the former just streams
frames from a file as fast as they're read (good for batch/regression
testing); the latter reproduces the *original inter-arrival timing* of a
captured session, useful for re-running a specific past scenario (including
when an attack happened) realistically.

## Example

```python
from fog.config.loader import load_full_config
from fog.io.factory import create_packet_source

cfg = load_full_config()
source = create_packet_source(
    cfg.app.source, simulation_config=cfg.simulation, auth_config=cfg.auth
)
with source:                     # connect()/disconnect() via context manager
    for _ in range(5):
        frame = source.receive()
        if frame is None:
            break
        print(frame.format_hint, len(frame.data) if isinstance(frame.data, bytes) else frame.data[:40])
```

## Tests

`fog/tests/test_sources.py`
