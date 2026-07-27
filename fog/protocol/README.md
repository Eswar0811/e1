# fog/protocol

The wire format everything else agrees on: enums, CRC, the `Packet`
dataclass, and ACK generation.

- `enums.py` — `PacketType`, `AuthLevel`, `AuthResult`, `AuthState`, `ParserFormat`
- `crc.py` — CRC-16/CCITT-FALSE
- `packet.py` — `Packet`: `serialize`/`deserialize` (binary), `toJSON`/`fromJSON`,
  `validate`, `calculateCRC`/`verifyCRC`, `signing_bytes` (the HMAC-covered
  region), `prettyPrint`, `hexDump`
- `ack.py` — `AckGenerator`: maps an `AuthResult` to a response `PacketType`
  (`ACK` / `NACK` / `RETRY` / `AUTH_FAILURE` / `REPLAY_DETECTED` / `BAD_CRC` /
  `INVALID_PACKET`) and builds the response packet

See [`fog/docs/architecture.md`](../docs/architecture.md) for the full byte
layout.

## Example

```python
from fog.protocol.packet import Packet
from fog.protocol.enums import PacketType, AuthLevel
import time

p = Packet(
    node_id=1, packet_type=PacketType.DATA, auth_level=AuthLevel.HMAC_SHA256,
    timestamp=int(time.time()), sequence_number=1, nonce=b"12345678",
    payload=b"hello",
)
raw = p.serialize()               # binary wire format
restored = Packet.deserialize(raw)
assert restored.verifyCRC()
print(p.prettyPrint())
print(p.hexDump())
```

## Tests

`fog/tests/test_packet.py`, `fog/tests/test_ack.py`
