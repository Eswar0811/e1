"""Simulated sender node -- the software-only stand-in for
``firmware/experiment4_sender``, used so Experiment 4 is runnable without
the physical Heltec/INA219/LoRa bench (mirrors ``experiment5.capture``'s
``SimulatedVoltageSource`` alongside its real serial firmware source).

Runs the *exact* sequence the brief specifies for the sender ("Read
INA219, Determine mode, Store voltage/current/power/mode, Build
authentication packet according to selected mode, Transmit") against real
cryptographic primitives -- :mod:`experiment4.crypto.ascon`,
:mod:`experiment4.crypto.ecdh`, and an on-device PUF key re-derivation via
:mod:`experiment4.crypto.puf` from a freshly drawn noisy SRAM boot (modeling
a physical cold boot) -- never a canned/precomputed key.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from authentication.energy_monitor import EnergyReading, SimulatedEnergyMonitor
from experiment4 import protocol
from experiment4.config import EcdhConfig, EnergyBandConfig
from experiment4.crypto import ascon, ecdh, puf
from experiment4.crypto.puf import ProvisionedDevice
from experiment4.mode_selector import ModeSelector
from experiment4.models import SenderTelemetry
from puf_simulation.config.schema import CryptoConfig
from puf_simulation.helper_data.ecc.base import ECCCode
from fog.protocol.enums import PacketType
from fog.protocol.packet import Packet

_NONCE_LEN = 8


class PufKeyUnavailableError(RuntimeError):
    """Raised when this boot's PUF reconstruction failed the checksum
    check -- a real device would abandon the session/fall back a tier."""


@dataclass(slots=True)
class SimulatedSender:
    node_id: int
    device: ProvisionedDevice
    ecc: ECCCode
    crypto_config: CryptoConfig
    ecdh_config: EcdhConfig
    energy_bands: dict[str, EnergyBandConfig]
    thresholds_selector: ModeSelector
    boot_index_start: int = 0
    seed: int | None = None

    _sequence_number: int = field(default=0, init=False)
    _boot_counter: int = field(default=0, init=False)
    _puf_key: bytes = field(default=b"", init=False)
    _pending_ecdh_keypair: ecdh.EphemeralKeyPair | None = field(default=None, init=False)
    _session_key: bytes | None = field(default=None, init=False)
    _monitors: dict[str, SimulatedEnergyMonitor] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        for band_name, band in self.energy_bands.items():
            monitor = SimulatedEnergyMonitor(
                nominal_voltage_v=band.nominal_voltage_v,
                min_voltage_v=band.min_voltage_v,
                load_current_a=band.load_current_a,
                discharge_per_read_v=0.0,
                noise_v=band.noise_v,
                noise_a=band.noise_a,
                seed=self.seed,
            )
            monitor.connect()
            self._monitors[band_name] = monitor
        self._cold_boot()

    # ------------------------------------------------------------------ #
    # Cold boot: re-derive the long-term PUF key from a fresh, noisy SRAM
    # reading + the baked-in helper data -- never stored between boots.
    # ------------------------------------------------------------------ #
    def _cold_boot(self) -> None:
        boot_index = self.boot_index_start + self._boot_counter
        self._boot_counter += 1
        noisy_image = puf.draw_noisy_boot(self.device, boot_index)
        key, result = puf.reconstruct_device_key(
            noisy_image, self.device.helper, self.ecc, self.crypto_config, node_id=self.node_id
        )
        if key is None:
            raise PufKeyUnavailableError(
                f"node {self.node_id} boot {boot_index}: PUF reconstruction failed checksum "
                f"({result.diagnostics})"
            )
        self._puf_key = key.key_bytes
        # A fresh cold boot invalidates any previously negotiated FULL session.
        self._pending_ecdh_keypair = None
        self._session_key = None

    def read_telemetry(self, band_name: str) -> SenderTelemetry:
        """Read INA219 (simulated), determine the mode -- "Sender Firmware" step 1-2."""
        reading: EnergyReading = self._monitors[band_name].read()
        mode = self.thresholds_selector.select(reading.voltage_v)
        return SenderTelemetry(voltage_v=reading.voltage_v, current_a=reading.current_a, power_w=reading.power_w, mode=mode)

    @property
    def has_full_session(self) -> bool:
        return self._session_key is not None

    def _next_header(self) -> tuple[int, bytes]:
        seq = self._sequence_number
        self._sequence_number += 1
        nonce = (self.node_id.to_bytes(2, "big") + seq.to_bytes(4, "big") + b"\x00\x00")[:_NONCE_LEN]
        return seq, nonce

    def _encrypt_telemetry(self, telemetry: SenderTelemetry, key: bytes, seq: int, nonce: bytes, auth_level: int, packet_type: int, timestamp: int) -> tuple[bytes, bytes]:
        plaintext = protocol.pack_telemetry(telemetry.voltage_v, telemetry.current_a, telemetry.power_w)
        ascon_nonce = protocol.ascon_nonce(nonce, self.node_id, seq)
        ad = protocol.associated_data(version=3, node_id=self.node_id, packet_type=packet_type, auth_level=auth_level, timestamp=timestamp)
        ct_and_tag = ascon.encrypt(key, ascon_nonce, plaintext, ad)
        return ct_and_tag[: protocol.TELEMETRY_LEN], ct_and_tag[protocol.TELEMETRY_LEN :]

    def build_key_exchange_packet(self, telemetry: SenderTelemetry) -> Packet:
        """FULL-mode session establishment: ephemeral ECDH pubkey, PUF-tagged."""
        self._pending_ecdh_keypair = ecdh.EphemeralKeyPair.generate()
        seq, nonce = self._next_header()
        timestamp = int(time.time())
        auth_level = int(protocol.AuthMode.FULL.auth_level)
        ciphertext, tag = self._encrypt_telemetry(
            telemetry, self._puf_key, seq, nonce, auth_level, int(PacketType.KEY_EXCHANGE), timestamp
        )
        return Packet(
            node_id=self.node_id,
            packet_type=PacketType.KEY_EXCHANGE,
            auth_level=protocol.AuthMode.FULL.auth_level,
            timestamp=timestamp,
            sequence_number=seq,
            nonce=nonce,
            payload=ciphertext + self._pending_ecdh_keypair.public_bytes,
            auth_tag=tag,
        )

    def complete_key_exchange(self, fog_reply: Packet) -> None:
        if self._pending_ecdh_keypair is None:
            raise RuntimeError("complete_key_exchange() called with no pending local keypair")
        fog_pubkey = fog_reply.payload[protocol.TELEMETRY_LEN :]
        shared_secret = self._pending_ecdh_keypair.shared_secret(fog_pubkey)
        self._session_key = ecdh.derive_session_key(
            shared_secret, info=self.ecdh_config.session_key_info.encode("utf-8"), length=self.ecdh_config.session_key_length_bytes
        )
        self._pending_ecdh_keypair = None

    def build_data_packet(self, telemetry: SenderTelemetry) -> Packet:
        """Build the authentication packet for ``telemetry.mode`` -- "Sender
        Firmware" step 3. Callers must have completed a FULL-mode key
        exchange first if ``telemetry.mode is AuthMode.FULL``."""
        mode = telemetry.mode
        seq, nonce = self._next_header()
        timestamp = int(time.time())
        auth_level = int(mode.auth_level)

        if mode is protocol.AuthMode.LIGHT:
            plaintext = protocol.pack_telemetry(telemetry.voltage_v, telemetry.current_a, telemetry.power_w)
            return Packet(
                node_id=self.node_id,
                packet_type=PacketType.DATA,
                auth_level=mode.auth_level,
                timestamp=timestamp,
                sequence_number=seq,
                nonce=nonce,
                payload=plaintext,
                auth_tag=b"\x00" * 16,
            )

        if mode is protocol.AuthMode.NORMAL:
            key = self._puf_key
        else:  # FULL
            if self._session_key is None:
                raise RuntimeError("no established FULL session -- call build_key_exchange_packet()/complete_key_exchange() first")
            key = self._session_key

        ciphertext, tag = self._encrypt_telemetry(telemetry, key, seq, nonce, auth_level, int(PacketType.DATA), timestamp)
        return Packet(
            node_id=self.node_id,
            packet_type=PacketType.DATA,
            auth_level=mode.auth_level,
            timestamp=timestamp,
            sequence_number=seq,
            nonce=nonce,
            payload=ciphertext,
            auth_tag=tag,
        )
