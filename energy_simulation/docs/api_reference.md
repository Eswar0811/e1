# API Reference

Public surface per module. Every listed symbol has a full docstring.

## config
- `config.loader`: `load_full_config(path=None) -> EnergyConfig`,
  `load_app_config`, `load_harvesting_config`, ..., `resolve_path(path)`.
- `config.loader.EnergyConfig`: dataclass bundling `app`, `harvesting`,
  `battery`, `authentication`, `simulation`, `plots`.
- `config.schema`: `AppConfig`, `HarvestingConfig`, `BatteryConfig`,
  `AuthenticationConfig`, `SimulationConfig`, `PlotsConfig`, and enums
  `HarvestModel`, `StorageKind`, `AuthLevel`, `OptimizerStrategy`.

## core
- `core.models`: `HarvestSample`, `Packet`, `PacketPriority`, `AuthDecision`,
  `StepRecord`, `NodeResult`, `NodeState`; `utc_timestamp()`.
- `core.math_utils`: `clamp`, `mah_to_joules`, `capacitor_energy_j`,
  `capacitor_voltage_v`, `wilson_score_interval`, `running_mean`.

## harvesting
- `harvesting.models`: `HarvesterModel` (protocol), `ConstantHarvester`,
  `SinusoidalHarvester`, `MeasuredHarvester`, `UserProfileHarvester`,
  `create_harvester(config, rng=None)`.

## storage
- `storage.models`: `StorageDevice` (protocol), `Supercapacitor`, `Battery`,
  `create_storage(config)`.

## node
- `node.consumption`: `ConsumptionModel`, `EnergyLedger`.
- `node.state_machine`: `Node(node_id, config, seed=None)` with
  `step(sample, t_s, dt_s) -> StepRecord`, `finalize() -> NodeResult`.

## scheduler
- `scheduler.scheduler`: `PacketScheduler(node_id, config, rng)` with
  `generate`, `peek`, `pop`, `postpone`, `enqueue`, `depth`, `created_count`.

## authentication
- `authentication.policy`: `AdaptiveAuthPolicy`, `PolicyDecision`,
  `stronger`, `weaker`, `strongest`.

## optimization
- `optimization.lyapunov`: `OptimizationStrategy` (protocol),
  `LyapunovStrategy`, `GreedyStrategy`, `ThresholdStrategy`, `OptimizerState`,
  `ControlDecision`, `create_optimizer(auth)`.

## simulator
- `simulator.engine`: `SimulationEngine(config)` with `run(progress=False) ->
  SimulationResult`; `SimulationResult`.

## experiments
- `experiments.scenarios`: `SCENARIOS`, `Scenario`, `get_scenario(name)`,
  `apply_scenario(name, cfg)`.

## analytics
- `analytics.metrics`: `AnalyticsEngine(result)` with `records_dataframe`,
  `node_metrics`, `node_metrics_dataframe`, `fleet_metrics`;
  `compute_node_metrics(node_result)`, `NodeMetrics`.
- `analytics.export`: `export_csv`, `export_json`, `export_sqlite`,
  `export_dict_json`, `export_simulation(result, out_dir)`.

## visualization
- `visualization.plots`: `plot_*` functions, `save_figure`,
  `save_all_node_plots`, `save_all_fleet_plots`.
- `visualization.palette`: color roles + `apply_chrome`, `categorical`,
  `sequential_blue_cmap`.

## app
- `app.cli`: `app` (Typer); commands `harvest`, `simulate`, `analyze`,
  `report`, `scenario`, `compare`, `show-config`.
