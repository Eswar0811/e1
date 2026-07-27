"""``Experiment4AuthEngine`` -- mode-dispatched verification for FULL/NORMAL/LIGHT.

Implements the exact same public shape as :class:`fog.auth.engine.AuthEngine`
(``authenticate(packet, now=None) -> AuthDecision``), so it is a drop-in
``auth_engine=`` argument to the *unmodified*
:class:`fog.core.processor.PacketProcessor` -- no change to
``fog/core/processor.py``, ``fog/protocol/ack.py``, or
``fog/replay/protection.py`` is needed; replay protection runs exactly as it
does today, as a separate stage the processor applies after this engine
reports success (see that module's docstring).

Per the brief, the *gateway* never decides a mode or verifies anything --
it only forwards ``packet.auth_level`` (which already carries the mode),
telemetry, and RSSI/SNR (see ``experiment4/gateway.py``). All
mode-dispatched verification happens here, at the fog.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from experiment4 import protocol
from experiment4.config import EcdhConfig
from experiment4.crypto import ascon, ecdh
from experiment4.models import SessionKeyState
from fog.auth.engine import AuthDecision, AuthEngine
from fog.auth.keystore import KeyStore
from fog.protocol.enums import AuthResult, AuthState, PacketType
from fog.protocol.packet import Packet


@dataclass(slots=True)
class Experiment4AuthEngine:
    """Verifies a packet per its ``auth_level``-encoded mode.

    ``base`` supplies the mode-independent structural checks (CRC/format,
    timestamp drift, nonce shape, sequence shape) unchanged from
    :class:`fog.auth.engine.AuthEngine`. ``puf_key_store`` holds each node's
    long-term PUF-derived key, established once at provisioning
    (``experiment4/crypto/puf.py``) and loaded exactly like an HMAC key
    would be (:class:`fog.auth.keystore.KeyStore`) -- the fog never sees a
    raw PUF reading and never re-runs fuzzy-extraction itself.
    """

    base: AuthEngine
    puf_key_store: KeyStore
    ecdh_config: EcdhConfig
    fog_node_id: int
    _sessions: dict[int, SessionKeyState] = field(default_factory=dict)
    _pending_replies: dict[int, Packet] = field(default_factory=dict)

    # ------------------------------------------------------------------ #
    def authenticate(self, packet: Packet, now: float | None = None) -> AuthDecision:
        now = time.time() if now is None else now
        state = AuthState.VALIDATING_INTEGRITY

        if not self.base.verifyIntegrity(packet):
            return AuthDecision(AuthResult.AUTH_BAD_PACKET, state, "CRC or structural validation failed")

        state = AuthState.VALIDATING_TIMESTAMP
        if not self.base.verifyTimestamp(packet, now):
            return AuthDecision(AuthResult.AUTH_TIMEOUT, state, "timestamp outside acceptable drift")

        state = AuthState.VALIDATING_NONCE
        if not self.base.verifyNonce(packet):
            return AuthDecision(AuthResult.AUTH_BAD_NONCE, state, "nonce missing or malformed")

        state = AuthState.VALIDATING_SEQUENCE
        if not self.base.verifySequence(packet):
            return AuthDecision(AuthResult.AUTH_BAD_SEQUENCE, state, "sequence number malformed")

        try:
            mode = protocol.AuthMode.from_auth_level(packet.auth_level)
        except ValueError:
            return AuthDecision(AuthResult.AUTH_BAD_PACKET, state, f"unrecognized auth_level {packet.auth_level!r}")

        state = AuthState.VERIFYING_TAG
        if mode is protocol.AuthMode.LIGHT:
            return self._authenticate_light(packet, state)
        if mode is protocol.AuthMode.NORMAL:
            return self._authenticate_normal(packet, state)
        return self._authenticate_full(packet, state)

    # ------------------------------------------------------------------ #
    # LIGHT: device ID (registered node) + sequence/CRC/replay only.
    # ------------------------------------------------------------------ #
    def _authenticate_light(self, packet: Packet, state: AuthState) -> AuthDecision:
        if not self.puf_key_store.has_key(packet.node_id):
            return AuthDecision(AuthResult.AUTH_INVALID_KEY, state, f"unknown device_id (node {packet.node_id})")
        return AuthDecision(AuthResult.AUTH_SUCCESS, AuthState.SUCCESS)

    # ------------------------------------------------------------------ #
    # NORMAL: ASCON-128 AEAD under the static, provisioned PUF-derived key.
    # ------------------------------------------------------------------ #
    def _authenticate_normal(self, packet: Packet, state: AuthState) -> AuthDecision:
        key = self.puf_key_store.get_key(packet.node_id)
        if key is None:
            return AuthDecision(AuthResult.AUTH_INVALID_KEY, state, f"no PUF-derived key for node {packet.node_id}")
        ok, reason = self._verify_ascon_telemetry(packet, key)
        if not ok:
            return AuthDecision(AuthResult.AUTH_FAIL, state, reason)
        return AuthDecision(AuthResult.AUTH_SUCCESS, AuthState.SUCCESS)

    # ------------------------------------------------------------------ #
    # FULL: PUF-authenticated ECDH session establishment, then ASCON-128
    # AEAD under the ephemeral, ECDH-derived session key.
    # ------------------------------------------------------------------ #
    def _authenticate_full(self, packet: Packet, state: AuthState) -> AuthDecision:
        if packet.packet_type == PacketType.KEY_EXCHANGE:
            return self._authenticate_full_key_exchange(packet, state)

        session = self._sessions.get(packet.node_id)
        if session is None or not session.established or session.session_key is None:
            return AuthDecision(AuthResult.AUTH_INVALID_KEY, state, f"no established FULL session for node {packet.node_id}")
        ok, reason = self._verify_ascon_telemetry(packet, session.session_key)
        if not ok:
            return AuthDecision(AuthResult.AUTH_FAIL, state, reason)
        return AuthDecision(AuthResult.AUTH_SUCCESS, AuthState.SUCCESS)

    def _authenticate_full_key_exchange(self, packet: Packet, state: AuthState) -> AuthDecision:
        puf_key = self.puf_key_store.get_key(packet.node_id)
        if puf_key is None:
            return AuthDecision(AuthResult.AUTH_INVALID_KEY, state, f"no PUF-derived key for node {packet.node_id}")

        trailer = packet.payload[protocol.TELEMETRY_LEN :]
        if len(trailer) != ecdh.PUBLIC_KEY_BYTES:
            return AuthDecision(
                AuthResult.AUTH_BAD_PACKET, state, f"KEY_EXCHANGE trailer must be {ecdh.PUBLIC_KEY_BYTES} bytes"
            )
        peer_pubkey = trailer

        ok, reason = self._verify_ascon_telemetry(packet, puf_key)
        if not ok:
            return AuthDecision(AuthResult.AUTH_FAIL, state, reason)

        fog_keypair = ecdh.EphemeralKeyPair.generate()
        shared_secret = fog_keypair.shared_secret(peer_pubkey)
        session_key = ecdh.derive_session_key(
            shared_secret, info=self.ecdh_config.session_key_info.encode("utf-8"), length=self.ecdh_config.session_key_length_bytes
        )
        self._sessions[packet.node_id] = SessionKeyState(node_id=packet.node_id, session_key=session_key, established=True)
        self._pending_replies[packet.node_id] = self._build_key_exchange_reply(packet, fog_keypair.public_bytes)

        return AuthDecision(AuthResult.AUTH_SUCCESS, AuthState.SUCCESS)

    def _build_key_exchange_reply(self, request: Packet, fog_pubkey: bytes) -> Packet:
        telemetry = protocol.pack_telemetry(0.0, 0.0, 0.0)
        return Packet(
            node_id=self.fog_node_id,
            packet_type=PacketType.KEY_EXCHANGE,
            auth_level=request.auth_level,
            timestamp=int(time.time()),
            sequence_number=0,
            nonce=b"\x00" * 8,
            payload=telemetry + fog_pubkey,
            auth_tag=b"\x00" * 16,
        )

    def pop_pending_reply(self, node_id: int) -> Packet | None:
        """Fetch (and clear) the FULL-mode key-exchange reply crafted for
        ``node_id``'s most recently processed ``KEY_EXCHANGE`` packet, if any.
        The runner sends this back through the gateway to the sender --
        modeling the brief's Sender -> Gateway -> Fog -> Gateway -> Sender
        round trip without any change to ``fog.protocol.ack.AckGenerator``.
        """
        return self._pending_replies.pop(node_id, None)

    def has_session(self, node_id: int) -> bool:
        session = self._sessions.get(node_id)
        return session is not None and session.established

    # ------------------------------------------------------------------ #
    def _verify_ascon_telemetry(self, packet: Packet, key: bytes) -> tuple[bool, str]:
        ciphertext = packet.payload[: protocol.TELEMETRY_LEN]
        if len(ciphertext) != protocol.TELEMETRY_LEN:
            return False, "telemetry ciphertext truncated"
        nonce = protocol.ascon_nonce(packet.nonce, packet.node_id, packet.sequence_number)
        ad = protocol.associated_data(
            version=packet.version,
            node_id=packet.node_id,
            packet_type=int(packet.packet_type),
            auth_level=int(packet.auth_level),
            timestamp=packet.timestamp,
        )
        try:
            ascon.decrypt(key, nonce, ciphertext + packet.auth_tag, ad)
        except ascon.AsconError as exc:
            return False, f"ASCON verification failed: {exc}"
        return True, ""
