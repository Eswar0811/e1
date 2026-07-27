"""Export/import ``HelperData`` in the four formats Phase D4 requires:
binary (compact, firmware-parseable), JSON (human-readable/debuggable),
a C header (compile-time embedding into firmware), and an NVS image (the
logical key/value blobs firmware would write via ``nvs_set_blob`` /
read back via ``nvs_get_blob``, namespace ``"puf"``).

The binary layout is intentionally simple (fixed-size header + flat
arrays) so it is trivial to mirror with a C struct/parser on the firmware
side; it is not an attempt to reproduce ESP-IDF's actual NVS partition
binary format, which is a page-based, checksummed, and non-trivial to
generate outside ESP-IDF itself -- see ``puf_simulation/docs/architecture.md``
for the intended firmware integration point.
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np

from puf_simulation.core.math_utils import bits_to_bytes, bytes_to_bits
from puf_simulation.core.models import EnrollmentMetadata, HelperData

_MAGIC = b"PUFH"
_VERSION = 1


def _pack_helper_bits(helper_bits: np.ndarray) -> bytes:
    return bits_to_bytes(helper_bits)


def _unpack_helper_bits(data: bytes, num_bits: int) -> np.ndarray:
    return bytes_to_bits(data, num_bits)


# --------------------------------------------------------------------------
# binary
# --------------------------------------------------------------------------
def export_binary(helper: HelperData, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ecc_name_bytes = helper.ecc_name.encode("ascii")
    meta_json = json.dumps(helper.metadata.to_dict()).encode("utf-8")
    helper_packed = _pack_helper_bits(helper.helper_bits)

    with path.open("wb") as fh:
        fh.write(_MAGIC)
        fh.write(struct.pack("<B", _VERSION))
        fh.write(struct.pack("<HH", helper.secret_length_bits, helper.codeword_length_bits))
        fh.write(struct.pack("<I", helper.positions.size))
        fh.write(struct.pack("<B", len(ecc_name_bytes)))
        fh.write(ecc_name_bytes)
        fh.write(helper.positions.astype("<u4").tobytes())
        fh.write(struct.pack("<I", len(helper_packed)))
        fh.write(helper_packed)
        fh.write(helper.secret_checksum)  # fixed 32 bytes (SHA-256)
        fh.write(struct.pack("<I", len(meta_json)))
        fh.write(meta_json)
    return path


def load_binary(path: Path) -> HelperData:
    with Path(path).open("rb") as fh:
        magic = fh.read(4)
        if magic != _MAGIC:
            raise ValueError(f"not a puf_simulation helper-data file (bad magic {magic!r})")
        (version,) = struct.unpack("<B", fh.read(1))
        if version != _VERSION:
            raise ValueError(f"unsupported helper-data version {version}")
        secret_length_bits, codeword_length_bits = struct.unpack("<HH", fh.read(4))
        (num_positions,) = struct.unpack("<I", fh.read(4))
        (name_len,) = struct.unpack("<B", fh.read(1))
        ecc_name = fh.read(name_len).decode("ascii")
        positions = np.frombuffer(fh.read(4 * num_positions), dtype="<u4").astype(np.uint32)
        (packed_len,) = struct.unpack("<I", fh.read(4))
        helper_bits = _unpack_helper_bits(fh.read(packed_len), codeword_length_bits)
        secret_checksum = fh.read(32)
        (meta_len,) = struct.unpack("<I", fh.read(4))
        meta_dict = json.loads(fh.read(meta_len).decode("utf-8"))

    return HelperData(
        positions=positions,
        helper_bits=helper_bits,
        secret_checksum=secret_checksum,
        secret_length_bits=secret_length_bits,
        codeword_length_bits=codeword_length_bits,
        ecc_name=ecc_name,
        ecc_params={},
        metadata=EnrollmentMetadata(**meta_dict),
    )


# --------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------
def _to_jsonable(helper: HelperData) -> dict[str, Any]:
    return {
        "format": "puf_simulation.helper_data.v1",
        "positions": helper.positions.tolist(),
        "helper_bits": helper.helper_bits.tolist(),
        "secret_checksum_hex": helper.secret_checksum.hex(),
        "secret_length_bits": helper.secret_length_bits,
        "codeword_length_bits": helper.codeword_length_bits,
        "ecc_name": helper.ecc_name,
        "ecc_params": helper.ecc_params,
        "metadata": helper.metadata.to_dict(),
    }


def export_json(helper: HelperData, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_to_jsonable(helper), indent=2), encoding="utf-8")
    return path


def load_json(path: Path) -> HelperData:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return HelperData(
        positions=np.array(payload["positions"], dtype=np.uint32),
        helper_bits=np.array(payload["helper_bits"], dtype=np.uint8),
        secret_checksum=bytes.fromhex(payload["secret_checksum_hex"]),
        secret_length_bits=payload["secret_length_bits"],
        codeword_length_bits=payload["codeword_length_bits"],
        ecc_name=payload["ecc_name"],
        ecc_params=payload["ecc_params"],
        metadata=EnrollmentMetadata(**payload["metadata"]),
    )


# --------------------------------------------------------------------------
# C header
# --------------------------------------------------------------------------
def export_c_header(helper: HelperData, path: Path, *, symbol_prefix: str = "puf") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    packed = _pack_helper_bits(helper.helper_bits)
    guard = f"{symbol_prefix.upper()}_HELPER_DATA_H_"

    def _u8_array(name: str, data: bytes) -> str:
        body = ", ".join(f"0x{b:02x}" for b in data)
        return f"static const uint8_t {name}[{len(data)}] = {{{body}}};"

    def _u32_array(name: str, values: np.ndarray) -> str:
        body = ", ".join(str(int(v)) for v in values)
        return f"static const uint32_t {name}[{values.size}] = {{{body}}};"

    lines = [
        f"#ifndef {guard}",
        f"#define {guard}",
        "",
        "#include <stdint.h>",
        "",
        f"/* Generated by puf_simulation.helper_data.export -- device {helper.metadata.device_id!r},"
        f" ECC={helper.ecc_name} */",
        f"#define {symbol_prefix.upper()}_SECRET_LENGTH_BITS {helper.secret_length_bits}",
        f"#define {symbol_prefix.upper()}_CODEWORD_LENGTH_BITS {helper.codeword_length_bits}",
        f"#define {symbol_prefix.upper()}_NUM_POSITIONS {helper.positions.size}",
        "",
        _u32_array(f"{symbol_prefix}_helper_positions", helper.positions),
        _u8_array(f"{symbol_prefix}_helper_bits", packed),
        _u8_array(f"{symbol_prefix}_secret_checksum", helper.secret_checksum),
        "",
        f"#endif /* {guard} */",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# NVS image (logical key/value export)
# --------------------------------------------------------------------------
NVS_NAMESPACE = "puf"


def export_nvs_image(helper: HelperData, path: Path) -> Path:
    """Write the logical NVS blobs firmware would set via ``nvs_set_blob``
    under namespace :data:`NVS_NAMESPACE`: one key per field, each a raw
    byte blob, plus a JSON index describing key -> byte length for the
    firmware-side ``nvs_get_blob`` calls.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blobs: dict[str, bytes] = {
        "positions": helper.positions.astype("<u4").tobytes(),
        "helper_bits": _pack_helper_bits(helper.helper_bits),
        "checksum": helper.secret_checksum,
        "meta": json.dumps(helper.metadata.to_dict()).encode("utf-8"),
    }
    index = {
        "namespace": NVS_NAMESPACE,
        "ecc_name": helper.ecc_name,
        "secret_length_bits": helper.secret_length_bits,
        "codeword_length_bits": helper.codeword_length_bits,
        "keys": {key: {"length_bytes": len(value), "encoding_hex": value.hex()} for key, value in blobs.items()},
    }
    path.write_text(json.dumps(index, indent=2), encoding="utf-8")
    return path
