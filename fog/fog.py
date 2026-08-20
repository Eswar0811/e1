import csv
import os
import re
import struct
import sys
import serial
import time
from datetime import datetime
import json
from typing import Any, Dict

# Allow `experiment4` (a sibling top-level package) to be imported whether
# this file is run as `python fog/fog.py` (which would otherwise only put
# fog/ on sys.path) or as `python -m fog.fog` from the repo root.
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


PORT = os.environ.get("EHCLAP_FOG_PORT", "/dev/cu.usbserial-4")  # override: EHCLAP_FOG_PORT=/dev/ttyUSB0 (or COM5, etc.)
BAUD = 115200
# Repo-relative -- configs/devices.json lives in this repo (not a separate
# ~/Desktop/EH_CLAP checkout), and outputs are written back into it so
# results stay next to the code that produced them regardless of machine.
ENERGY_CSV = os.path.join(_REPO_ROOT, "fog", "results", "energy_log.csv")
AUTH_CSV = os.path.join(_REPO_ROOT, "fog", "results", "authentication.csv")
CONFIG_FILE = os.path.join(_REPO_ROOT, "configs", "devices.json")

# EH-CLAP v3 binary wire format (firmware/sender_exp4/exp4_wire.h /
# fog/protocol/packet.py), all big-endian:
#   version(1) node_id(2) packet_type(1) auth_level(1) timestamp(4)
#   sequence_number(4) nonce(8) rssi(2,signed) snr(2,signed)
#   payload_length(2) payload(N) auth_tag(16) crc16(2)
_HEADER = struct.Struct(">BHBBII8shhH")
_TRAILER = struct.Struct(">16sH")
_PAYLOAD_LEN_OFFSET = 25  # version+node_id+packet_type+auth_level+timestamp+seq+nonce+rssi+snr
_MAX_PAYLOAD_LEN = 96  # EXP4_MAX_PAYLOAD_LEN in exp4_wire.h
PROTOCOL_VERSION = 3
EXPECTED_WIRE_LEN = 57  # header(27) + telemetry payload(12) + auth_tag(16) + crc16(2)
MESSAGE_PREFIX = b"Message : "

# gateway_exp4.ino's GW_LOG(...) is #defined as Serial.printf(...) -- the
# same USB Serial that carries "Message : <raw bytes>" frames to this
# script, even though that file's own header comment says debug logging
# belongs on a separate UART. Until that's fixed firmware-side, lines like
# "uplink: 57 bytes, rssi=-35 snr=12" arrive interleaved with binary frames
# on the one connection this script reads.
UPLINK_RE = re.compile(r"uplink:\s*(\d+)\s*bytes,\s*rssi=(-?\d+)\s*snr=(-?\d+)")

# fog.protocol.enums.AuthLevel's Experiment-4 tier
AUTH_LEVEL_NAMES = {
    0x10: "FULL",    # PUF_ECDH_ASCON
    0x11: "NORMAL",  # PUF_ASCON
    0x12: "LIGHT",   # LIGHTWEIGHT
}

# Telemetry payload format for every mode (12-byte >fff: voltage_v,
# current_a, power_w) is defined by experiment4/protocol.py -- the same
# TELEMETRY_STRUCT experiment4.auth_engine.Experiment4AuthEngine already
# uses to verify real ASCON-128 tags (tested against real Count=1/401 KAT
# vectors in experiment4/tests/test_ascon.py), and byte-swapped-to-BE by
# firmware/sender_exp4/packet.cpp's build_and_stash()/encrypt_telemetry() to
# match it exactly. Reused here rather than reimplemented.
try:
    from experiment4 import protocol as exp4_protocol
    from experiment4.crypto import ascon as exp4_ascon

    EXP4_CRYPTO_AVAILABLE = True
except ImportError:
    EXP4_CRYPTO_AVAILABLE = False

