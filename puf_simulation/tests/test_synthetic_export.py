from __future__ import annotations

from pathlib import Path

from puf_simulation.synthetic import export as syn_export


def test_export_formats_roundtrip(generator, tmp_path: Path):
    images = generator.generate_boots(4)

    npy_path = syn_export.export_numpy(images, tmp_path / "boots.npy")
    reloaded = syn_export.load_numpy(npy_path, images[0].memory_size_bytes, images[0].seed)
    assert len(reloaded) == 4
    assert (reloaded[0].bits == images[0].bits).all()

    csv_path = syn_export.export_csv(images, tmp_path / "boots.csv")
    assert csv_path.exists() and csv_path.stat().st_size > 0

    json_path = syn_export.export_json(images, tmp_path / "boots.json")
    assert json_path.exists() and json_path.stat().st_size > 0

    bin_path = syn_export.export_binary(images, tmp_path / "boots.bin")
    expected_bytes = images[0].memory_size_bytes * len(images)
    assert bin_path.stat().st_size == expected_bytes
