# Flow Diagrams

## Processing pipeline

```
Solar Irradiance
      v
Energy Harvester  (harvesting.models: irradiance -> power/energy)
      v
Power Management + Storage  (storage.models: absorb/deliver/leakage)
      v
Available Energy  (soc, voltage)
      v
Adaptive Auth Policy  (authentication.policy: tier selection)
      v
Packet Scheduler  (scheduler.scheduler: priority queue)
      v
Node State Machine  (node.state_machine: lifecycle)
      v
Energy Consumption  (node.consumption: per-op accounting)
      v
Lyapunov Optimizer  (optimization.lyapunov: drift+penalty)
      v
Statistics Engine  (analytics.metrics: KPIs)
      v
Visualization  (visualization.plots: figures)
```

## Node state machine (Phase E4)

```
        +-------------------------------------------------+
        v                                                 |
BOOT -> INITIALIZE -> IDLE -> HARVEST -> SENSE -> AUTHENTICATE -> TRANSMIT
                                 ^                                   |
                                 |                                   v
                               WAKE <---------------------------- SLEEP
        ^                                                           |
        |                          soc <= brownout_soc             |
        +------------------ SHUTDOWN <------------------------------+
             soc >= recover_soc
```

Transitions depend on: available energy (SoC vs brown-out/recover), the
duty-cycle schedule (`sense_interval_s`), the authentication policy/optimizer,
and harvested energy.

## Per-packet decision flow

```
packet at head of queue
      v
optimizer.decide(soc, harvest, priority, is_critical)
      |
      +-- transmit? --no--> postpone (stays queued, postpone_count++) --> break
      |
     yes
      v
draw authenticate_j(tier) from storage --fail--> brown-out --> leave queued
      v (ok)
draw transmit_j() from storage --fail--> leave queued
      v (ok)
mark delivered, pop from queue, record StepRecord
```
