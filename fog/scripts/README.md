# fog/scripts

Standalone example scripts — no Typer/CLI framework involved, so you can see
the library used programmatically.

- `run_simulation.py` — the shortest possible "drive the pipeline" example
- `capture_session.py` — records a simulated session to a file
  `ReplayPacketSource` can play back later, with original timing preserved
- `generate_sample_files.py` — writes small `.bin`/`.jsonl`/`.csv` sample
  files so `BinaryFilePacketSource`/`JsonPacketSource`/`CsvPacketSource` have
  something to read without the simulator or hardware

## Run

```bash
python -m fog.scripts.run_simulation 15
python -m fog.scripts.capture_session 10 fog/data/samples/captured_session.jsonl
python -m fog.scripts.generate_sample_files
```
