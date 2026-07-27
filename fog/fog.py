import csv
import os
import re
import serial
import time
from datetime import datetime
import json
from typing import Any, Dict


PORT = "/dev/cu.usbserial-0001"
BAUD = 115200
ENERGY_CSV = os.path.expanduser("~/Desktop/EH_CLAP/fog/energy_log.csv")
AUTH_CSV = os.path.expanduser("~/Desktop/EH_CLAP/fog/authentication.csv")
CONFIG_FILE = os.path.expanduser("~/Desktop/EH_CLAP/config/devices.json")
PACKET_RE = re.compile(
    r"^(?P<node_id>[^,]+),"
    r"(?P<seq>\d+),"
    r"(?P<voltage>-?\d+(?:\.\d+)?),"
    r"(?P<current>-?\d+(?:\.\d+)?),"
    r"(?P<device_id>[^,]+),"
    r"(?P<auth_mode>[^,]+),"
    r"(?P<status>[^,]+)$"
)

last_seq = {}
registered_devices = {}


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

    power = round(pkt["voltage"] * abs(pkt["current"]), 3)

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

    power = round(pkt["voltage"] * abs(pkt["current"]), 3)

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

def parse_packet(payload: str):
    m = PACKET_RE.match(payload.strip())
    if not m:
        return None
    d = m.groupdict()
    return {
        "node_id": d["node_id"],
        "seq": int(d["seq"]),
        "voltage": float(d["voltage"]),
        "current": float(d["current"]),
        "device_id": d["device_id"],
        "auth_mode": d["auth_mode"],
        "status": d["status"],
    }

def expected_mode(voltage: float) -> str:
    if voltage >= 4.00:
        return "FULL"
    if voltage >= 3.70:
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

    # Energy-aware authentication check
    exp = expected_mode(voltage)
    if mode != exp:
        return "NACK", f"MODE_MISMATCH_EXPECT_{exp}"

    # Update last valid sequence number
    last_seq[node] = seq

    return "ACK", f"OK_{exp}"

def load_devices():
    global registered_devices

    if not os.path.exists(CONFIG_FILE):
        print(f"ERROR: {CONFIG_FILE} not found.")
        exit(1)

    with open(CONFIG_FILE, "r") as f:
        data = json.load(f)

    registered_devices = {}

    for dev in data["devices"]:
        registered_devices[dev["device_id"]] = {
            "node": dev["node"],
            "status": dev["status"]
        }

    print("--------------------------------")
    print("Registered Devices")
    print("--------------------------------")

    for device_id, info in registered_devices.items():
        print(f"{info['node']} -> {device_id} ({info['status']})")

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

    full_count = 0
    normal_count = 0
    light_count = 0

    latencies = []
    last_reported_mode = None

    try:
        while True:
            line = ser.readline().decode("utf-8", errors="ignore").strip()
            if not line:
                continue

            print(line)

            if line.startswith("Message : "):
                payload = line.replace("Message : ", "", 1).strip()
                current["payload"] = payload
                recv_ts = datetime.now().isoformat(timespec="seconds")

                parsed = parse_packet(payload)
                if parsed:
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
                else:
                    print("Packet parse failed.")
                    print(f"Raw payload: {payload!r}")
                    send_response(ser, "NACK", "UNKNOWN", 0, "PARSE_FAIL")

                current = {"payload": None, "rssi": None, "snr": None, "length": None}

            elif line.startswith("RSSI"):
                try:
                    current["rssi"] = int(line.split(":")[1].strip())
                except:
                    current["rssi"] = None

            elif line.startswith("SNR"):
                try:
                    current["snr"] = int(line.split(":")[1].strip())
                except:
                    current["snr"] = None

            elif line.startswith("Length"):
                try:
                    current["length"] = int(line.split(":")[1].strip())
                except:
                    current["length"] = None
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
        print(f"Mode FULL        : {full_count}")
        print(f"Mode NORMAL      : {normal_count}")
        print(f"Mode LIGHT       : {light_count}")
        print(f"Average Latency  : {avg_latency} ms")
        print("=============================")

if __name__ == "__main__":
    main()