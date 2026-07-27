"""Experiment 1 -- SRAM capture: real serial protocol + hardware-free simulation.

Two swappable seams, mirroring the "simulation today, hardware-free; real
driver drops in later with zero caller changes" convention already used
throughout this repo (``authentication.energy_monitor.EnergyMonitor``,
``fog.io.serial_source.SerialPacketSource``, ``experiment2.logger.INA219Logger``):

* :class:`SerialSRAMSource` speaks ``firmware/experiment1_sender.ino``'s
  real protocol (``BEGIN_CAPTURE`` / metadata fields / hex SRAM / CRC32 /
  ``END_CAPTURE``) over USB serial. No LoRa and no second board are
  involved -- the PC itself is the receiver, via this module.
* :class:`SimulatedSRAMSource` fabricates a cold-boot SRAM image with
  ``puf_simulation.synthetic.generator.SRAMGenerator`` -- the same
  physical power-up bias/noise model already validated elsewhere in this
  repo, not a re-implementation -- so the whole pipeline runs with no
  hardware attached.

:class:`SRAMCapture` is the orchestrator both sources plug into: it drives
``captures_per_board`` cold boots for a board, validates each one, and
persists raw binary + CSV + JSON metadata under
``<output.raw_dir>/<board>/``.
"""

from __future__ import annotations

import csv
import json
import logging
import zlib
from abc import ABC, abstractmethod
from pathlib import Path
from types import TracebackType
from typing import Self

import numpy as np
from rich.console import Console

console = Console()

from experiment1.config import Experiment1Config, resolve_path
from experiment1.models import CaptureMetadata, RawCapture

logger = logging.getLogger(__name__)

#: Sentinel capture index used for a one-off "is anything plugged in and
#: alive" check, well outside any real 0..captures_per_board-1 range.
DETECT_CAPTURE_INDEX = 999_999


class SRAMCaptureError(RuntimeError):
    """Raised for connection / protocol / validation failures."""


class SRAMSource(ABC):
    """Abstract cold-boot SRAM image source for one board."""

    def __init__(self, board: str) -> None:
        self.board = board
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying transport (serial port or simulated model)."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the underlying transport."""

    @abstractmethod
    def read_capture(self, capture_index: int) -> RawCapture:
        """Block until one full cold-boot capture is available."""

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.disconnect()


