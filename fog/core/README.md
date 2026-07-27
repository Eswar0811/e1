# fog/core

Orchestration — where every other layer gets wired together. No pipeline
logic is duplicated anywhere else.

- `processor.py` — `PacketProcessor.process_frame(frame) -> ProcessingOutcome`
  runs: parse -> authenticate -> replay-check -> database insert -> ACK
  generation -> structured logging -> optional `on_event` callback (used by
  the dashboard/tests to observe every outcome live). `.run(source)` drains
  a `PacketSource` until it returns `None`.
- `bootstrap.py` — `build_stack(config) -> FogStack`: constructs the key
  store, auth engine, replay protector, database, packet source (via
  `fog.io.factory`), and processor from a single `FogConfig`. This is what
  the CLI, dashboard, and most tests call instead of hand-wiring everything.

## Example

```python
from fog.config.loader import load_full_config
from fog.core import build_stack

stack = build_stack(load_full_config())
processed = stack.processor.run(stack.source, max_packets=100)
stack.close()
```

## Tests

`fog/tests/test_processor.py`