# FULL-mode telemetry is ASCON-128 ciphertext under an ECDH-derived session
# key -- *in principle*. Tracing firmware/sender_exp4/sender_exp4.ino found
# that ensure_full_session() (the ECDH handshake that would derive
# state.session_key) is defined but never called anywhere in that file, and
# the guard that was clearly meant to enforce it (`#if ENABLE_AUTH` /
# `fullSessionEstablished`) references a macro that's never #defined and a
# variable name that doesn't match `state`'s actual field, so it compiles
# out as dead code. exp4_state_init()'s memset() zero-initializes the whole
# state struct and nothing ever sets session_key afterward -- so, against
# THIS firmware, FULL-mode packets are encrypted under 16 zero bytes, not a
# real session key. This constant decodes them correctly today; it will
# need to become a real per-node ECDH session key (established by handling
# the sender's KEY_EXCHANGE packet and replying with the fog's own
# ephemeral public key -- see experiment4.auth_engine's
# _authenticate_full_key_exchange() for the reference sequence) the moment
# that firmware bug is fixed. Not implemented here -- out of scope for a
# telemetry-display fix.
_FULL_MODE_ZERO_SESSION_KEY = b"\x00" * 16

# NORMAL-mode telemetry is ASCON-128 under state.puf_key -- a real per-device
# secret reconstructed on-device from actual SRAM PUF entropy plus the
# enrolled helper data baked into firmware/sender_exp4/provisioning_data.h.
# That key is not derivable remotely -- that's the whole point of a PUF --
# so it's provisioned once, offline: flash sender_exp4.ino, let it print the
# reconstructed key once over serial at boot (see the NODE<id> PUF KEY block
# added next to puf_reconstruct_key()'s call site), then copy that hex string
# into this device's "puf_key" field in config/devices.json. Devices without
# a "puf_key" entry there still decode as None -- see decrypt_normal_telemetry().

last_seq = {}
registered_devices = {}
node_to_device = {}


def normalize_signal(value):
    return value if value is not None else "None"

def ensure_csv():

    os.makedirs(os.path.dirname(ENERGY_CSV), exist_ok=True)
    os.makedirs(os.path.dirname(AUTH_CSV), exist_ok=True)

    if not os.path.exists(ENERGY_CSV):
        with open(ENERGY_CSV, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp",
                "node_id",
                "seq",
                "voltage",
                "current",
                "power_mW",
                "auth_mode"
            ])

    if not os.path.exists(AUTH_CSV):
        with open(AUTH_CSV, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp",
                "node_id",
                "seq",
                "device_id",
                "voltage",
                "current",
                "power_mW",
                "auth_mode",
                "decision",
                "reason",
                "rssi",
                "snr",
                "latency_ms"
            ])

def append_energy(pkt, ts):

    power = round(pkt["voltage"] * abs(pkt["current"]), 3) if pkt["voltage"] is not None else None

    with open(ENERGY_CSV, "a", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            ts,
            pkt["node_id"],
            pkt["seq"],
            pkt["voltage"],
            pkt["current"],
            power,
            pkt["auth_mode"]
        ])
        f.flush()


def append_auth(pkt, ts, decision, reason, rssi, snr, latency_ms):

    power = round(pkt["voltage"] * abs(pkt["current"]), 3) if pkt["voltage"] is not None else None

    with open(AUTH_CSV, "a", newline="") as f:
        writer = csv.writer(f)

        writer.writerow([

            ts,
            pkt["node_id"],
            pkt["seq"],
            pkt["device_id"],
            pkt["voltage"],
            pkt["current"],
            power,
            pkt["auth_mode"],
            decision,
            reason,
            normalize_signal(rssi),
            normalize_signal(snr),
            latency_ms
        ])
        f.flush()

def crc16_ccitt(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) -- matches
    fog/protocol/crc.py's crc16_ccitt() / exp4_wire.h's exp4_crc16_ccitt()."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def decrypt_full_telemetry(payload, auth_tag, nonce, node_id, seq, version, packet_type, auth_level, timestamp):
    """Decrypts a FULL-mode telemetry payload, returning ``(voltage, current)``
    or ``(None, None)`` if crypto support isn't available or the ASCON tag
    doesn't verify (see this module's _FULL_MODE_ZERO_SESSION_KEY comment
    for why the all-zero key is the correct one against the current
    firmware). Mirrors experiment4.auth_engine.Experiment4AuthEngine.
    _verify_ascon_telemetry()'s nonce/AD construction exactly, since both
    sides must derive byte-identical values.
    """
    if not EXP4_CRYPTO_AVAILABLE or len(payload) < exp4_protocol.TELEMETRY_LEN:
        return None, None

    ascon_nonce = exp4_protocol.ascon_nonce(nonce, node_id, seq)
    ad = exp4_protocol.associated_data(
        version=version,
        node_id=node_id,
        packet_type=packet_type,
        auth_level=auth_level,
        timestamp=timestamp,
    )

    try:
        plaintext = exp4_ascon.decrypt(_FULL_MODE_ZERO_SESSION_KEY, ascon_nonce, payload + auth_tag, ad)
    except exp4_ascon.AsconError as exc:
        print(f"FULL-mode telemetry decrypt failed (ASCON tag mismatch): {exc}")
        return None, None

    voltage, current, _power = exp4_protocol.unpack_telemetry(plaintext)
    return voltage, current