class SimulatedSRAMSource(SRAMSource):
    """Hardware-free stand-in: fabricates cold-boot images via
    ``puf_simulation.synthetic.generator.SRAMGenerator``, deterministically
    seeded per board so different boards behave like different physical
    chips (matching how real ESP32 SRAM cells have a device-specific,
    fixed power-up bias).
    """

    def __init__(self, config: Experiment1Config, board: str) -> None:
        super().__init__(board)
        from puf_simulation.config.schema import SyntheticConfig
        from puf_simulation.synthetic.generator import SRAMGenerator
        from puf_simulation.synthetic.noise import NoiseProfile

        if config.bit_length % 8 != 0:
            raise SRAMCaptureError(f"bit_length must be a multiple of 8, got {config.bit_length}")
        seed = config.simulation.seed + sum(board.encode("utf-8"))
        synth_cfg = SyntheticConfig(memory_size_bytes=config.bit_length // 8, seed=seed)
        self._generator = SRAMGenerator(synth_cfg)
        self._noise = NoiseProfile(random_flip_prob=config.simulation.random_flip_prob)
        self._device_id = f"SIM{seed & 0xFFFFFFFF:08X}"
        self._bit_length = config.bit_length

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read_capture(self, capture_index: int) -> RawCapture:
        if not self._connected:
            raise SRAMCaptureError("read_capture() called before connect()")
        image = self._generator.generate_boot(capture_index, noise=self._noise)
        metadata = CaptureMetadata(
            board=self.board,
            device_id=self._device_id,
            capture_index=capture_index,
            bit_length=self._bit_length,
            firmware_version="sim-0.1.0",
            git_hash="simulated",
            source="simulated",
            crc32_ok=True,
        )
        return RawCapture(bits=image.bits.copy(), metadata=metadata)


try:
    import serial as _pyserial
except ImportError:  # pragma: no cover - exercised only when pyserial is absent
    _pyserial = None

_BEGIN = "BEGIN_CAPTURE"
_END = "END_CAPTURE"
_REQUIRED_FIELDS = ("DEVICE_ID", "TIMESTAMP", "CAPTURE", "FW_VERSION", "GIT_HASH", "BIT_LENGTH", "DATA", "CRC32")


class SerialSRAMSource(SRAMSource):
    """Speaks ``firmware/experiment1_sender.ino``'s real serial protocol::

        BEGIN_CAPTURE
        DEVICE_ID=<hex eFuse MAC>
        TIMESTAMP=<ms since boot>
        CAPTURE=<capture index>
        FW_VERSION=<string>
        GIT_HASH=<string>
        BIT_LENGTH=<n>
        DATA=<hex-encoded SRAM bytes>
        CRC32=<hex, of the raw SRAM bytes>
        END_CAPTURE

    Any other line (the firmware's own INFO/WARN/ERROR logging) is skipped
    while scanning for ``BEGIN_CAPTURE``, so this source is robust to log
    chatter around each frame.
    """

    def __init__(self, config: Experiment1Config, board: str) -> None:
        super().__init__(board)
        self._baudrate = config.serial.baudrate
        self._timeout_s = config.serial.timeout_s
        self._port = config.serial.ports.get(board)
        self._bit_length = config.bit_length
        self._serial = None

    def connect(self) -> None:
        if _pyserial is None:
            raise SRAMCaptureError("pyserial is not installed; run `pip install pyserial` for real hardware capture")
        if not self._port:
            raise SRAMCaptureError(f"serial.ports.{self.board} is not configured; set it in configs/experiment1.yaml")
        try:
            self._serial = _pyserial.Serial(port=self._port, baudrate=self._baudrate, timeout=self._timeout_s)
        except _pyserial.SerialException as exc:
            raise SRAMCaptureError(f"failed to open serial port {self._port}: {exc}") from exc
        self._connected = True

    def disconnect(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None
        self._connected = False

    def _readline(self) -> str:
        """Returns ``""`` on a read timeout/EOF rather than raising -- callers
        decide what that means in context (e.g. "no BEGIN_CAPTURE arrived"
        vs. "frame cut off before END_CAPTURE"), which is more informative
        than one generic timeout error for every case."""
        if self._serial is None:
            raise SRAMCaptureError("_readline() called before connect()")
        raw = self._serial.readline()
        return raw.decode("utf-8", errors="ignore").strip()

    def read_capture(self, capture_index: int) -> RawCapture:
        if not self._connected:
            raise SRAMCaptureError("read_capture() called before connect()")

        line = self._readline()
        while line and line != _BEGIN:
            logger.debug("skipping non-capture line on %s: %s", self.board, line)
            line = self._readline()
        if line != _BEGIN:
            raise SRAMCaptureError(
                f"expected {_BEGIN} on {self.board}, but the port timed out ({self._timeout_s}s) before it appeared"
            )

        fields: dict[str, str] = {}
        line = self._readline()
        while line and line != _END:
            if "=" not in line:
                raise SRAMCaptureError(f"malformed capture line on {self.board} (expected KEY=VALUE): {line!r}")
            key, _, value = line.partition("=")
            fields[key] = value
            line = self._readline()
        if line != _END:
            raise SRAMCaptureError(f"{self.board}'s port timed out ({self._timeout_s}s) before {_END}")

        missing = [f for f in _REQUIRED_FIELDS if f not in fields]
        if missing:
            raise SRAMCaptureError(f"capture frame from {self.board} missing required field(s): {missing}")

        bit_length = int(fields["BIT_LENGTH"])
        if bit_length != self._bit_length:
            raise SRAMCaptureError(
                f"{self.board} reported bit_length={bit_length}, configs/experiment1.yaml expects {self._bit_length}"
            )

        raw_bytes = bytes.fromhex(fields["DATA"])
        expected_byte_count = bit_length // 8
        if len(raw_bytes) != expected_byte_count:
            raise SRAMCaptureError(
                f"expected {expected_byte_count} bytes of SRAM data from {self.board}, got {len(raw_bytes)}"
            )

        expected_crc = int(fields["CRC32"], 16)
        actual_crc = zlib.crc32(raw_bytes)
        crc_ok = expected_crc == actual_crc
        if not crc_ok:
            logger.warning(
                "CRC32 mismatch on %s capture %s: expected %08x, computed %08x",
                self.board,
                capture_index,
                expected_crc,
                actual_crc,
            )

        bits = np.unpackbits(np.frombuffer(raw_bytes, dtype=np.uint8))
        metadata = CaptureMetadata(
            board=self.board,
            device_id=fields["DEVICE_ID"],
            capture_index=capture_index,
            bit_length=bit_length,
            firmware_version=fields["FW_VERSION"],
            git_hash=fields["GIT_HASH"],
            source="serial",
            crc32_ok=crc_ok,
            timestamp=fields["TIMESTAMP"],
        )
        return RawCapture(bits=bits, metadata=metadata)


def create_sram_source(config: Experiment1Config, board: str) -> SRAMSource:
    """Build the active :class:`SRAMSource` for ``board`` from configuration alone."""
    if config.simulation.enabled:
        return SimulatedSRAMSource(config, board)
    return SerialSRAMSource(config, board)


_METADATA_FIELDS = (
    "board",
    "device_id",
    "capture_index",
    "bit_length",
    "firmware_version",
    "git_hash",
    "source",
    "crc32_ok",
    "timestamp",
)


class SRAMCapture:
    """Drives cold-boot captures for one or every configured board and
    persists raw binary + CSV + JSON metadata.

    Responsibilities (per board): connect to the source, confirm which
    device is alive (:meth:`detect_board`), receive ``captures_per_board``
    SRAM dumps, validate each one's length against ``configs/experiment1.yaml``,
    and save ``capture_NNNN.bin`` / ``capture_NNNN.json`` / an appended
    ``captures.csv`` row per capture.
    """

    def __init__(self, config: Experiment1Config) -> None:
        self.config = config

    def _raw_dir(self, board: str) -> Path:
        path = resolve_path(Path(self.config.output.raw_dir)) / board
        path.mkdir(parents=True, exist_ok=True)
        return path

    def detect_board(self, board: str) -> CaptureMetadata:
        """Connect, read one capture to confirm the board is alive and
        report its identity, then disconnect. Persists nothing -- a
        pre-flight check before committing to a full capture run."""
        with create_sram_source(self.config, board) as source:
            capture = source.read_capture(DETECT_CAPTURE_INDEX)
        logger.info(
            "detected %s: device_id=%s firmware=%s",
            board,
            capture.metadata.device_id,
            capture.metadata.firmware_version,
        )
        return capture.metadata

    def capture_board(self, board: str, count: int | None = None) -> list[RawCapture]:
        """Run ``count`` (default ``config.captures_per_board``) cold-boot
        captures for ``board``, persisting each one as it arrives."""
        n = count if count is not None else self.config.captures_per_board
        out_dir = self._raw_dir(board)
        captures: list[RawCapture] = []
        with create_sram_source(self.config, board) as source:
            is_real_hardware = isinstance(source, SerialSRAMSource)
            for i in range(n):
                console.print(f"Waiting for capture {i + 1}/{n}")
                capture = source.read_capture(i)
                self._validate(capture)
                self._persist(capture, out_dir)
                captures.append(capture)
                if is_real_hardware and i < n - 1:
                    console.print("Power-cycle the board and press Enter when ready...")
                    input()
        return captures

    def capture_all(self, boards: list[str] | None = None) -> dict[str, list[RawCapture]]:
        """Run :meth:`capture_board` for every board in ``boards`` (default: ``config.boards``)."""
        targets = boards if boards is not None else self.config.boards
        return {board: self.capture_board(board) for board in targets}

    def _validate(self, capture: RawCapture) -> None:
        if capture.metadata.bit_length != self.config.bit_length:
            raise SRAMCaptureError(
                f"capture reports bit_length={capture.metadata.bit_length}, "
                f"configs/experiment1.yaml expects {self.config.bit_length}"
            )
        if capture.num_bits != self.config.bit_length:
            raise SRAMCaptureError(f"capture has {capture.num_bits} bits, expected {self.config.bit_length}")
        if not capture.metadata.crc32_ok:
            logger.warning(
                "persisting capture with failed CRC32 check: %s #%d",
                capture.metadata.board,
                capture.metadata.capture_index,
            )

    def _persist(self, capture: RawCapture, out_dir: Path) -> Path:
        idx = capture.metadata.capture_index
        bin_path = out_dir / f"capture_{idx:04d}.bin"
        bin_path.write_bytes(capture.to_bytes())

        json_path = out_dir / f"capture_{idx:04d}.json"
        json_path.write_text(json.dumps(capture.metadata.to_dict(), indent=2), encoding="utf-8")

        csv_path = out_dir / "captures.csv"
        is_new = not csv_path.exists() or csv_path.stat().st_size == 0
        with csv_path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=[*_METADATA_FIELDS, "bin_path"])
            if is_new:
                writer.writeheader()
            row = capture.metadata.to_dict()
            row["bin_path"] = str(bin_path)
            writer.writerow(row)
        return bin_path
