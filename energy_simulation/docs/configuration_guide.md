# Configuration Guide

All parameters live in six YAML files under `config/`, each validated by a
strict pydantic model (unknown keys are rejected). Override immutably with
`model_copy(update={...})` or by editing the YAML.

## config.yaml (`AppConfig`)
`project_name`, `seed`, `output_dir`, `reports_dir`, and the paths to the
other five files.

## harvesting.yaml (`HarvestingConfig`, Phase E1)
- `model`: `constant` | `sinusoidal` | `measured` | `user_profile`
- `panel_area_m2`, `panel_efficiency`, `temperature_coefficient`,
  `reference_temperature_c`, `cell_temperature_c`
- `constant_irradiance_w_m2` (constant model)
- `peak_irradiance_w_m2`, `day_length_hours`, `sunrise_hour` (sinusoidal)
- `irradiance_csv_path` (measured), `user_profile` (user_profile)
- `cloud: {enabled, attenuation, coverage}`
- `weather_noise: {enabled, sigma, floor}`

## battery.yaml (`BatteryConfig`, Phase E2)
- `kind`: `supercapacitor` | `battery`
- `supercapacitor: {capacitance_f, esr_ohm, leakage_current_a, max_voltage_v,
  min_voltage_v, initial_voltage_v}`
- `battery: {capacity_mah, nominal_voltage_v, charge_efficiency,
  discharge_efficiency, self_discharge_per_day, cutoff_voltage_v, initial_soc}`

## authentication.yaml (`AuthenticationConfig`, Phases E5/E6)
- `levels`: per-tier `{energy_j, ascon_rounds, security_weight}` for
  critical/high/normal/low/minimal
- `policy`: SoC thresholds `critical_soc >= high_soc >= normal_soc >= low_soc`,
  `postpone_soc`, `harvest_boost_w`, `priority_floor`
- `optimizer`: `strategy` (`lyapunov`|`greedy`|`threshold`), `v_parameter`,
  `energy_target_soc`, `queue_weight`, `threshold_transmit_soc`

## simulation.yaml (`SimulationConfig`, Phases E3/E4/E7)
- `operations`: `mcu_active_w`, `mcu_sleep_w`, `idle_w`, `lora_tx_j`,
  `lora_rx_j`, `sram_puf_j`, `sensor_sample_j`, `sense_duration_s`,
  `authenticate_includes_puf`
- `node`: `sense_interval_s`, `min_sleep_s`, `max_sleep_s`, `boot_energy_j`,
  `brownout_soc`, `recover_soc`
- `traffic`: `packets_per_sense`, `priority_mix`, `burst_probability`, `burst_size`
- `energy_denial`: `enabled`, `start_s`, `duration_s`, `forced_rx_per_s`
- `num_nodes`, `duration_s`, `timestep_s`, `seed`

## plots.yaml (`PlotsConfig`, Phase E10)
- `dpi` (>=300 enforced), `formats` (subset of png/svg/pdf), `style`,
  `figure_width_in`, `figure_height_in`

## Calibration to hardware
The measured-data entry points are `harvesting.irradiance_csv_path`, the
`battery` parameters, and the `operations` energy costs. Replace those three
with measured values -- nothing else changes.