def decrypt_normal_telemetry(payload, auth_tag, nonce, node_id, seq, version, packet_type, auth_level, timestamp, key):
    """Decrypts a NORMAL-mode telemetry payload under a real per-device PUF
    key, returning ``(voltage, current)`` or ``(None, None)`` if crypto
    support isn't available, no key is provisioned for this device (`key`
    is None), or the ASCON tag doesn't verify. Same nonce/AD construction as
    decrypt_full_telemetry() -- only the key differs. `key` is this
    device's "puf_key" from config/devices.json, obtained once via the
    NODE<id> PUF KEY serial printout added next to sender_exp4.ino's
    puf_reconstruct_key() call (see this module's header comment).
    """
    if not EXP4_CRYPTO_AVAILABLE or key is None or len(payload) < exp4_protocol.TELEMETRY_LEN:
        return None, None

    ascon_nonce = exp4_protocol.ascon_nonce(nonce, node_id, seq)
    ad = exp4_protocol.associated_data(
        version=version,
        node_id=node_id,
        packet_type=packet_type,
        auth_level=auth_level,
        timestamp=timestamp,
    )

    try:
        plaintext = exp4_ascon.decrypt(key, ascon_nonce, payload + auth_tag, ad)
    except exp4_ascon.AsconError as exc:
        print(f"NORMAL-mode telemetry decrypt failed (ASCON tag mismatch): {exc}")
        return None, None

    voltage, current, _power = exp4_protocol.unpack_telemetry(plaintext)
    return voltage, current


def parse_binary_packet(raw_packet: bytes):
    """Decodes one EH-CLAP v3 binary frame (see firmware/sender_exp4/exp4_wire.h
    and fog/protocol/packet.py -- both define the identical byte-for-byte
    layout this unpacks).

    Telemetry (voltage/current/power, big-endian floats) is readable in
    cleartext for LIGHT-mode packets, and decryptable for FULL-mode packets
    (see decrypt_full_telemetry()'s docstring for the zero-key caveat).
    NORMAL-mode telemetry decrypts only for devices with a "puf_key"
    provisioned in config/devices.json (see this module's header comment
    for how to obtain one); otherwise voltage/current stay None.
    make_decision() and the CSV writers below treat None as "can't
    independently verify," not as an error.
    """
    if len(raw_packet) < _HEADER.size + _TRAILER.size:
        return None

    try:
        (
            version,
            node_id,
            packet_type,
            auth_level,
            timestamp,
            seq,
            nonce,
            rssi_raw,
            snr_raw,
            payload_len,
        ) = _HEADER.unpack_from(raw_packet, 0)
    except struct.error:
        return None

    offset = _HEADER.size
    if len(raw_packet) != offset + payload_len + _TRAILER.size:
        return None

    payload = raw_packet[offset : offset + payload_len]
    auth_tag, crc = _TRAILER.unpack_from(raw_packet, offset + payload_len)

    if version != PROTOCOL_VERSION:
        return None

    auth_mode = AUTH_LEVEL_NAMES.get(auth_level)
    if auth_mode is None:
        return None

    status = "OK" if crc16_ccitt(raw_packet[:-2]) == crc else "BAD_CRC"

    node_label = f"NODE{node_id:02d}"
    device_id = node_to_device.get(node_label, "UNKNOWN")

    voltage = current = None
    if auth_mode == "LIGHT" and payload_len >= 12:
        voltage, current, _power = struct.unpack(">fff", payload[:12])
    elif auth_mode == "FULL":
        voltage, current = decrypt_full_telemetry(
            payload, auth_tag, nonce, node_id, seq, version, packet_type, auth_level, timestamp
        )
    elif auth_mode == "NORMAL":
        puf_key = registered_devices.get(device_id, {}).get("puf_key")
        voltage, current = decrypt_normal_telemetry(
            payload, auth_tag, nonce, node_id, seq, version, packet_type, auth_level, timestamp, puf_key
        )

    return {
        "node_id": node_label,
        "seq": seq,
        "voltage": voltage,
        "current": current,
        "device_id": device_id,
        "auth_mode": auth_mode,
        "status": status,
    }


