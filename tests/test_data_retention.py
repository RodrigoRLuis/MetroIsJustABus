"""Core's data retention document covers every table core creates (add-event-publishing TD-008).

Requirements: NFR-DAT-01.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREATE_TABLE = re.compile(r"CREATE TABLE(?: IF NOT EXISTS)?\s+([a-z_]+)", re.IGNORECASE)
POLICY_COLUMNS = 6  # data, end of active life, kept, at the end, enforced by, why


def core_tables() -> set[str]:
    tables = set()
    for migration in (ROOT / "core" / "migrations").glob("*.sql"):
        if not migration.name.endswith(".rollback.sql"):
            tables.update(CREATE_TABLE.findall(migration.read_text(encoding="utf-8")))
    return tables


def policy_rows() -> list[list[str]]:
    text = (ROOT / "docs" / "data-retention.md").read_text(encoding="utf-8")
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("| ") and not line.startswith("| Data ")
    ]
    return [row for row in rows if len(row) == POLICY_COLUMNS]


def test_nfr_dat_01_every_core_table_has_retention_policy():
    tables = core_tables()
    assert "outbox_events" in tables and "accounts" in tables

    for table in sorted(tables):
        rows = [row for row in policy_rows() if f"`{table}`" in row[0]]
        assert rows, f"docs/data-retention.md has no row for {table}"
        for row in rows:
            # The five items after the data column are all filled in.
            assert all(row[1:]), f"incomplete retention row for {table}: {row}"
