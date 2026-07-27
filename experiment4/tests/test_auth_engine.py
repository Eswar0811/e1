"""Unit tests for Experiment4AuthEngine's mode dispatch, built directly on
top of the primitives (fog.auth.engine.AuthEngine + experiment4.protocol +
experiment4.crypto.ascon/ecdh) rather than the full sender simulation, so
each mode's accept/reject boundary is exercised precisely.
"""

from __future__ import annotations

import time

from experiment4 import protocol
from experiment4.auth_engine import Experiment4AuthEngine
from experiment4.config import EcdhConfig
from experiment4.crypto import ascon, ecdh
from fog.auth.engine import AuthEngine
from fog.auth.keystore import KeyStore, SimulatedKeyProvider
from fog.config.schema import AuthConfig
from fog.protocol.enums import AuthResult, PacketType
from fog.protocol.packet import Packet

NODE_ID = 1
_KEY = bytes.fromhex("00" * 15 + "01")


def _base_engine() -> AuthEngine:
    return AuthEngine(AuthConfig(max_timestamp_drift_s=3600.0), KeyStore(SimulatedKeyProvider({})))


def _engine(puf_key: bytes | None = _KEY) -> Experiment4AuthEngine:
    keys = {NODE_ID: puf_key.hex()} if puf_key is not None else {}
    return Experiment4AuthEngine(
        base=_base_engine(), puf_key_store=KeyStore(SimulatedKeyProvider(keys)), ecdh_config=EcdhConfig(), fog_node_id=0
    )


def _light_packet(node_id: int = NODE_ID, seq: int = 0) -> Packet:
    plaintext = protocol.pack_telemetry(3.2, 0.01, 0.032)
    packet = Packet(
        node_id=node_id,
        packet_type=PacketType.DATA,
        auth_level=protocol.AuthMode.LIGHT.auth_level,
        timestamp=int(time.time()),
        sequence_number=seq,
        nonce=(seq + 1).to_bytes(8, "big"),
        payload=plaintext,
    )
    packet.serialize()  # side effect: sets packet.crc
    return packet


def _normal_packet(key: bytes, seq: int = 0, node_id: int = NODE_ID) -> Packet:
    timestamp = int(time.time())
    nonce = (seq + 1).to_bytes(8, "big")
    plaintext = protocol.pack_telemetry(3.8, 0.03, 0.114)
    ascon_nonce = protocol.ascon_nonce(nonce, node_id, seq)
    auth_level = int(protocol.AuthMode.NORMAL.auth_level)
    ad = protocol.associated_data(
        version=3, node_id=node_id, packet_type=int(PacketType.DATA), auth_level=auth_level, timestamp=timestamp
    )
    ct_tag = ascon.encrypt(key, ascon_nonce, plaintext, ad)
    packet = Packet(
        node_id=node_id,
        packet_type=PacketType.DATA,
        auth_level=protocol.AuthMode.NORMAL.auth_level,
        timestamp=timestamp,
        sequence_number=seq,
        nonce=nonce,
        payload=ct_tag[: protocol.TELEMETRY_LEN],
        auth_tag=ct_tag[protocol.TELEMETRY_LEN :],
    )
    packet.serialize()  # side effect: sets packet.crc
    return packet


class TestLightMode:
    def test_known_device_accepted(self):
        outcome = _engine().authenticate(_light_packet())
        assert outcome.ok

    def test_unknown_device_rejected(self):
        outcome = _engine(puf_key=None).authenticate(_light_packet())
        assert outcome.result == AuthResult.AUTH_INVALID_KEY

    def test_bad_crc_rejected(self):
        packet = _light_packet()
        packet.crc ^= 0xFFFF
        outcome = _engine().authenticate(packet)
        assert outcome.result == AuthResult.AUTH_BAD_PACKET


