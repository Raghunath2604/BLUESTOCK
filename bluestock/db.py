import re
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
_VALID_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "funds": [
        ("closure_date", "DATE"),
        ("is_active", "INTEGER DEFAULT 1"),
        ("exit_load_pct", "REAL DEFAULT 0.0"),
        ("min_sip_amount", "REAL DEFAULT 500.0"),
        ("hold_out", "INTEGER DEFAULT 0"),
        ("data_source", "TEXT DEFAULT 'amfi'"),
    ],
    "sip_records": [
        ("is_synthetic", "INTEGER DEFAULT 0"),
        ("flagged", "INTEGER DEFAULT 0"),
        ("flag_reason", "TEXT"),
    ],
    "features": [
        ("beta_12m", "REAL"),
        ("alpha_12m", "REAL"),
        ("consistency_36m", "REAL"),
        ("sip_xirr_3y", "REAL"),
    ],
    "ingestion_runs": [
        ("duration_s", "REAL DEFAULT 0.0"),
        ("warnings_count", "INTEGER DEFAULT 0"),
        ("checks_json", "TEXT"),
    ],
    "predictions": [
        ("prob_std", "REAL"),
        ("prob_low", "REAL"),
        ("prob_high", "REAL"),
        ("confidence_label", "TEXT"),
    ],
}


def connect(path: str | Path) -> sqlite3.Connection:
    """Open an SQLite connection with foreign keys, WAL mode, and normal sync."""
    path_str = str(path)
    if path_str != ":memory:" and not path_str.startswith("file:"):
        Path(path_str).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path_str, check_same_thread=False)
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA cache_size=-65536")
    con.execute("PRAGMA temp_store=MEMORY")
    return con


def init_db(con: sqlite3.Connection) -> None:
    """Create schema tables and apply idempotent column migrations."""
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    for table, cols in _MIGRATIONS.items():
        if not _VALID_IDENT.match(table):
            raise ValueError(f"Unsafe table identifier: {table}")
        existing = {row[1] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_def in cols:
            if not _VALID_IDENT.match(col_name):
                raise ValueError(f"Unsafe column identifier: {col_name}")
            if col_name not in existing:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
    con.commit()


def check_integrity(con: sqlite3.Connection) -> list[tuple]:
    """Return foreign-key constraint violations (empty list means healthy)."""
    return con.execute("PRAGMA foreign_key_check").fetchall()
