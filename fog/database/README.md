# fog/database

SQLite persistence for every processed packet, plus export.

- `repository.py` — `PacketRepository` (connect/close, `insert`,
  `fetch_recent`, `fetch_all`, `count`, `purge_older_than`) and
  `PacketRecord` (one row: node ID, timestamp, RSSI, SNR, energy, auth
  result + reason, packet size, processing latency, sequence number, nonce,
  CRC, packet type, packet hash, ground-truth attack label). Schema and
  location come from `database.yaml`.
- `export.py` — `export_csv`/`export_json` dump the whole table.

## Example

```python
from fog.database import PacketRepository, PacketRecord, export_csv
from fog.protocol.enums import AuthResult

repo = PacketRepository(database_config)
repo.connect()
repo.insert(PacketRecord.from_packet(packet, AuthResult.AUTH_SUCCESS))
print(repo.count(), repo.fetch_recent(10))
export_csv(repo)   # writes to database.yaml's export_dir
repo.close()
```

## Tests

`fog/tests/test_database.py`
