# puf_simulation/datasets

Default output directory (`config.yaml`'s `output_dir`) for generated
artifacts: synthetic SRAM captures (`pufsim generate`) and per-device
enrollment/helper-data exports (`pufsim enroll`), one subdirectory per
device seed (`seed-<N>/`).

Nothing in this directory is version-controlled input to the framework --
it is entirely regenerable from a config + seed. See
`puf_simulation/synthetic/README.md` and `puf_simulation/helper_data/README.md`
for the file formats written here.
