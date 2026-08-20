#!/usr/bin/env python3
"""Generate ehclap_results_manifest.txt: path, size, sha256, one-line description.

Run from inside ehclap_results/. Descriptions come from a small set of
filename/extension rules -- good enough for a manifest, not a substitute
for the per-experiment reports.
"""
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "ehclap_results_manifest.txt")
SKIP_NAMES = {"ehclap_results_manifest.txt", ".build_manifest.py"}


def describe(rel_path: str) -> str:
    name = os.path.basename(rel_path)
    lower = rel_path.lower()
    if name.endswith("_summary.json"):
        return "Machine-readable per-experiment summary"
    if name == "README.md":
        return "Archive navigation / source-mapping guide"
    if name == "EHCLAP_FINAL_SUMMARY.md":
        return "Cross-experiment narrative summary"
    if name == "experiment_status.csv":
        return "One-row-per-experiment status table"
    if name == "STATUS.md":
        return "In-progress status note"
    if "/raw/" in lower or lower.endswith((".iq",)):
        return "Raw captured data (unmodified source measurement)"
    if "/plots/" in lower and name.endswith(".png"):
        return "Generated figure"
    if "report" in lower and name.endswith(".md"):
        return "Experiment report"
    if "/analysis/" in lower or "/processed/" in lower or "/outputs/" in lower:
        return "Derived analysis/results table"
    if "/inputs/" in lower:
        return "Simulation input data"
    if name.endswith(".csv"):
        return "Data table"
    if name.endswith(".json"):
        return "Structured data"
    if name.endswith(".md"):
        return "Documentation"
    return "File"


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    entries = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn in SKIP_NAMES or fn.startswith("."):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT)
            size = os.path.getsize(full)
            digest = sha256_of(full)
            entries.append((rel, size, digest, describe(rel)))

    with open(OUT, "w") as out:
        out.write("EH-CLAP RESULTS ARCHIVE MANIFEST\n")
        out.write("=" * 60 + "\n")
        out.write(f"Total files: {len(entries)}\n")
        out.write(f"Total size: {sum(e[1] for e in entries):,} bytes\n\n")
        for rel, size, digest, desc in entries:
            out.write(f"path: {rel}\n")
            out.write(f"size_bytes: {size}\n")
            out.write(f"sha256: {digest}\n")
            out.write(f"description: {desc}\n\n")

    print(f"Wrote {len(entries)} entries to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
