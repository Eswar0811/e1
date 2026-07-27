# energy_simulation/harvesting (Phase E1)

Configurable solar energy harvesting. Every model implements the
`HarvesterModel` interface and turns an *irradiance profile* (W/m^2 vs time)
into harvested power/energy through one shared panel model:

    P_elec(t) = irradiance(t) * panel_area * efficiency(T_cell)
    efficiency(T) = eta_nominal * (1 + temp_coeff * (T_cell - T_ref))

Only `irradiance(t)` differs between models, so swapping a synthetic day/night
curve for a measured CSV changes nothing downstream.

- `models.py`
  - `ConstantHarvester` -- fixed irradiance (indoor/bench).
  - `SinusoidalHarvester` -- half-sine day / zero night, repeats every 24 h.
  - `MeasuredHarvester` -- interpolates a `time_s,irradiance_w_m2` CSV. **This
    is the hardware drop-in point.**
  - `UserProfileHarvester` -- interpolates user-defined breakpoints.
  - Cloud attenuation and seeded weather noise are applied by the shared base.
  - `create_harvester(config, rng)` factory dispatches on `config.model`.

## Example

```python
import numpy as np
from energy_simulation.config.schema import HarvestingConfig
from energy_simulation.harvesting.models import create_harvester

cfg = HarvestingConfig(model="sinusoidal", peak_irradiance_w_m2=1000.0)
h = create_harvester(cfg, np.random.default_rng(0))
print(h.sample(t_s=12*3600, dt_s=1.0).power_w)   # solar-noon power
```
