from __future__ import annotations

from app.db.connection import connect
from app.db.validation import CHECKS, run_checks

SUMMARY_TABLES = [
    ("Advertisers", "pi_v2_advertisers"),
    ("Campaigns", "pi_v2_campaigns"),
    ("Topics", "pi_v2_topics"),
    ("Landing Pages", "pi_v2_landing_pages"),
    ("Stories", "pi_v2_stories"),
    ("Publications", "pi_v2_story_publications"),
    ("Gallery Assets", "pi_v2_assets"),
]

ORPHAN_CHECK_NAMES = frozenset(name for name in CHECKS if name.startswith("orphan_"))


def database_summary() -> dict[str, object]:
    with connect() as conn:
        counts = {
            label: int(conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"])
            for label, table in SUMMARY_TABLES
        }
        checks = run_checks(conn)

    return {
        "ok": all(value == 0 for value in checks.values()),
        "counts": counts,
        "checks": checks,
        "orphan_rows": {name: checks[name] for name in ORPHAN_CHECK_NAMES},
    }


def _summary_line(label: str, count: int) -> str:
    return f"{label} {'.' * max(3, 23 - len(label))} {count}"


def format_database_summary(summary: dict[str, object]) -> str:
    counts = summary["counts"]
    checks = summary["checks"]
    orphan_rows = summary["orphan_rows"]

    lines = [_summary_line(label, counts[label]) for label, _table in SUMMARY_TABLES]

    nonzero_orphans = {name: value for name, value in orphan_rows.items() if value}
    nonzero_checks = {name: value for name, value in checks.items() if value}

    if nonzero_orphans:
        lines.append("Orphan rows detected:")
        lines.extend(f"{name}: {value}" for name, value in sorted(nonzero_orphans.items()))
    else:
        lines.append("No orphan rows.")

    other_issues = {
        name: value
        for name, value in nonzero_checks.items()
        if name not in ORPHAN_CHECK_NAMES
    }
    if other_issues:
        lines.append("Other integrity issues detected:")
        lines.extend(f"{name}: {value}" for name, value in sorted(other_issues.items()))

    return "\n".join(lines)
