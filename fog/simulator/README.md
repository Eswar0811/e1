# fog/simulator

Hardware-free traffic generation — the reason this whole system runs before
any board exists.

- `node.py` — `SimulatedNode`: per-node HMAC key, sequence counter, a random
  walk over RSSI/SNR, and a simple energy model (harvest vs. transmit cost)
- `traffic_generator.py` — `TrafficGenerator.generate() -> GeneratedFrame`:
  produces a properly signed, valid wire frame most of the time, and —
  according to `simulation.yaml`'s `attack_probability` and per-attack
  ratios — occasionally injects one of:
  - `replay` — resends a byte-identical previously-sent frame
  - `bad_crc` — flips bits in the trailing CRC bytes after normal serialization
  - `bad_key` — signs with a random key instead of the node's real one
  - `stale_timestamp` — backdates the timestamp past the configured drift limit

  Every generated frame carries a `ground_truth_attack` label **out-of-band**
  (never on the wire — see `fog/docs/architecture.md`), letting
  `fog.analytics.statistics.StatisticsEngine.detection_metrics()` score the
  pipeline's actual detection accuracy.

`TrafficGenerator` is fully deterministic given `simulation.yaml`'s `seed` —
every byte, including nonces and payloads, is drawn from the seeded RNG (not
`os.urandom`), so a fixed seed reproduces a byte-identical session. This
matters for repeatable experiments.

## Example

```python
from fog.simulator import TrafficGenerator

gen = TrafficGenerator(sim_config, auth_config)
frame = gen.generate()
print(frame.node_id, frame.ground_truth_attack, len(frame.raw))
```

## Tests

`fog/tests/test_simulator.py`
