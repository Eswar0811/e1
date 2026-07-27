# energy_simulation/authentication (Phase E5)

The adaptive authentication policy. Given the node's energy state and a
packet, it selects an authentication tier (CRITICAL..MINIMAL) and decides
transmit/postpone/sleep.

- `policy.py` -- `AdaptiveAuthPolicy`:
  - base tier from state-of-charge thresholds (`critical_soc` .. `low_soc`);
  - nudged one tier *stronger* when harvesting is strong;
  - clamped *up* to a per-priority floor (high-priority traffic is never
    under-authenticated);
  - non-critical traffic postponed below `postpone_soc`.
  - Tier helpers: `stronger`, `weaker`, `strongest`.

This is a complete controller on its own; the Lyapunov optimizer (E6) is the
comparison/override layer on top.

## Example

```python
from energy_simulation.config.schema import AuthPolicyConfig
from energy_simulation.authentication.policy import AdaptiveAuthPolicy
from energy_simulation.core.models import PacketPriority
p = AdaptiveAuthPolicy(AuthPolicyConfig())
print(p.decide(soc=0.7, harvest_power_w=0.0, priority=PacketPriority.NORMAL).auth_level)
```
