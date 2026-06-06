from __future__ import annotations

from optionedge_ai.data.live_snapshot_provider import DataQualityReport, LiveSnapshotBundle


class DataQualityChecker:
    def assert_approved(self, bundle: LiveSnapshotBundle) -> tuple[bool, list[str]]:
        dq: DataQualityReport = bundle.data_quality
        reasons: list[str] = []
        reasons.extend(dq.fatal)
        reasons.extend([f"missing:{x}" for x in dq.missing_fields])
        reasons.extend([f"stale_symbol:{x}" for x in getattr(dq, "stale_symbols", []) or []])
        if not bundle.option_rows:
            reasons.append("empty_option_chain")
        gate = getattr(dq, "source", "UNKNOWN")
        if getattr(dq, "feed_age_seconds", 0.0) and getattr(dq, "feed_age_seconds", 0.0) >= 999999.0:
            reasons.append(f"feed_timestamp_missing_or_unparseable:{gate}")
        return dq.approved and not reasons, reasons or ["Data quality approved"]
