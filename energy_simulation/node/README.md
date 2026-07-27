# energy_simulation/node (Phases E3 + E4)

The node itself: what it costs to operate and how it lives.

- `consumption.py` (E3) -- `ConsumptionModel`: per-operation energy costs
  (MCU active/sleep/idle, LoRa TX/RX, SRAM-PUF, ASCON auth, sensor, boot) with
  a cumulative `EnergyLedger` per category. Every number is calibratable to
  measured INA219 data via `simulation.yaml`.
- `state_machine.py` (E4) -- `Node`: owns a storage device, consumption model,
  scheduler, and optimizer, and advances one timestep at a time through the
  lifecycle:

      BOOT -> INITIALIZE -> IDLE -> HARVEST -> SENSE -> AUTHENTICATE
           -> TRANSMIT -> SLEEP -> WAKE -> ... -> SHUTDOWN (brown-out) -> BOOT

  Transitions depend on available energy (SoC vs brown-out/recover), the
  duty-cycle schedule, the authentication policy/optimizer, and harvested
  energy. Deterministic given its RNG. Emits one `StepRecord` per step.

## Example

```python
from energy_simulation.config.loader import load_full_config
from energy_simulation.node.state_machine import Node
from energy_simulation.harvesting.models import create_harvester
import numpy as np

cfg = load_full_config()
node = Node(0, cfg, seed=1)
h = create_harvester(cfg.harvesting, np.random.default_rng(1))
rec = node.step(h.sample(0.0, 1.0), 0.0, 1.0)
print(rec.state, rec.soc)
```