class TestNormalMode:
    def test_valid_ascon_tag_accepted(self):
        outcome = _engine().authenticate(_normal_packet(_KEY))
        assert outcome.ok

    def test_wrong_key_rejected(self):
        wrong_key = bytes(16)
        packet = _normal_packet(wrong_key)
        outcome = _engine().authenticate(packet)
        assert outcome.result == AuthResult.AUTH_FAIL

    def test_no_registered_key_rejected(self):
        outcome = _engine(puf_key=None).authenticate(_normal_packet(_KEY))
        assert outcome.result == AuthResult.AUTH_INVALID_KEY

    def test_tampered_ciphertext_rejected(self):
        packet = _normal_packet(_KEY)
        packet.payload = bytes([packet.payload[0] ^ 0xFF]) + packet.payload[1:]
        packet.serialize()  # re-sign the CRC over the tampered payload, isolating the ASCON check
        outcome = _engine().authenticate(packet)
        assert outcome.result == AuthResult.AUTH_FAIL


class TestFullMode:
    def test_key_exchange_then_data_packet_succeeds(self):
        engine = _engine()
        sender_keypair = ecdh.EphemeralKeyPair.generate()

        timestamp = int(time.time())
        auth_level = int(protocol.AuthMode.FULL.auth_level)
        plaintext = protocol.pack_telemetry(0.0, 0.0, 0.0)
        nonce = b"\x00" * 7 + b"\x01"
        ascon_nonce = protocol.ascon_nonce(nonce, NODE_ID, 0)
        ad = protocol.associated_data(
            version=3, node_id=NODE_ID, packet_type=int(PacketType.KEY_EXCHANGE), auth_level=auth_level, timestamp=timestamp
        )
        ct_tag = ascon.encrypt(_KEY, ascon_nonce, plaintext, ad)
        key_exchange_packet = Packet(
            node_id=NODE_ID,
            packet_type=PacketType.KEY_EXCHANGE,
            auth_level=protocol.AuthMode.FULL.auth_level,
            timestamp=timestamp,
            sequence_number=0,
            nonce=nonce,
            payload=ct_tag[: protocol.TELEMETRY_LEN] + sender_keypair.public_bytes,
            auth_tag=ct_tag[protocol.TELEMETRY_LEN :],
        )
        key_exchange_packet.serialize()

        outcome = engine.authenticate(key_exchange_packet)
        assert outcome.ok
        reply = engine.pop_pending_reply(NODE_ID)
        assert reply is not None
        assert engine.has_session(NODE_ID)

        fog_pubkey = reply.payload[protocol.TELEMETRY_LEN :]
        session_key = ecdh.derive_session_key(sender_keypair.shared_secret(fog_pubkey))

        data_timestamp = int(time.time())
        data_nonce = b"\x00" * 7 + b"\x02"
        data_ascon_nonce = protocol.ascon_nonce(data_nonce, NODE_ID, 1)
        data_ad = protocol.associated_data(
            version=3, node_id=NODE_ID, packet_type=int(PacketType.DATA), auth_level=auth_level, timestamp=data_timestamp
        )
        data_plaintext = protocol.pack_telemetry(4.3, 0.045, 0.194)
        data_ct_tag = ascon.encrypt(session_key, data_ascon_nonce, data_plaintext, data_ad)
        data_packet = Packet(
            node_id=NODE_ID,
            packet_type=PacketType.DATA,
            auth_level=protocol.AuthMode.FULL.auth_level,
            timestamp=data_timestamp,
            sequence_number=1,
            nonce=data_nonce,
            payload=data_ct_tag[: protocol.TELEMETRY_LEN],
            auth_tag=data_ct_tag[protocol.TELEMETRY_LEN :],
        )
        data_packet.serialize()
        data_outcome = engine.authenticate(data_packet)
        assert data_outcome.ok

    def test_data_packet_without_session_rejected(self):
        engine = _engine()
        packet = _normal_packet(_KEY)  # any ASCON-shaped packet, wrong mode on purpose
        packet.auth_level = protocol.AuthMode.FULL.auth_level
        packet.serialize()  # re-sign the CRC over the changed auth_level
        outcome = engine.authenticate(packet)
        assert outcome.result == AuthResult.AUTH_INVALID_KEY
