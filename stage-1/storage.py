from contextlib import contextmanager
import hashlib
import sqlite3

from contract import encode, fields, require


SCHEMA = """
CREATE TABLE IF NOT EXISTS clock (
    id INTEGER PRIMARY KEY CHECK (id = 1), day TEXT NOT NULL
) STRICT;
INSERT OR IGNORE INTO clock VALUES (1, '0');
CREATE TABLE IF NOT EXISTS teams (id TEXT PRIMARY KEY) STRICT;
CREATE TABLE IF NOT EXISTS tokens (
    token TEXT PRIMARY KEY, caller TEXT NOT NULL, active INTEGER NOT NULL CHECK (active IN (0, 1))
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS active_token ON tokens(caller) WHERE active = 1;
CREATE TABLE IF NOT EXISTS deployments (
    id TEXT PRIMARY KEY, team TEXT NOT NULL REFERENCES teams(id),
    criticality INTEGER NOT NULL CHECK (criticality BETWEEN 1 AND 5),
    windows TEXT NOT NULL CHECK (json_valid(windows)), scan_day TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS deployments_by_team ON deployments(team, id);
CREATE TABLE IF NOT EXISTS releases (
    package TEXT NOT NULL, version TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(package, version)
) STRICT;
CREATE TABLE IF NOT EXISTS inventory (
    deployment TEXT NOT NULL REFERENCES deployments(id), package TEXT NOT NULL, version TEXT NOT NULL,
    PRIMARY KEY(deployment, package), FOREIGN KEY(package, version) REFERENCES releases(package, version)
) STRICT;
CREATE INDEX IF NOT EXISTS inventory_by_package ON inventory(package);
CREATE TABLE IF NOT EXISTS advisories (
    id TEXT PRIMARY KEY, package TEXT NOT NULL, record TEXT NOT NULL CHECK (json_valid(record))
) STRICT;
CREATE INDEX IF NOT EXISTS advisories_by_package ON advisories(package);
CREATE TABLE IF NOT EXISTS exposures (
    deployment TEXT NOT NULL REFERENCES deployments(id), advisory TEXT NOT NULL REFERENCES advisories(id),
    version TEXT NOT NULL, opened_day TEXT NOT NULL, fix_by TEXT NOT NULL,
    PRIMARY KEY(deployment, advisory)
) STRICT;
CREATE TABLE IF NOT EXISTS plans (
    day TEXT PRIMARY KEY, record TEXT NOT NULL CHECK (json_valid(record))
) STRICT;
CREATE TABLE IF NOT EXISTS replays (
    caller TEXT NOT NULL, key TEXT NOT NULL, path TEXT NOT NULL, request TEXT NOT NULL,
    status INTEGER NOT NULL, response TEXT NOT NULL CHECK (json_valid(response)), PRIMARY KEY(caller, key)
) STRICT;
"""

# Tables are ordered so foreign key parents are inserted before children.
TABLES = {
    "clock": (2, "id"),
    "teams": (1, "id"),
    "tokens": (3, "token"),
    "deployments": (5, "id"),
    "releases": (3, "package, version"),
    "inventory": (3, "deployment, package"),
    "advisories": (3, "id"),
    "exposures": (5, "deployment, advisory"),
    "plans": (2, "day"),
    "replays": (6, "caller, key"),
}
FORMAT = "exposure-stage-1"


class Store:
    def __init__(self, path):
        self.path = path
        with self.transaction(write=False, initialize=True) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self, write=False, initialize=False):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            if not initialize:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()


def checksum(tables):
    return hashlib.sha256(encode(tables).encode("ascii")).hexdigest()


def export_state(db):
    tables = {
        table: db.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()
        for table, (_, order) in TABLES.items()
    }
    return {"format": FORMAT, "tables": tables, "checksum": checksum(tables)}


def clear_state(db):
    for table in reversed(TABLES):
        db.execute(f"DELETE FROM {table}")


def import_state(db, data):
    fields(data, ("format", "tables", "checksum"))
    require(data["format"] == FORMAT, "Unknown state export format.")
    tables = data["tables"]
    fields(tables, TABLES)
    for table, (width, _) in TABLES.items():
        rows = tables[table]
        require(isinstance(rows, list), f"Invalid {table} rows.")
        for row in rows:
            require(isinstance(row, list) and len(row) == width
                    and all(type(value) in (str, int, type(None)) for value in row),
                    f"Invalid row in {table}.")
    clock = tables["clock"]
    require(len(clock) == 1 and clock[0][0] == 1 and isinstance(clock[0][1], str)
            and clock[0][1].isascii() and clock[0][1].isdigit(), "Invalid exported clock.")
    require(data["checksum"] == checksum(tables), "State export checksum does not match.")

    clear_state(db)
    try:
        for table, (width, _) in TABLES.items():
            markers = ",".join("?" for _ in range(width))
            db.executemany(f"INSERT INTO {table} VALUES ({markers})", tables[table])
    except (sqlite3.IntegrityError, OverflowError, UnicodeError):
        require(False, "Invalid exported state.")


def reset_state(db, data):
    clear_state(db)
    db.execute("INSERT INTO clock VALUES (1, '0')")
    db.executemany("INSERT INTO teams VALUES (?)", [(row["team_id"],) for row in data["teams"]])
    tokens = [(data[role + "_token"], role, 1) for role in ("feed", "scanner", "ops")]
    tokens.extend((team["token"], "team:" + team["team_id"], 1) for team in data["teams"])
    db.executemany("INSERT INTO tokens VALUES (?, ?, ?)", tokens)
    db.executemany(
        "INSERT INTO deployments VALUES (?, ?, ?, ?, NULL)",
        [(row["deployment_id"], row["team_id"], row["criticality"], encode(row["windows"]))
         for row in data["deployments"]],
    )
