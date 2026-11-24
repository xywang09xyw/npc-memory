"""SQLite schema, transactions and single-slot checkpoints for the NPC prototype."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


DB_PATH = Path(__file__).resolve().with_name("npc_memory.sqlite3")
APPLICATION_ID = 0x4E50434D  # NPCM
SCHEMA_VERSION = 1
INITIAL_REACTION = "No interaction yet."
DEFAULT_PROFILE = (0.0, 8.0, 4.0)  # epsilon, positive and negative half-lives in days

SCHEMA = (
    """CREATE TABLE worlds (
        slot TEXT PRIMARY KEY CHECK (slot IN ('live', 'saved')),
        game_day REAL NOT NULL CHECK (game_day >= 0),
        selected_id TEXT,
        FOREIGN KEY (slot, selected_id) REFERENCES npcs(slot, npc_id)
            DEFERRABLE INITIALLY DEFERRED
    )""",
    """CREATE TABLE npcs (
        slot TEXT NOT NULL REFERENCES worlds(slot) ON DELETE CASCADE,
        npc_id TEXT NOT NULL CHECK (length(npc_id) > 0),
        position INTEGER NOT NULL,
        epsilon REAL NOT NULL,
        positive_half_life REAL NOT NULL CHECK (positive_half_life > 0),
        negative_half_life REAL NOT NULL CHECK (negative_half_life > 0),
        created_day REAL NOT NULL CHECK (created_day >= 0),
        last_interaction_day REAL,
        rescued INTEGER NOT NULL CHECK (rescued IN (0, 1)),
        take_count INTEGER NOT NULL CHECK (typeof(take_count) = 'integer' AND take_count >= 0),
        last_reaction TEXT NOT NULL,
        extra_json TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY (slot, npc_id),
        UNIQUE (slot, position)
    )""",
    """CREATE TABLE events (
        slot TEXT NOT NULL REFERENCES worlds(slot) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        game_day REAL NOT NULL CHECK (game_day >= 0),
        npc_id TEXT,
        action TEXT NOT NULL,
        details TEXT NOT NULL,
        PRIMARY KEY (slot, seq),
        FOREIGN KEY (slot, npc_id) REFERENCES npcs(slot, npc_id)
            DEFERRABLE INITIALLY DEFERRED
    )""",
    """CREATE TABLE operation_log (
        id INTEGER PRIMARY KEY,
        game_day REAL NOT NULL,
        npc_id TEXT,
        action TEXT NOT NULL,
        details TEXT NOT NULL
    )""",
)


@contextmanager
def transaction(db, *, write=True):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def connect(path, *, readonly=False):
    if str(path) == ":memory:":
        target = ":memory:"
    else:
        path = Path(path).resolve()
        if readonly:
            if not path.is_file():
                raise FileNotFoundError(f"No save at {path.name}.")
            target = path.as_uri() + "?mode=ro"
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            target = str(path)
    db = sqlite3.connect(target, uri=readonly, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with transaction(db, write=not readonly):
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if (version, app) != (SCHEMA_VERSION, APPLICATION_ID):
                occupied = db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                if readonly or occupied or version or app:
                    raise ValueError("Unrecognized NPC database or unsupported schema version.")
                for statement in SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        return db
    except BaseException:
        db.close()
        raise


# These three tables belong to a checkpoint. The full operation log spans checkpoints.
def read_slot(db, slot):
    result = {}
    for table in ("worlds", "npcs", "events"):
        rows = db.execute(f"SELECT * FROM {table} WHERE slot = ?", (slot,))
        result[table] = [tuple(row)[1:] for row in rows]
    if not result["worlds"]:
        raise FileNotFoundError("No manual save yet. Use Save to create one.")
    return result


def replace_slot(db, slot, snapshot):
    """The caller's transaction covers all three tables, including the old-slot removal."""
    db.execute("DELETE FROM worlds WHERE slot = ?", (slot,))
    for table in ("worlds", "npcs", "events"):
        rows = snapshot[table]
        if rows:
            placeholders = ",".join("?" for _ in range(1 + len(rows[0])))
            db.executemany(
                f"INSERT INTO {table} VALUES ({placeholders})",
                ((slot, *row) for row in rows),
            )


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate keys in the legacy save.")
    return result


def read_legacy(path):
    """Translate the old JSON save into a database snapshot. No historical dates existed."""
    with Path(path).open(encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=_unique_keys)
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Unsupported legacy save.")
    records = data.get("records")
    selected = data.get("selected_id")
    if not isinstance(records, dict) or (selected is not None and
            (not isinstance(selected, str) or selected not in records)):
        raise ValueError("Invalid roster or selected NPC in legacy save.")
    npcs = []
    for position, (name, rec) in enumerate(records.items()):
        if not name.strip() or not isinstance(rec, dict):
            raise ValueError("Invalid NPC in legacy save.")
        takes = rec.get("take_count")
        if (type(rec.get("rescued")) is not bool or type(takes) is not int or
                takes < 0 or not isinstance(rec.get("last_reaction"), str)):
            raise ValueError(f"Invalid legacy record for {name}.")
        extra = {key: value for key, value in rec.items()
                 if key not in ("rescued", "take_count", "last_reaction")}
        npcs.append((name, position, *DEFAULT_PROFILE, 0.0, None, int(rec["rescued"]), takes,
                     rec["last_reaction"], json.dumps(extra, ensure_ascii=False, allow_nan=False)))
    return {
        "worlds": [(0.0, selected)],
        "npcs": npcs,
        "events": [(1, 0.0, None, "import", json.dumps({"source": "v1 JSON"}))],
    }
