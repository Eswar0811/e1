# energy_simulation documentation (Phase E13)

| Guide | For |
|-------|-----|
| [architecture.md](architecture.md) | How the pipeline stages fit together and why the design isolates the hardware-migration surface |
| [user_guide.md](user_guide.md) | Running simulations, scenarios, and reports from the CLI |
| [developer_guide.md](developer_guide.md) | Extending the framework: new harvesters, storage devices, optimizer strategies, scenarios, plots |
| [configuration_guide.md](configuration_guide.md) | Every YAML file and field |
| [simulation_guide.md](simulation_guide.md) | The simulation loop, time resolution, seeds, and scaling |
| [algorithms.md](algorithms.md) | The adaptive authentication policy and the Lyapunov drift-plus-penalty optimizer |
| [api_reference.md](api_reference.md) | Public classes and functions per module |
| [flow_diagrams.md](flow_diagrams.md) | Pipeline, node state machine, and decision flow diagrams |

Every public class and function carries a docstring; this set is the
narrative layer on top. Start with the [top-level README](../README.md).
