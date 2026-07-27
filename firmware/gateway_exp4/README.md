# Experiment 4 hardware-validation gateway (`gateway_exp4`)

A dumb relay, on purpose: receives EH-CLAP v3 frames over LoRa from
`sender_exp4`, stamps them with this hop's measured RSSI/SNR, and forwards
them to the fog PC over USB serial -- then relays whatever the fog replies
with (ACK/NACK/...) back to the sender over LoRa. It never parses
`packet_type`/`auth_level`/payload and makes no authentication or replay
decision, per the brief ("Gateway only forwards packets"). This is the
firmware-side counterpart of `experiment4.gateway.Gateway` (the
software-only path's gateway simulation) -- same behavior, real radio.

## Files

| File               | Role |
|----------------------|--------|
| `gateway_exp4.ino`   | LoRa RX/TX orchestration, serial round-trip to the fog. |
| `forwarder.h/.cpp`   | Link-quality annotation + crc16 refresh. |
| `packet_wire.h`      | Just the byte offsets + crc16 the gateway needs -- not a copy of the full packet encoder (the gateway never builds or parses a whole packet). |

## Wiring / topology

```
sender_exp4  --LoRa (SX1262, 915 MHz)-->  gateway_exp4  --USB serial-->  fog (PC, fog/fog.py)
sender_exp4  <--LoRa---------------------  gateway_exp4  <--USB serial--  fog
```

`gateway_exp4`'s USB serial port is what `fog/fog.py`'s `PORT` points at.
The link is the line-based text protocol `fog.py` implements: an uplink
frame goes out as `Message : <payload>\n`, and the fog replies with one
`DECISION,node_id,seq,reason\n` line (`fog.py`'s `send_response()`).
`fog.py` only acts on lines starting with `Message : `, `RSSI`, `SNR`, or
`Length`, printing anything else -- so boot/debug logging (`GW_LOG`,
gated by `GW_DEBUG_ENABLED` in `gateway_exp4.ino`) can safely share this
same `Serial` connection instead of needing a second UART.

## Build

Same as `sender_exp4`: open `gateway_exp4.ino` directly in Arduino IDE
(board: "Heltec WiFi LoRa 32(V3)"), or `pio run` from this directory
(`platformio.ini`'s `src_dir = .` builds this folder's files directly, no
duplicated copies). No INA219/PUF/OLED libraries are needed on this board.

## Behavior

1. Frame arrives over LoRa (`OnRxDone`, capturing the SX1262's own
   RSSI/SNR reading for this hop).
2. `exp4_gateway_annotate_link_quality()` overwrites the frame's rssi/snr
   fields and refreshes its crc16 (a hop-local check that covers rssi/snr;
   the auth_tag is untouched -- it's computed over
   `Packet.signing_bytes()`, which deliberately excludes rssi/snr, see
   `fog/protocol/packet.py`).
3. The annotated frame is written to `Serial` as `Message : <payload>\n`,
   exactly as `fog.py` expects.
4. The gateway waits up to `FOG_REPLY_TIMEOUT_MS` for the fog's
   `DECISION,node_id,seq,reason\n` reply line (`fog.py`'s
   `send_response()`) and relays it as text over LoRa back to the sender
   if one arrives.

Frames too short to contain a valid header+trailer are dropped without
being forwarded -- not an authentication decision, just malformed-frame
handling identical in spirit to a real radio driver discarding a garbled
receive.