def next_unit(buffer: bytearray):
    """Pulls one complete unit off the front of `buffer` in place: either
    ("frame", raw_packet_bytes) for one full EH-CLAP wire frame, or
    ("line", raw_line_bytes) for a plain debug/log line. Returns None if
    `buffer` doesn't hold a complete unit yet -- the caller should read more
    bytes and try again.

    This can't be readline()-per-line: the gateway writes a binary frame's
    raw bytes onto the same Serial as its debug logging (see this module's
    UPLINK_RE comment), and those raw bytes can themselves contain a 0x0A
    byte, which would truncate a naive line-based read mid-frame. Instead,
    once the "Message : " marker is seen, the frame's own payload_length
    field (byte offset _PAYLOAD_LEN_OFFSET within the fixed header) is read
    to compute the exact frame length, and exactly that many bytes are
    consumed regardless of what values they contain.
    """
    msg_idx = buffer.find(MESSAGE_PREFIX)
    nl_idx = buffer.find(b"\n")

    if msg_idx != -1 and (nl_idx == -1 or msg_idx <= nl_idx):
        if msg_idx > 0:
            # Debug text queued ahead of the marker -- surface it as its own line.
            line = bytes(buffer[:msg_idx])
            del buffer[:msg_idx]
            return ("line", line)

        frame_start = len(MESSAGE_PREFIX)
        if len(buffer) < frame_start + _HEADER.size:
            return None  # not even the fixed header has arrived yet

        payload_len = int.from_bytes(
            buffer[frame_start + _PAYLOAD_LEN_OFFSET : frame_start + _PAYLOAD_LEN_OFFSET + 2],
            "big",
        )
        if payload_len > _MAX_PAYLOAD_LEN:
            # Implausible length -- "Message : " matched inside noise, not a
            # real marker. Drop just the marker and keep scanning instead of
            # waiting forever for bytes that will never complete a frame.
            del buffer[:frame_start]
            return None

        frame_len = _HEADER.size + payload_len + _TRAILER.size
        if len(buffer) < frame_start + frame_len:
            return None  # header's here, still waiting on payload/trailer

        raw_packet = bytes(buffer[frame_start : frame_start + frame_len])
        del buffer[: frame_start + frame_len]
        while buffer[:1] in (b"\r", b"\n"):
            del buffer[:1]
        return ("frame", raw_packet)

    if nl_idx != -1:
        line = bytes(buffer[:nl_idx])
        del buffer[: nl_idx + 1]
        return ("line", line)

    return None



# Must match configs/experiment4.yaml's thresholds.low_threshold/high_threshold
# and firmware/sender_exp4/sender_exp4.ino's LOW_THRESHOLD_V/HIGH_THRESHOLD_V
# (3.40 / 4.20) -- NOT firmware/experiment5_sender.ino's selectAuthMode()
# (4.00 / 3.70), which is that file's own on-device *display-only* estimate
# for a different experiment and was never meant to be a source of truth.
# Mismatched thresholds here silently turned every real NORMAL-mode packet
# in [3.40, 3.70) and [4.00, 4.20) into a false MODE_MISMATCH NACK.
LOW_THRESHOLD_V = 3.40
HIGH_THRESHOLD_V = 4.20


def expected_mode(voltage: float) -> str:
    if voltage >= HIGH_THRESHOLD_V:
        return "FULL"
    if voltage >= LOW_THRESHOLD_V:
        return "NORMAL"
    return "LIGHT"


