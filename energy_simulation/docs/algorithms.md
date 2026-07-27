# Algorithm Descriptions

## Adaptive authentication policy (Phase E5)

For each packet the policy picks an authentication tier and a transmit/postpone
decision:

1. **Base tier from state-of-charge.** The strongest tier whose SoC threshold
   the current reserve clears: `>= critical_soc -> CRITICAL`, ... else MINIMAL.
2. **Harvest boost.** If instantaneous harvested power `>= harvest_boost_w`,
   promote one tier (funded by incoming energy).
3. **Priority floor.** Clamp *up* to the minimum tier guaranteed for the
   packet's priority, so high-priority traffic is never under-authenticated.
4. **Postpone.** Below `postpone_soc`, defer non-critical / non-high traffic to
   protect the node from brown-out.

This is a full controller on its own and serves as the baseline the optimizer
is compared against.

## Lyapunov drift-plus-penalty optimizer (Phase E6)

Maintain a virtual energy-deficit queue

    Q(t+1) = max(0, Q(t) + queue_weight * (energy_target_soc - soc(t)))

The backlog grows as stored energy falls below the target reserve. Each
scheduling opportunity, choose the control action `a` (which tier, transmit or
not) minimizing the drift-plus-penalty bound

    Q(t) * energy_cost(a) - V * security_value(a)

- Minimizing `Q * energy_cost` keeps stored energy stable (avoids depletion,
  maximizes lifetime).
- Maximizing `V * security_value` maximizes authentication quality (minimizes
  authentication failures).
- `V` trades the two: large `V` favors security, small `V` favors survival.

Because the energy term is scaled by the backlog `Q`, the optimizer
automatically backs off authentication strength exactly when the reserve is
low -- the adaptive behavior the paper claims. Critical/high packets are forced
out regardless of backlog.

Reported metrics: Lyapunov drift `0.5*Q^2`, queue backlog, the chosen control,
and the running average energy reserve.

### Pluggable strategies

All strategies implement `OptimizationStrategy` (`update_queue` + `decide`):
`LyapunovStrategy` (above), `GreedyStrategy` (always strongest allowed tier),
and `ThresholdStrategy` (transmit above a fixed SoC). Add a new one by
implementing the interface and registering it in `create_optimizer`; the
simulator needs no change. `energysim compare` runs all three head-to-head.
