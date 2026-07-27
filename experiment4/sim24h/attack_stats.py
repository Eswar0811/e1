"""Attack-outcome aggregation for the 24h simulation's packet log.

Deliberately **not** a reuse of
:func:`experiment4.analysis_full.compute_confusion_matrix` /
:func:`~experiment4.analysis_full.compute_attack_statistics`: those derive
an attack-type label by regex-matching the ``Reason`` column (a necessary
workaround in :mod:`experiment4.runner`'s static run, which never stamped a
real attack-type column, and which cannot distinguish "Forgery" from
"Tampering" as two separate categories -- see that module's
``_classify_packets`` docstring/behavior). This 24h simulation's
:mod:`experiment4.sim24h.attacks` stamps the real, ground-truth
:class:`~experiment4.sim24h.attacks.AttackType` on every row directly, so
this module can group on it exactly rather than re-inferring it -- a
genuinely simpler computation made possible by having ground truth, not a
duplicate of the string-classification logic it replaces.
"""

from __future__ import annotations

import pandas as pd

_ATTACK_TYPES = ["Normal", "Forgery", "Replay", "Tampering"]
_INJECTED_ATTACK_TYPES = ["Forgery", "Replay", "Tampering"]
_BROWNOUT_REASON = "battery_brownout"


def _delivered(df: pd.DataFrame) -> pd.DataFrame:
    """Packets that actually reached the fog for a decision -- excludes
    battery-brownout rows, which never attempted transmission."""
    return df[df["Reason"] != _BROWNOUT_REASON]


def compute_confusion_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """Rows: actual packet category (Normal/Forgery/Replay/Tampering).
    Columns: Accepted/Rejected counts."""
    delivered = _delivered(df)
    accepted, rejected = [], []
    for attack_type in _ATTACK_TYPES:
        group = delivered[delivered["AttackType"] == attack_type]
        accepted.append(int((group["Success"] == 1).sum()))
        rejected.append(int((group["Success"] == 0).sum()))
    return pd.DataFrame({"Accepted": accepted, "Rejected": rejected}, index=_ATTACK_TYPES)


def compute_attack_summary(df: pd.DataFrame) -> pd.DataFrame:
    """One row per injected attack type (Forgery/Replay/Tampering):
    packet count, detection rate (correctly rejected), false-accept rate
    (wrongly accepted). ``false_reject_rate_pct`` is the same value on every
    row -- the rate at which *legitimate* (Normal) packets were wrongly
    rejected, which is a property of the channel/auth engine, not of any
    one attack type (mirrors ``experiment4.analysis_full.compute_attack_statistics``'s
    convention).
    """
    delivered = _delivered(df)
    normal = delivered[delivered["AttackType"] == "Normal"]
    total_normal = len(normal)
    false_reject_rate_pct = 100.0 * (normal["Success"] == 0).sum() / total_normal if total_normal else float("nan")

    rows = []
    for attack_type in _INJECTED_ATTACK_TYPES:
        group = delivered[delivered["AttackType"] == attack_type]
        total = len(group)
        rejected_mask = group["Success"] == 0
        rejected = int(rejected_mask.sum())
        accepted = int((group["Success"] == 1).sum())
        detected = group[rejected_mask]  # correctly-rejected rows -- mirrors
        # replay_eval.compute_replay_statistics's "detected rows only"
        # convention for latency/energy (what did it cost to catch this attack).
        rows.append(
            {
                "attack_type": attack_type,
                "packet_count": total,
                "detection_rate_pct": 100.0 * rejected / total if total else float("nan"),
                "false_accept_rate_pct": 100.0 * accepted / total if total else float("nan"),
                "false_reject_rate_pct": false_reject_rate_pct,
                "mean_latency_ms": float(detected["Latency_ms"].mean()) if len(detected) else float("nan"),
                "mean_energy_uj": float(detected["Energy_uJ"].mean()) if len(detected) else float("nan"),
            }
        )
    return pd.DataFrame(rows)