def make_decision(pkt):

    device_id = pkt["device_id"]

    # Check whether the device is registered
    if device_id not in registered_devices:
        return "NACK", "UNKNOWN_DEVICE"

    # Check whether the device is active
    if registered_devices[device_id]["status"] != "ACTIVE":
        return "NACK", "DEVICE_DISABLED"

    node = pkt["node_id"]
    seq = pkt["seq"]
    voltage = pkt["voltage"]
    mode = pkt["auth_mode"]

    # Replay protection
    if node in last_seq and seq <= last_seq[node]:
        return "NACK", "REPLAY"

    # Packet status check
    if pkt["status"] != "OK":
        return "NACK", "BAD_STATUS"

    # Cryptographic tamper/forgery detection. FULL/NORMAL telemetry is
    # ASCON-128 AEAD; decrypt_full_telemetry()/decrypt_normal_telemetry()
    # return voltage=None precisely when the tag failed to verify (crypto
    # support is available and every registered device has a puf_key here,
    # so this isn't a setup gap -- see this module's header comment). This
    # is the check that was missing: a forged/tampered FULL or NORMAL
    # packet with a recomputed CRC would otherwise sail through every check
    # below and get ACK'd despite the AEAD tag not verifying.
    if mode in ("FULL", "NORMAL") and voltage is None:
        return "NACK", "TAG_VERIFY_FAIL"

    # Energy-aware authentication check -- only possible when telemetry is
    # readable in cleartext (LIGHT mode). FULL/NORMAL encrypt it, so there's
    # no voltage to check the declared mode against here; trust auth_level.
    if voltage is not None:
        exp = expected_mode(voltage)
        if mode != exp:
            return "NACK", f"MODE_MISMATCH_EXPECT_{exp}"

    # Update last valid sequence number
    last_seq[node] = seq

    return "ACK", f"OK_{mode}"

def load_devices():
    global registered_devices, node_to_device

    if not os.path.exists(CONFIG_FILE):
        print(f"ERROR: {CONFIG_FILE} not found.")
        exit(1)

    with open(CONFIG_FILE, "r") as f:
        data = json.load(f)

    registered_devices = {}
    node_to_device = {}

    for dev in data["devices"]:
        puf_key_hex = dev.get("puf_key")
        registered_devices[dev["device_id"]] = {
            "node": dev["node"],
            "status": dev["status"],
            "puf_key": bytes.fromhex(puf_key_hex) if puf_key_hex else None,
        }
        node_to_device[dev["node"]] = dev["device_id"]

    print("--------------------------------")
    print("Registered Devices")
    print("--------------------------------")

    for device_id, info in registered_devices.items():
        key_note = "puf_key provisioned" if info["puf_key"] is not None else "no puf_key"
        print(f"{info['node']} -> {device_id} ({info['status']}, {key_note})")

    print("--------------------------------")

def send_response(ser, decision, node_id, seq, reason):
    line = f"{decision},{node_id},{seq},{reason}\n"
    ser.write(line.encode("utf-8"))
    ser.flush()
    print(f"Fog -> Gateway: {line.strip()}")

