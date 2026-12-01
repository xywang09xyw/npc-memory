"""SQLite schema, transactions and world snapshots for the NPC prototype."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


DB_PATH = Path(__file__).resolve().with_name("npc_memory.sqlite3")
APPLICATION_ID = 0x4E50434D  # NPCM
SCHEMA_VERSION = 6
INITIAL_REACTION = "No interaction yet."
DEFAULT_PROFILE = (0.0, 8.0, 4.0)  # epsilon, positive and negative half-lives in days

# Version 1 snapshots (including the old JSON importer) contain these fields.
V1_NPC_COLUMNS = (
    "slot", "npc_id", "position", "epsilon", "positive_half_life", "negative_half_life",
    "created_day", "last_interaction_day", "rescued", "take_count", "last_reaction", "extra_json",
)
V2_NPC_COLUMNS = (
    "active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))",
    "positive_trust REAL NOT NULL DEFAULT 0 CHECK (positive_trust BETWEEN 0 AND 1)",
    "negative_trust REAL NOT NULL DEFAULT 0 CHECK (negative_trust BETWEEN -1 AND 0)",
    "trust_day REAL NOT NULL DEFAULT 0 CHECK (trust_day >= 0)",
    "last_response REAL DEFAULT NULL",
    "last_recall REAL NOT NULL DEFAULT 0",
)
V4_NPC_COLUMNS = (
    "secured INTEGER NOT NULL DEFAULT 0 CHECK (secured IN (0, 1))",
    "hurt_count INTEGER NOT NULL DEFAULT 0 CHECK (typeof(hurt_count) = 'integer' AND hurt_count >= 0)",
)
V5_NPC_COLUMNS = ("favor_done INTEGER NOT NULL DEFAULT 0 CHECK (favor_done IN (0, 1))",)
V6_NPC_COLUMNS = (
    "favor_done_day REAL CHECK (favor_done_day >= 0)",
    "rescued_day REAL CHECK (rescued_day >= 0)",
)
NPC_COLUMNS = V1_NPC_COLUMNS + tuple(
    column.split()[0] for column in V2_NPC_COLUMNS + V4_NPC_COLUMNS + V5_NPC_COLUMNS + V6_NPC_COLUMNS
)

V1_SCHEMA = (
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
MIGRATE_V1 = tuple(f"ALTER TABLE npcs ADD COLUMN {column}" for column in V2_NPC_COLUMNS)

WORLD_SCHEMA = """CREATE TABLE {table} (
    slot TEXT NOT NULL PRIMARY KEY CHECK (slot IN ('live', 'saved') OR slot GLOB 'named/?*'),
    game_day REAL NOT NULL CHECK (game_day >= 0),
    selected_id TEXT,
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    FOREIGN KEY (slot, selected_id) REFERENCES npcs(slot, npc_id) DEFERRABLE INITIALLY DEFERRED
)"""
MIGRATE_V2 = (
    WORLD_SCHEMA.format(table="worlds_v3"),
    """INSERT INTO worlds_v3 (slot, game_day, selected_id) SELECT slot, game_day, selected_id FROM worlds""",
    "DROP TABLE worlds",
    "ALTER TABLE worlds_v3 RENAME TO worlds",
)
MIGRATE_V3 = tuple(f"ALTER TABLE npcs ADD COLUMN {column}" for column in V4_NPC_COLUMNS)
MIGRATE_V4 = tuple(f"ALTER TABLE npcs ADD COLUMN {column}" for column in V5_NPC_COLUMNS)
MIGRATE_V5 = tuple(f"ALTER TABLE npcs ADD COLUMN {column}" for column in V6_NPC_COLUMNS)
UPGRADES = {1: MIGRATE_V1, 2: MIGRATE_V2, 3: MIGRATE_V3, 4: MIGRATE_V4, 5: MIGRATE_V5}
SCHEMA = (WORLD_SCHEMA.format(table="worlds"), *V1_SCHEMA[1:], *MIGRATE_V1, *MIGRATE_V3, *MIGRATE_V4, *MIGRATE_V5)


def _restore_aid_dates(db, slot, game_day):
    """Recover the dates of completed goals in snapshots written before version 6."""
    # Before favor_done existed, Help meant rescue and Secure meant shelter.
    # When a legacy save has no dated evidence, keep a completed goal closed
    # through the last known interaction (or the saved clock if it is undated).
    db.execute("""
        WITH aid AS (
            SELECT npc_id,
                MAX(CASE WHEN action='help' AND json_type(details, '$.favor_done') IS NOT NULL
                         THEN game_day END) AS favor_day,
                MAX(CASE WHEN action='rescue'
                           OR (action='help' AND json_type(details, '$.favor_done') IS NULL)
                           OR (action='secure' AND json_type(details, '$.favor_done') IS NOT NULL)
                         THEN game_day END) AS rescue_day
            FROM events
            WHERE slot=? AND action IN ('help','rescue','secure')
              AND json_valid(details) AND COALESCE(json_extract(details, '$.g'), 1) > 0
            GROUP BY npc_id
        )
        UPDATE npcs SET
            favor_done_day=CASE WHEN favor_done THEN COALESCE(
                (SELECT favor_day FROM aid WHERE aid.npc_id=npcs.npc_id), last_interaction_day, ?) END,
            rescued_day=CASE WHEN rescued THEN COALESCE(
                (SELECT rescue_day FROM aid WHERE aid.npc_id=npcs.npc_id), last_interaction_day, ?) END
        WHERE slot=? AND (favor_done OR rescued)
    """, (slot, game_day, game_day, slot))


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
        # Rebuilding the parent table must not cascade into existing rosters and timelines.
        db.execute("PRAGMA foreign_keys = OFF")
        with transaction(db, write=not readonly):
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if (app, version) == (APPLICATION_ID, SCHEMA_VERSION):
                statements = ()
            elif app == APPLICATION_ID and version in UPGRADES:
                statements = () if readonly else tuple(
                    sql for old_version in range(version, SCHEMA_VERSION) for sql in UPGRADES[old_version]
                )
            else:
                occupied = db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                if readonly or occupied or version or app:
                    raise ValueError("Unrecognized NPC database or unsupported schema version.")
                statements = SCHEMA
            if statements:
                for statement in statements:
                    db.execute(statement)
                if app == APPLICATION_ID and version < 6:
                    for slot, day in db.execute("SELECT slot,game_day FROM worlds"):
                        _restore_aid_dates(db, slot, day)
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise sqlite3.IntegrityError("Existing NPC database contains a broken reference.")
                db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        db.execute("PRAGMA foreign_keys = ON")
        return db
    except BaseException:
        db.close()
        raise


# These three tables belong to a checkpoint. The full operation log spans checkpoints.
def read_slot(db, slot):
    world = db.execute("SELECT game_day, selected_id FROM worlds WHERE slot=?", (slot,)).fetchone()
    if world is None:
        raise FileNotFoundError("No manual save yet. Use Save to create one.")
    result = {"worlds": [tuple(world)]}
    for table in ("npcs", "events"):
        rows = db.execute(f"SELECT * FROM {table} WHERE slot = ?", (slot,))
        result[table] = [tuple(row)[1:] for row in rows]
    return result


def replace_slot(db, slot, snapshot):
    """Replace one complete world and advance its revision in the caller's transaction."""
    db.execute(
        """INSERT INTO worlds (slot,game_day,selected_id) VALUES (?,?,?)
           ON CONFLICT(slot) DO UPDATE SET game_day=excluded.game_day, selected_id=excluded.selected_id,
                                          revision=worlds.revision+1""",
        (slot, *snapshot["worlds"][0]),
    )
    db.execute("DELETE FROM events WHERE slot=?", (slot,))
    db.execute("DELETE FROM npcs WHERE slot=?", (slot,))
    for table in ("npcs", "events"):
        rows = snapshot[table]
        if rows:
            placeholders = ",".join("?" for _ in range(1 + len(rows[0])))
            target = table
            if table == "npcs":
                # Old external snapshots omit the newer columns and receive their defaults.
                columns = NPC_COLUMNS[:1 + len(rows[0])]
                target = f"npcs ({', '.join(columns)})"
            db.executemany(
                f"INSERT INTO {target} VALUES ({placeholders})",
                ((slot, *row) for row in rows),
            )
    # The saved row omits slot, so its length is the index of its last column.
    if snapshot["npcs"] and len(snapshot["npcs"][0]) < NPC_COLUMNS.index("rescued_day"):
        _restore_aid_dates(db, slot, snapshot["worlds"][0][0])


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
