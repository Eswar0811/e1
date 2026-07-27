# energy_simulation/scheduler

The packet queue and traffic generator that feeds the node.

- `scheduler.py` -- `PacketScheduler`: generates packets at sense events
  (Poisson mean + optional bursts), draws priorities from the configured mix,
  and serves the highest-priority, oldest packet via `peek()`. `postpone()`
  keeps a deferred packet queued (incrementing its `postpone_count` so latency
  is measurable); `pop()` removes a delivered one.

The scheduler holds only the queue -- the authentication tier and transmit
decision come from the policy/optimizer.

## Example

```python
import numpy as np
from energy_simulation.config.schema import TrafficConfig
from energy_simulation.scheduler.scheduler import PacketScheduler
s = PacketScheduler(0, TrafficConfig(packets_per_sense=3.0), np.random.default_rng(1))
s.generate(0.0); print(len(s), s.peek().priority)
```
