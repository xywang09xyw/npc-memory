"""Shared NPC interactions, profile parameters and a manually advanced game clock."""

import json
import math
import unicodedata
from contextlib import closing
from itertools import count
from pathlib import Path
from string import ascii_uppercase

from npc_storage import (
    DB_PATH, DEFAULT_PROFILE, INITIAL_REACTION,
    connect, read_legacy, read_slot, replace_slot, transaction,
)


DEFAULT_NPC_IDS = ("A", "B", "C")
DEFAULT_SAVE_PATH = DB_PATH
_CURRENT_SELECTION = object()


def number(value, label, *, positive=False):
    try:
        if isinstance(value, bool):
            raise ValueError
        if isinstance(value, str):
            value = unicodedata.normalize("NFKC", value).replace("−", "-")
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{label} must be a finite number.") from None
    if not math.isfinite(result):
        raise ValueError(f"{label} must be a finite number.")
    if positive and result <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    return result


def profile(epsilon, positive_half_life, negative_half_life):
    return (
        number(epsilon, "Epsilon"),
        number(positive_half_life, "Positive half-life", positive=True),
        number(negative_half_life, "Negative half-life", positive=True),
    )


class NPCSystem:
    def __init__(self, npc_ids=DEFAULT_NPC_IDS, *, db_path=DB_PATH):
        self.starting_ids = (npc_ids,) if isinstance(npc_ids, str) else tuple(npc_ids)
        self.db_path = str(db_path)
        self.db = connect(db_path)
        try:
            with transaction(self.db):
                self.db.execute("INSERT OR IGNORE INTO worlds VALUES ('live', 0, NULL)")
                self._add_missing_starters()
        except BaseException:
            self.close()
            raise

    def close(self):
        self.db.close()

    @property
    def game_day(self):
        return self.db.execute("SELECT game_day FROM worlds WHERE slot='live'").fetchone()[0]

    @property
    def selected_id(self):
        return self.db.execute("SELECT selected_id FROM worlds WHERE slot='live'").fetchone()[0]

    @property
    def records(self):
        rows = self.db.execute("SELECT * FROM npcs WHERE slot='live' ORDER BY position")
        result = {}
        for row in rows:
            record = dict(row)
            name = record.pop("npc_id")
            del record["slot"], record["position"]
            extra = json.loads(record.pop("extra_json"))
            record["rescued"] = bool(record["rescued"])
            result[name] = {**extra, **record}
        return result

    def recent_events(self, limit=5):
        return [dict(row) for row in self.db.execute(
            "SELECT seq, game_day, npc_id, action, details FROM events "
            "WHERE slot='live' ORDER BY seq DESC LIMIT ?", (limit,),
        )]

    def _log(self, action, npc_id=None, *, in_timeline=True, **details):
        row = (self.game_day, npc_id, action, json.dumps(details, ensure_ascii=False, allow_nan=False))
        self.db.execute("INSERT INTO operation_log (game_day, npc_id, action, details) VALUES (?,?,?,?)", row)
        if in_timeline:
            self.db.execute(
                """INSERT INTO events (slot, seq, game_day, npc_id, action, details)
                   SELECT 'live', COALESCE(MAX(seq), 0) + 1, ?, ?, ?, ?
                   FROM events WHERE slot='live'""", row,
            )

    def _find(self, name):
        return self.db.execute(
            "SELECT * FROM npcs WHERE slot='live' AND npc_id=?", (name,)
        ).fetchone()

    def _require(self, name):
        row = self._find(name)
        if row is None:
            raise ValueError(f"Unknown NPC: {name}")
        return row

    def _insert(self, name, values):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Enter a name for the NPC.")
        if any(char in name for char in ("\0", "\r", "\n")):
            raise ValueError("Use a single line for the NPC name.")
        if self._find(name) is not None:
            raise ValueError(f"An NPC named {name} already exists.")
        position = self.db.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM npcs WHERE slot='live'"
        ).fetchone()[0]
        self.db.execute(
            "INSERT INTO npcs VALUES ('live', ?, ?, ?, ?, ?, ?, NULL, 0, 0, ?, '{}')",
            (name, position, *values, self.game_day, INITIAL_REACTION),
        )
        self._log("add", name, epsilon=values[0], positive_half_life=values[1], negative_half_life=values[2])

    def _add_missing_starters(self):
        for name in self.starting_ids:
            if self._find(name) is None:
                self._insert(name, DEFAULT_PROFILE)

    def add_npc(self, npc_id=None, epsilon=DEFAULT_PROFILE[0],
                positive_half_life=DEFAULT_PROFILE[1], negative_half_life=DEFAULT_PROFILE[2]):
        values = profile(epsilon, positive_half_life, negative_half_life)
        with transaction(self.db):
            if npc_id is None:
                for index in count():
                    name = ascii_uppercase[index] if index < 26 else f"NPC-{index + 1}"
                    if self._find(name) is None:
                        npc_id = name
                        break
            elif isinstance(npc_id, str):
                npc_id = npc_id.strip()
            self._insert(npc_id, values)
            self.db.execute("UPDATE worlds SET selected_id=? WHERE slot='live'", (npc_id,))
        return npc_id

    def update_profile(self, npc_id, epsilon, positive_half_life, negative_half_life):
        values = profile(epsilon, positive_half_life, negative_half_life)
        with transaction(self.db):
            self._require(npc_id)
            self.db.execute(
                "UPDATE npcs SET epsilon=?, positive_half_life=?, negative_half_life=? "
                "WHERE slot='live' AND npc_id=?", (*values, npc_id),
            )
            self._log("profile", npc_id, epsilon=values[0], positive_half_life=values[1], negative_half_life=values[2])

    def select(self, npc_id):
        with transaction(self.db):
            if npc_id is not None:
                self._require(npc_id)
            if npc_id != self.selected_id:
                self.db.execute("UPDATE worlds SET selected_id=? WHERE slot='live'", (npc_id,))
                self._log("select", npc_id, in_timeline=False)

    def advance_time(self, days):
        days = number(days, "Days to advance", positive=True)
        with transaction(self.db):
            before = self.game_day
            after = before + days
            if not math.isfinite(after) or after <= before:
                raise ValueError("This interval cannot be represented on the game clock.")
            self.db.execute("UPDATE worlds SET game_day=? WHERE slot='live'", (after,))
            self._log("advance", from_day=before, days=days)
        return after

    def handle_event(self, npc_id, action):
        if action == "rescue":
            action = "help"
        if action not in ("help", "take"):
            raise ValueError(f"Unknown action: {action}")
        with transaction(self.db):
            rec = self._require(npc_id)
            helped, takes = rec["rescued"], rec["take_count"]
            if action == "help":
                helped = 1
                reaction = ("Thank you for helping. Please return what you took." if takes
                            else "Thank you for saving me. I will remember your help.")
            else:
                takes += 1
                if takes >= 3:
                    reaction = "Stop taking my things! I will call the guards."
                elif takes == 2:
                    reaction = "I already asked you to stop. Return those items."
                elif helped:
                    reaction = "You helped me. Please return that; I will let this pass."
                else:
                    reaction = "That is mine. Put it back."
            self.db.execute(
                "UPDATE npcs SET rescued=?, take_count=?, last_reaction=?, last_interaction_day=? "
                "WHERE slot='live' AND npc_id=?", (helped, takes, reaction, self.game_day, npc_id),
            )
            self._log(action, npc_id, rescued=bool(helped), take_count=takes, reaction=reaction)
        return reaction

    def reset(self):
        """Clear interaction state while retaining the clock, profiles and event history."""
        with transaction(self.db):
            self.db.execute(
                "UPDATE npcs SET rescued=0, take_count=0, last_reaction=?, last_interaction_day=NULL "
                "WHERE slot='live'", (INITIAL_REACTION,),
            )
            self.db.execute("UPDATE worlds SET selected_id=NULL WHERE slot='live'")
            self._log("reset")

    def _local(self, path):
        return path is None or str(path) == self.db_path or (
            self.db_path != ":memory:" and Path(path).resolve() == Path(self.db_path).resolve()
        )

    def _snapshot(self, selected_id):
        data = read_slot(self.db, "live")
        if selected_id is not _CURRENT_SELECTION:
            if selected_id is not None:
                self._require(selected_id)
            data["worlds"] = [(self.game_day, selected_id)]
        return data

    def save(self, path=None, selected_id=_CURRENT_SELECTION):
        """Save an explicit checkpoint, normally in the same database as the live session."""
        if self._local(path):
            with transaction(self.db):
                data = self._snapshot(selected_id)
                replace_slot(self.db, "saved", data)
                self._log("save", data["worlds"][0][1], in_timeline=False)
        else:
            with transaction(self.db, write=False):
                data = self._snapshot(selected_id)
            with closing(connect(path)) as target, transaction(target):
                replace_slot(target, "saved", data)

    def _restore(self, data):
        before = self.game_day
        replace_slot(self.db, "live", data)
        self._add_missing_starters()
        self._log("load", self.selected_id, in_timeline=False, from_day=before)
        return self.selected_id

    def load(self, path=None):
        """Load a checkpoint. Offer the old adjacent JSON file when no checkpoint exists."""
        if self._local(path):
            with transaction(self.db):
                try:
                    data = read_slot(self.db, "saved")
                except FileNotFoundError:
                    legacy = Path(self.db_path).with_name("npc_save.json")
                    if self.db_path == ":memory:" or not legacy.is_file():
                        raise
                    data = read_legacy(legacy)
                    replace_slot(self.db, "saved", data)
                return self._restore(data)
        path = Path(path)
        with path.open("rb") as stream:
            is_sqlite = stream.read(16) == b"SQLite format 3\x00"
        if is_sqlite:
            with closing(connect(path, readonly=True)) as source, transaction(source, write=False):
                data = read_slot(source, "saved")
        else:
            data = read_legacy(path)
        with transaction(self.db):
            return self._restore(data)
