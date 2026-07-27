# energy_simulation/storage (Phase E2)

Interchangeable energy storage behind one `StorageDevice` interface, so the
node/optimizer are written once and run against either device.

    absorb(energy_j, dt) -> energy actually stored (after losses)
    deliver(energy_j)    -> True if served, False on brown-out
    apply_leakage(dt)    -> self-discharge
    energy_j / soc / voltage_v -> state

- `models.py`
  - `Supercapacitor` -- E = 1/2 C V^2, ESR round-trip loss, leakage current,
    brown-out at `min_voltage_v`.
  - `Battery` -- coulomb-counted, charge/discharge efficiency, per-day
    self-discharge, linear SoC->voltage with cutoff.
  - `create_storage(config)` dispatches on `config.kind`.

Calibrate to measured INA219 capacitance/ESR/leakage (or battery capacity/
efficiency/cutoff) via `battery.yaml` -- no code change.

## Example

```python
from energy_simulation.config.schema import SupercapConfig
from energy_simulation.storage.models import Supercapacitor
cap = Supercapacitor(SupercapConfig(capacitance_f=1.0, initial_voltage_v=2.0))
cap.absorb(0.5, 1.0); print(cap.soc, cap.voltage_v)
```