def main():
    ensure_csv()
    load_devices()

    print("===================================")
    print(" EH-CLAP Fog Node Started")
    print("===================================")
    print(f"Listening on {PORT} @ {BAUD}")

    if EXP4_CRYPTO_AVAILABLE:
        print("FULL-mode telemetry : decodable (zero-key, see _FULL_MODE_ZERO_SESSION_KEY comment)")
    else:
        print("FULL-mode telemetry : NOT decodable -- `experiment4` package not importable")
        print("  (run this as `python -m fog.fog` from the repo root, or set PYTHONPATH to it)")
    if any(info["puf_key"] is not None for info in registered_devices.values()):
        print("NORMAL-mode telemetry : decodable for devices with a provisioned puf_key")
    else:
        print("NORMAL-mode telemetry : NOT decodable -- no provisioned PUF key on file for any device")

    try:
        ser = serial.Serial(PORT, BAUD, timeout=1)
    except serial.SerialException as e:
        print(f"Unable to open serial port {PORT}")
        print(e)
        return

    ser.reset_input_buffer()
    ser.reset_output_buffer()

    current: Dict[str, Any] = {"payload": None, "rssi": None, "snr": None, "length": None}

    total_packets = 0
    ack_packets = 0
    nack_packets = 0
    replay_packets = 0
    unknown_device = 0
    bad_status = 0
    mode_mismatch = 0
    tag_verify_fail = 0

    full_count = 0
    normal_count = 0
    light_count = 0

    latencies = []
    last_reported_mode = None

    buffer = bytearray()

    try:
        while True:
            chunk = ser.read(max(1, ser.in_waiting))
            if chunk:
                buffer.extend(chunk)

            while True:
                unit = next_unit(buffer)
                if unit is None:
                    break
                kind, data = unit

                if kind == "line":
                    try:
                        line = data.decode("utf-8").strip()
                    except UnicodeDecodeError:
                        line = data.hex()

                    if not line:
                        continue

                    print(line)

                    # gateway_exp4.ino's debug log line, see UPLINK_RE's comment above.
                    m = UPLINK_RE.search(line)
                    if m:
                        current["length"] = int(m.group(1))
                        current["rssi"] = int(m.group(2))
                        current["snr"] = int(m.group(3))
                    continue

                # kind == "frame"
                raw_packet = data
                recv_ts = datetime.now().isoformat(timespec="seconds")

                print(f"Message : <{len(raw_packet)} bytes>")

                if len(raw_packet) != EXPECTED_WIRE_LEN:
                    print(f"Invalid packet length: {len(raw_packet)}")
                    send_response(ser, "NACK", "UNKNOWN", 0, "BAD_LENGTH")
                    current = {"payload": None, "rssi": current["rssi"], "snr": current["snr"], "length": current["length"]}
                    continue

                parsed = parse_binary_packet(raw_packet)

                if parsed is None:
                    print("Packet parse failed.")
                    print("Payload (hex):", raw_packet.hex())
                    send_response(ser, "NACK", "UNKNOWN", 0, "PARSE_FAIL")
                    current = {"payload": None, "rssi": current["rssi"], "snr": current["snr"], "length": current["length"]}
                    continue

                current["payload"] = raw_packet.hex()
                total_packets += 1

                if last_reported_mode is not None and parsed["auth_mode"] != last_reported_mode:
                    print(f"[MODE TRANSITION] {last_reported_mode} -> {parsed['auth_mode']}")
                last_reported_mode = parsed["auth_mode"]

                start = time.perf_counter()
                decision, reason = make_decision(parsed)
                latency_ms = round((time.perf_counter() - start) * 1000, 3)
                latencies.append(latency_ms)

                ts = datetime.now().isoformat(timespec="seconds")

                print("\n--- EH-CLAP Parsed Packet ---")
                print(f"Node ID   : {parsed['node_id']}")
                print(f"Seq       : {parsed['seq']}")
                print(f"Voltage   : {parsed['voltage']}")
                print(f"Current   : {parsed['current']}")
                print(f"Device ID : {parsed['device_id']}")
                print(f"Auth Mode : {parsed['auth_mode']}")
                print(f"Status    : {parsed['status']}")
                print(f"Decision  : {decision} ({reason})")
                print(f"RSSI      : {current['rssi']}")
                print(f"SNR       : {current['snr']}")
                print(f"Recv Time : {recv_ts}")
                print(f"Latency   : {latency_ms} ms")
                print("------------------------------\n")

                append_energy(parsed, ts)

                append_auth(
                    parsed,
                    ts,
                    decision,
                    reason,
                    current["rssi"],
                    current["snr"],
                    latency_ms
                )
                send_response(ser, decision, parsed["node_id"], parsed["seq"], reason)

                if decision == "ACK":
                    ack_packets += 1
                    if parsed["auth_mode"] == "FULL":
                        full_count += 1
                    elif parsed["auth_mode"] == "NORMAL":
                        normal_count += 1
                    elif parsed["auth_mode"] == "LIGHT":
                        light_count += 1
                else:
                    nack_packets += 1
                    if reason == "REPLAY":
                        replay_packets += 1
                    elif reason == "UNKNOWN_DEVICE":
                        unknown_device += 1
                    elif reason == "BAD_STATUS":
                        bad_status += 1
                    elif reason.startswith("MODE_MISMATCH"):
                        mode_mismatch += 1
                    elif reason == "TAG_VERIFY_FAIL":
                        tag_verify_fail += 1

                current = {"payload": None, "rssi": None, "snr": None, "length": None}
    except KeyboardInterrupt:
        print("\nStopping Fog Node...")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
    finally:
        ser.close()

        avg_latency = round(sum(latencies) / len(latencies), 3) if latencies else 0

        print("=============================")
        print("Experiment 4 Summary")
        print("=============================")
        print(f"Packets Received : {total_packets}")
        print(f"ACK              : {ack_packets}")
        print(f"NACK             : {nack_packets}")
        print(f"  Replay         : {replay_packets}")
        print(f"  Unknown Device : {unknown_device}")
        print(f"  Bad Status     : {bad_status}")
        print(f"  Mode Mismatch  : {mode_mismatch}")
        print(f"  Tag Verify Fail: {tag_verify_fail}")
        print(f"Mode FULL        : {full_count}")
        print(f"Mode NORMAL      : {normal_count}")
        print(f"Mode LIGHT       : {light_count}")
        print(f"Average Latency  : {avg_latency} ms")
        print("=============================")

if __name__ == "__main__":
    main()