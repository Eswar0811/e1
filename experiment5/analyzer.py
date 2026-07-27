"""Experiment 5 -- RF confidence + SRAM-PUF BER analysis.

:class:`PUFAnalyzer` and :class:`RFAnalyzer` are the only places this
package touches ``experiment1``/``experiment3`` -- both call the real
enrollment/reconstruction/BER machinery and the real trained CNN,
respectively. Nothing here reimplements bit-error-rate math or a forward
pass; only the *inputs* (which voltage a capture was taken at, how much
noise to inject into a spectrogram to emulate a weaker analog front-end
under-voltage) are Experiment-5-specific.

:func:`run_analysis` is the top-level orchestration: build per-voltage
:class:`~experiment5.models.EnrichedRecord` rows, derive thresholds
(:mod:`experiment5.thresholds`), assign the final authentication mode, and
return the long-format measurements table + the per-voltage summary table.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experiment5.config import Experiment5Config, resolve_path
from experiment5.models import (
    EnrichedRecord,
    PUFMeasurement,
    RFMeasurement,
    ThresholdSet,
    VoltageCaptureRecord,
    VoltageSummary,
)
from experiment5.statistics import describe
from experiment5.thresholds import ThresholdEngine, VoltageDecisionEngine

logger = logging.getLogger(__name__)

_SIMULATED_ENROLLMENT_CAPTURES = 20


class PUFAnalyzerError(RuntimeError):
    """Raised for PUF-reference setup / measurement failures."""


class PUFAnalyzer:
    """Computes SRAM-PUF BER + key-match for a fresh capture at a given
    voltage, entirely via ``experiment1``'s real enrollment/reconstruction
    engines -- never a reimplementation of BER or the fuzzy extractor.

    Two modes, matching ``config.puf.reference_source``:

    * ``"simulate"``: enrolls a fresh reference via
      ``experiment1.capture.SimulatedSRAMSource`` +
      ``experiment1.enrollment.EnrollmentEngine`` (hardware-free), then
      generates voltage-parameterized fresh captures with the *same*
      underlying ``puf_simulation.synthetic.generator.SRAMGenerator``
      (same seed formula ``experiment1.capture.SimulatedSRAMSource`` uses,
      so it is physically the same simulated chip) -- ``generate_boot``'s
      own voltage-dependent flip-probability model is what produces the
      BER-vs-voltage trend, not anything invented here.
    * ``"experiment1"``: loads an already-enrolled reference + helper data
      from ``experiment1/results/<board>/``, and reconstructs against
      real per-voltage capture sets an operator has collected with
      ``ehclap-puf capture --board <board>_<voltage_label>`` (one
      "board" per bench-supply voltage, reusing
      ``experiment1.analysis.load_board_captures`` as-is).
    """

    def __init__(self, config: Experiment5Config) -> None:
        self.config = config
        from experiment1.enrollment import build_ecc

        self._ecc = build_ecc(config.puf.ecc)
        if config.puf.reference_source == "simulate":
            self._enrollment, self._helper, self._reference_key, self._key_derivation_cfg, self._generator = (
                self._enroll_simulated()
            )
        else:
            self._enrollment, self._helper, self._reference_key, self._key_derivation_cfg = (
                self._load_experiment1_reference()
            )
            self._generator = None

    def _enroll_simulated(self) -> tuple[Any, Any, bytes, Any, Any]:
        from experiment1.capture import SimulatedSRAMSource
        from experiment1.config import Experiment1Config
        from experiment1.config import SimulationConfig as E1SimulationConfig
        from experiment1.enrollment import EnrollmentEngine, HelperDataGenerator
        from experiment1.reconstruction import KeyDerivation

        e1_cfg = Experiment1Config(
            bit_length=self.config.puf.bit_length,
            ecc=self.config.puf.ecc,
            simulation=E1SimulationConfig(enabled=True, seed=self.config.simulation.seed),
        )
        with SimulatedSRAMSource(e1_cfg, self.config.puf.board) as source:
            captures = [source.read_capture(i) for i in range(_SIMULATED_ENROLLMENT_CAPTURES)]
        enrollment = EnrollmentEngine(e1_cfg).enroll(captures, board=self.config.puf.board)
        helper, secret_bits = HelperDataGenerator(e1_cfg).generate(
            enrollment, rng=np.random.default_rng(self.config.simulation.seed)
        )
        reference_key = KeyDerivation(e1_cfg.key_derivation).derive(secret_bits)

        # Same seed formula experiment1.capture.SimulatedSRAMSource uses --
        # reconstructs the *same* physical "chip" (identical CellProfile
        # bias) so voltage-parameterized generate_boot() calls below are
        # noisy re-reads of the very reference just enrolled above.
        from puf_simulation.config.schema import SyntheticConfig
        from puf_simulation.synthetic.generator import SRAMGenerator

        seed = self.config.simulation.seed + sum(self.config.puf.board.encode("utf-8"))
        synth_cfg = SyntheticConfig(memory_size_bytes=self.config.puf.bit_length // 8, seed=seed)
        generator = SRAMGenerator(synth_cfg)
        return enrollment, helper, reference_key, e1_cfg.key_derivation, generator

    def _load_experiment1_reference(self) -> tuple[Any, Any, bytes, Any]:
        from experiment1.config import PROJECT_ROOT, load_experiment1_config
        from experiment1.enrollment import EnrollmentEngine, HelperDataGenerator
        from experiment1.models import EnrollmentMetadata

        e1_cfg = load_experiment1_config()
        results_dir = Path(e1_cfg.output.output_dir)
        if not results_dir.is_absolute():
            results_dir = PROJECT_ROOT / results_dir
        board_results = results_dir / self.config.puf.board

        reference_csv = board_results / "reference.csv"
        helper_path = board_results / "helper_data.json"
        key_path = board_results / "reference_key.hex"
        if not (reference_csv.exists() and helper_path.exists() and key_path.exists()):
            raise PUFAnalyzerError(
                f"no enrolled reference for board {self.config.puf.board!r} found under {board_results} -- "
                f"run `ehclap-puf enroll --board {self.config.puf.board}` first"
            )

        placeholder_meta = EnrollmentMetadata(
            board=self.config.puf.board, capture_count=0, bit_length=self.config.puf.bit_length, majority_threshold=0.5
        )
        enrollment = EnrollmentEngine.load_reference(reference_csv, placeholder_meta)
        helper = HelperDataGenerator.load(helper_path)
        reference_key = bytes.fromhex(key_path.read_text(encoding="utf-8"))
        return enrollment, helper, reference_key, e1_cfg.key_derivation

    def _effective_sram_voltage(self, bus_voltage_v: float) -> float:
        """Map the swept bus/battery voltage onto the SRAM's own supply
        scale -- see ``PUFConfig.sram_nominal_voltage_v``'s docstring for
        why this mapping exists at all (the two are different rails)."""
        bus_drop = self.config.simulation.nominal_voltage_v - bus_voltage_v
        return self.config.puf.sram_nominal_voltage_v - self.config.puf.sram_voltage_gain * bus_drop

    def measure(self, voltage_v: float, capture_index: int) -> PUFMeasurement:
        """BER + key-match of one fresh capture at ``voltage_v`` against the enrolled reference."""
        from experiment1.metrics import bit_error_rate
        from experiment1.models import CaptureMetadata, RawCapture
        from experiment1.reconstruction import KeyDerivation, ReconstructionEngine

        if self._generator is None:
            raise PUFAnalyzerError(
                "PUFAnalyzer.measure() with reference_source='experiment1' requires real per-voltage "
                "captures loaded via experiment1.analysis.load_board_captures -- use measure_capture() instead"
            )

        sram_voltage_v = self._effective_sram_voltage(voltage_v)
        image = self._generator.generate_boot(capture_index, voltage_v=sram_voltage_v)
        ber = bit_error_rate(self._enrollment.reference_bits, image.bits)

        capture = RawCapture(
            bits=image.bits,
            metadata=CaptureMetadata(
                board=self.config.puf.board,
                device_id="simulated",
                capture_index=capture_index,
                bit_length=image.num_bits,
            ),
        )
        engine = ReconstructionEngine(self._ecc, KeyDerivation(self._key_derivation_cfg))
        result = engine.reconstruct(capture, self._helper)
        key_match = result.device_key is not None and result.device_key == self._reference_key
        return PUFMeasurement(ber=ber, key_match=key_match)

    def measure_capture(self, raw_capture: Any) -> PUFMeasurement:
        """BER + key-match of an already-captured real ``RawCapture`` (real-hardware mode)."""
        from experiment1.metrics import bit_error_rate
        from experiment1.reconstruction import KeyDerivation, ReconstructionEngine

        ber = bit_error_rate(self._enrollment.reference_bits, raw_capture.bits)
        engine = ReconstructionEngine(self._ecc, KeyDerivation(self._key_derivation_cfg))
        result = engine.reconstruct(raw_capture, self._helper)
        key_match = result.device_key is not None and result.device_key == self._reference_key
        return PUFMeasurement(ber=ber, key_match=key_match)


class RFAnalyzerError(RuntimeError):
    """Raised for RF-CNN setup / measurement failures."""


_TORCH_INSTALL_HINT = (
    "RFAnalyzer requires experiment3's dependencies (torch, torchvision) -- run "
    "`pip install -e '.[experiment3]'`. This module intentionally does not reimplement CNN "
    "inference; once installed, it calls experiment3.infer.load_checkpoint()/preprocess_image() "
    "and experiment3.confidence.rf_confidence() directly."
)

_torch: Any
try:
    import torch as _torch
except ImportError:  # pragma: no cover - exercised only when the optional dep is absent
    _torch = None


class RFAnalyzer:
    """Computes RF fingerprint confidence for a capture via ``experiment3``'s
    real trained CNN checkpoint -- never reimplements inference or C-phi.

    In simulation mode, injects Gaussian noise into the (real, unmodified)
    spectrogram tensor before the forward pass, scaled by how far below
    ``simulation.nominal_voltage_v`` the current test voltage is -- a
    physically-motivated stand-in for a weaker analog front-end under
    under-voltage, but the confidence value itself always comes from a
    genuine forward pass through the real model, never a fabricated number.
    """

    def __init__(self, config: Experiment5Config) -> None:
        self.config = config
        if _torch is None:
            raise RFAnalyzerError(_TORCH_INSTALL_HINT)

        from experiment3.infer import load_checkpoint

        checkpoint_path = resolve_path(Path(config.rf.checkpoint_path))
        self._model, self._idx_to_class, self._cnn_config, self._device = load_checkpoint(checkpoint_path)

        spectrogram_dir = resolve_path(Path(config.rf.spectrogram_dir))
        self._spectrogram_paths = sorted(spectrogram_dir.glob("*.png"))
        if not self._spectrogram_paths:
            raise RFAnalyzerError(f"no spectrogram PNGs found under {spectrogram_dir}")

    def measure(self, voltage_v: float, capture_index: int) -> RFMeasurement:
        """RF confidence for one capture, from a real forward pass through the real CNN.

        The predicted class is fixed from the clean (unattenuated) logits.
        In simulation mode, those *same real logits* are then temperature-
        scaled toward uniform (see ``SimulationConfig.rf_noise_gain_per_volt_drop``)
        before the real ``softmax`` -- degrading confidence in the
        original prediction smoothly and monotonically as voltage drops,
        without ever reimplementing the CNN's conv/pooling/FC layers or
        the softmax itself.
        """
        from experiment3.confidence import rf_confidence
        from experiment3.infer import preprocess_image

        path = self._spectrogram_paths[capture_index % len(self._spectrogram_paths)]
        tensor = preprocess_image(
            path,
            image_size=self._cnn_config.get("image_size", 128),
            grayscale=self._cnn_config.get("grayscale", True),
        ).to(self._device)

        with _torch.no_grad():
            clean_logits = self._model(tensor)
        predicted_index = int(_torch.argmax(clean_logits[0]).item())
        predicted_node = self._idx_to_class[predicted_index]

        logits = clean_logits
        if self.config.simulation.enabled:
            drop = max(0.0, self.config.simulation.nominal_voltage_v - voltage_v)
            alpha = min(1.0, drop * self.config.simulation.rf_noise_gain_per_volt_drop)
            if alpha > 0:
                logits = clean_logits * (1.0 - alpha)

        probabilities = _torch.nn.functional.softmax(logits, dim=1)[0]
        confidence = rf_confidence(probabilities, class_index=predicted_index)
        class_probabilities = {
            self._idx_to_class[i]: float(probabilities[i].item()) for i in sorted(self._idx_to_class)
        }
        return RFMeasurement(
            predicted_node=predicted_node, confidence=confidence, class_probabilities=class_probabilities
        )


def _voltage_records_from_csv(path: Path) -> list[VoltageCaptureRecord]:
    df = pd.read_csv(path)
    return [
        VoltageCaptureRecord(
            voltage_label=row.voltage_label,
            capture_index=int(row.capture_index),
            timestamp_ms=int(row.timestamp_ms),
            voltage_v=float(row.voltage_v),
            current_a=float(row.current_a),
            power_w=float(row.power_w),
            energy_j=float(row.energy_j),
            device_id=row.device_id,
            source=row.source,
        )
        for row in df.itertuples(index=False)
    ]


def _voltage_label(voltage_v: float) -> str:
    return f"V{voltage_v:.2f}"


def run_analysis(
    config: Experiment5Config, voltages: list[float] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame, ThresholdSet]:
    """Full pipeline: load raw captures -> RF/PUF measurement -> threshold
    derivation -> mode assignment -> ``measurements.csv``/``summary.csv``.
    """
    targets = voltages if voltages is not None else config.voltages
    raw_dir = resolve_path(Path(config.output.raw_dir))

    puf_analyzer = PUFAnalyzer(config)
    rf_analyzer = RFAnalyzer(config)

    per_voltage_records: dict[float, list[VoltageCaptureRecord]] = {}
    per_voltage_rf: dict[float, list[RFMeasurement]] = {}
    per_voltage_puf: dict[float, list[PUFMeasurement]] = {}
    sources_seen: set[str] = set()

    for voltage_v in targets:
        csv_path = raw_dir / f"{_voltage_label(voltage_v)}.csv"
        if not csv_path.exists():
            raise FileNotFoundError(
                f"no raw captures for {voltage_v}V found under {csv_path} -- run `ehclap-exp5 capture` first"
            )
        records = _voltage_records_from_csv(csv_path)
        per_voltage_records[voltage_v] = records
        sources_seen.update(r.source for r in records)

        rf_measurements = [rf_analyzer.measure(voltage_v, r.capture_index) for r in records]
        puf_measurements = [puf_analyzer.measure(voltage_v, r.capture_index) for r in records]
        per_voltage_rf[voltage_v] = rf_measurements
        per_voltage_puf[voltage_v] = puf_measurements

    if len(sources_seen) > 1:
        raise ValueError(
            f"raw captures mix data sources {sorted(sources_seen)} across voltages -- "
            "never combine simulated and real captures in one report"
        )

    all_confidences = [m.confidence for measurements in per_voltage_rf.values() for m in measurements]
    all_bers = [m.ber for measurements in per_voltage_puf.values() for m in measurements]
    thresholds = ThresholdEngine(config.thresholds).derive(all_confidences, all_bers, config.puf.ecc)
    decision_engine = VoltageDecisionEngine(thresholds)

    enriched_rows: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []
    tau_bins: list[tuple[float, str]] = []

    for voltage_v in targets:
        records = per_voltage_records[voltage_v]
        rf_measurements = per_voltage_rf[voltage_v]
        puf_measurements = per_voltage_puf[voltage_v]

        voltage_values = [r.voltage_v for r in records]
        confidence_values = [m.confidence for m in rf_measurements]
        ber_values = [m.ber for m in puf_measurements]

        for record, rf_m, puf_m in zip(records, rf_measurements, puf_measurements):
            mode = decision_engine.decide(record.voltage_v, rf_m.confidence, puf_m.ber)
            enriched = EnrichedRecord(capture=record, rf=rf_m, puf=puf_m, auth_mode=mode)
            enriched_rows.append(enriched.to_dict())

        mean_mode = decision_engine.decide(
            float(np.mean(voltage_values)), float(np.mean(confidence_values)), float(np.mean(ber_values))
        )
        tau_bins.append((voltage_v, mean_mode))

        summary = VoltageSummary(
            voltage_label=_voltage_label(voltage_v),
            nominal_voltage_v=voltage_v,
            voltage_stats=describe(voltage_values, config.confidence_level),
            rf_stats=describe(confidence_values, config.confidence_level),
            ber_stats=describe(ber_values, config.confidence_level),
            key_match_rate=float(np.mean([m.key_match for m in puf_measurements])),
            auth_mode=mean_mode,
        )
        summary_rows.append(
            {
                "voltage_label": summary.voltage_label,
                "nominal_voltage_v": summary.nominal_voltage_v,
                "voltage_mean": summary.voltage_stats.mean,
                "voltage_std": summary.voltage_stats.std,
                "rf_confidence_mean": summary.rf_stats.mean,
                "rf_confidence_std": summary.rf_stats.std,
                "rf_confidence_ci_low": summary.rf_stats.ci_low,
                "rf_confidence_ci_high": summary.rf_stats.ci_high,
                "ber_mean": summary.ber_stats.mean,
                "ber_std": summary.ber_stats.std,
                "ber_ci_low": summary.ber_stats.ci_low,
                "ber_ci_high": summary.ber_stats.ci_high,
                "key_match_rate": summary.key_match_rate,
                "auth_mode": summary.auth_mode,
            }
        )

    thresholds.tau_bins = sorted(tau_bins, key=lambda t: t[0], reverse=True)

    measurements_df = pd.DataFrame(enriched_rows)
    summary_df = pd.DataFrame(summary_rows)

    results_dir = resolve_path(Path(config.output.output_dir))
    results_dir.mkdir(parents=True, exist_ok=True)
    measurements_df.to_csv(results_dir / "measurements.csv", index=False)
    summary_df.to_csv(results_dir / "summary.csv", index=False)
    _write_thresholds(thresholds, results_dir / "thresholds.json")

    logger.info("wrote analysis for %d voltage level(s) to %s", len(targets), results_dir / "summary.csv")
    return measurements_df, summary_df, thresholds


def _write_thresholds(thresholds: ThresholdSet, path: Path) -> Path:
    import json
    from dataclasses import asdict

    path.write_text(json.dumps(asdict(thresholds), indent=2), encoding="utf-8")
    return path
