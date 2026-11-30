"""Shared NPC interactions, profile parameters and a manually advanced game clock."""

import json
import math
import unicodedata
from contextlib import closing
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from itertools import count
from pathlib import Path
from string import ascii_uppercase

from npc_excel import ExcelImportError, read_roster
from npc_storage import (
    DB_PATH, DEFAULT_PROFILE, INITIAL_REACTION,
    connect, read_legacy, read_slot, replace_slot, transaction,
)


DEFAULT_NPC_IDS = ("A", "B", "C")
DEFAULT_SAVE_PATH = DB_PATH
LEGACY_SAVE_NAME = "旧版存档"
_CURRENT_SELECTION = object()
HELP_TO_SAFETY = 0.72
TAKE_ORDINARY_ITEM = 0.20


class SaveNameConflict(ValueError):
    def __init__(self, name, revision):
        self.name = name
        self.revision = revision
        super().__init__(f"已有名为「{name}」的存档。")


def save_name(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("请输入存档名称。")
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in value):
        raise ValueError("存档名称须为单行文字。")
    return unicodedata.normalize("NFC", value.strip())


def checkpoint_slot(name):
    return "saved" if name == LEGACY_SAVE_NAME else "named/" + name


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


def epsilon_value(value):
    if isinstance(value, str):
        try:
            value = Decimal(unicodedata.normalize("NFKC", value).replace("−", "-"))
        except InvalidOperation:
            raise ValueError("Personality ε must be a number between -1 and +1.") from None
    result = number(value, "Personality ε")
    if not -1 <= value <= 1:
        raise ValueError("Personality ε must be between -1 and +1 (inclusive).")
    if result == 0 and value != 0:
        raise ValueError("Personality ε is too small to store. Enter 0 or a larger magnitude.")
    return result or 0.0


def profile(epsilon, positive_half_life, negative_half_life):
    return (
        epsilon_value(epsilon),
        number(positive_half_life, "Positive half-life", positive=True),
        number(negative_half_life, "Negative half-life", positive=True),
    )


def valid_name(name):
    return (isinstance(name, str) and bool(name.strip()) and
            all(c not in name for c in ("\0", "\r", "\n")))


def excel_profiles(sheet, rows, existing_names):
    profiles, issues = [], []
    first_seen = {}
    for row, (name, positive, negative, epsilon) in rows:
        previous_issues = len(issues)
        if not valid_name(name):
            issues.append(f"第 {row} 行 A 列（姓名）需要非空的单行文本。")
        else:
            name = name.strip()
            if name in first_seen:
                issues.append(f"第 {row} 行 A 列（姓名）「{name}」与第 {first_seen[name]} 行重复。")
            elif name in existing_names:
                issues.append(f"第 {row} 行 A 列（姓名）名单中已有「{name}」。")
            first_seen.setdefault(name, row)
        normalized = {}
        for col, label, value in (("B", "正半衰期", positive), ("C", "负半衰期", negative),
                                  ("D", "人格小量", epsilon)):
            cell = f"第 {row} 行 {col} 列（{label}）"
            if type(value) not in (int, float):
                issues.append(f"{cell}需要数值。请检查空白、文本、日期或公式结果。")
                continue
            try:
                normalized[col] = epsilon_value(value) if col == "D" else number(value, label, positive=True)
            except ValueError:
                rule = "须在 -1 到 +1 之间（含两端）" if col == "D" else "须为大于 0 的有限数值"
                issues.append(f"{cell}{rule}。")
        if len(issues) == previous_issues:
            profiles.append((name, (normalized["D"], normalized["B"], normalized["C"])))
    if issues:
        raise ExcelImportError(sheet, issues)
    return profiles


def trust_at(record, day):
    elapsed = day - record["trust_day"]
    return (
        record["positive_trust"] * 2 ** (-elapsed / record["positive_half_life"]),
        record["negative_trust"] * 2 ** (-elapsed / record["negative_half_life"]),
    )


def interaction_dialogue(action, helped, takes, recall, response):
    if action == "help":
        if helped:
            return "I'm already safe."
        if recall < 0:
            return "Thank you for helping. I still remember what you took."
        if takes:
            return "Thank you for helping. Please return what you took."
        return "Thank you for saving me. I will remember your help."
    if takes >= 3:
        return "Stop taking my things! I will call the guards."
    if takes == 2:
        return "I already asked you to stop. Return those items."
    if recall > 0 and response > 0:
        return "I remember your help. Just put that back, please."
    if helped and response > 0:
        return "You helped me. Please return that; I will let this pass."
    return "That is mine. Put it back."


class NPCSystem:
    def __init__(self, npc_ids=DEFAULT_NPC_IDS, *, db_path=DB_PATH):
        self.starting_ids = (npc_ids,) if isinstance(npc_ids, str) else tuple(npc_ids)
        self.db_path = str(db_path)
        self.db = connect(db_path)
        try:
            with transaction(self.db):
                self.db.execute("INSERT OR IGNORE INTO worlds (slot,game_day) VALUES ('live', 0)")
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
        rows = self.db.execute("SELECT * FROM npcs WHERE slot='live' AND active=1 ORDER BY position")
        result = {}
        for row in rows:
            record = dict(row)
            name = record.pop("npc_id")
            del record["slot"], record["position"], record["active"]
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
        if row is None or not row["active"]:
            raise ValueError(f"Unknown NPC: {name}")
        return row

    def _insert(self, name, values):
        if not valid_name(name):
            raise ValueError("Enter a nonempty, single-line name for the NPC.")
        existing = self._find(name)
        if existing is not None and existing["active"]:
            raise ValueError(f"An NPC named {name} already exists.")
        if existing is not None:
            # Reuse the name for a fresh character. Historical events keep their names.
            self.db.execute("DELETE FROM npcs WHERE slot='live' AND npc_id=?", (name,))
        position = self.db.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM npcs WHERE slot='live'"
        ).fetchone()[0]
        self.db.execute(
            """INSERT INTO npcs (slot,npc_id,position,epsilon,positive_half_life,negative_half_life,
                                created_day,rescued,take_count,last_reaction,trust_day)
               VALUES ('live', ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)""",
            (name, position, *values, self.game_day, INITIAL_REACTION, self.game_day),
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

    def import_excel(self, path):
        sheet, rows = read_roster(path)
        with transaction(self.db):
            existing = {r[0] for r in self.db.execute("SELECT npc_id FROM npcs WHERE slot='live' AND active=1")}
            batch = excel_profiles(sheet, rows, existing)
            for name, values in batch:
                self._insert(name, values)
            self.db.execute("UPDATE worlds SET selected_id=? WHERE slot='live'", (batch[0][0],))
        return [name for name, _ in batch]

    def _write_profile(self, current, values):
        npc_id = current["npc_id"]
        day = self.game_day
        positive, negative = trust_at(current, day)
        self.db.execute(
            """UPDATE npcs SET epsilon=?, positive_half_life=?, negative_half_life=?,
               positive_trust=?, negative_trust=?, trust_day=? WHERE slot='live' AND npc_id=?""",
            (*values, positive, negative, day, npc_id),
        )
        self._log("profile", npc_id, epsilon=values[0], positive_half_life=values[1], negative_half_life=values[2])

    def update_profile(self, npc_id, epsilon, positive_half_life, negative_half_life):
        values = profile(epsilon, positive_half_life, negative_half_life)
        with transaction(self.db):
            self._write_profile(self._require(npc_id), values)

    def delete_npc(self, npc_id):
        with transaction(self.db):
            self._require(npc_id)
            self.db.execute("UPDATE npcs SET active=0 WHERE slot='live' AND npc_id=?", (npc_id,))
            self.db.execute("UPDATE worlds SET selected_id=NULL WHERE slot='live' AND selected_id=?", (npc_id,))
            self._log("delete", npc_id)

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
            epsilon = epsilon_value(rec["epsilon"])
            day = self.game_day
            positive, negative = trust_at(rec, day)
            wariness = abs(negative)
            gratitude = HELP_TO_SAFETY if action == "help" and not rec["rescued"] else 0.0
            harm = TAKE_ORDINARY_ITEM if action == "take" else 0.0

            recall = 0.0
            if epsilon > 0 and harm > 0:
                recall = epsilon * positive
            elif epsilon < 0 and gratitude > 0 and wariness > 0:
                recall = epsilon * wariness
            r = positive + gratitude + max(recall, 0.0)
            s = wariness + harm + max(-recall, 0.0)
            response = 2 * (r - s) / (r + s + 2)
            # Personality changes this response. Only the event changes stored trust.
            new_positive = (positive + gratitude) / (1 + gratitude)
            new_negative = (negative - harm) / (1 + harm)
            takes = rec["take_count"] + int(action == "take")
            helped = rec["rescued"] or action == "help"
            reaction = interaction_dialogue(action, rec["rescued"], takes, recall, response)
            self.db.execute(
                """UPDATE npcs SET rescued=?, take_count=?, last_reaction=?, last_interaction_day=?,
                   positive_trust=?, negative_trust=?, trust_day=?, last_response=?, last_recall=?
                   WHERE slot='live' AND npc_id=?""",
                (helped, takes, reaction, day, new_positive, new_negative, day, response, recall, npc_id),
            )
            self._log(action, npc_id, rescued=bool(helped), take_count=takes, reaction=reaction,
                      g=gratitude, h=harm, recall=recall, response=response,
                      positive_trust=new_positive, negative_trust=new_negative)
        return reaction

    def reset(self):
        """Clear interaction state while retaining the clock, profiles and event history."""
        with transaction(self.db):
            self.db.execute(
                """UPDATE npcs SET rescued=0, take_count=0, last_reaction=?, last_interaction_day=NULL,
                   positive_trust=0, negative_trust=0, trust_day=?, last_response=NULL, last_recall=0
                   WHERE slot='live' AND active=1""", (INITIAL_REACTION, self.game_day),
            )
            self.db.execute("UPDATE worlds SET selected_id=NULL WHERE slot='live'")
            self._log("reset")

    def _local(self, path):
        return path is None or str(path) == self.db_path or (
            self.db_path != ":memory:" and Path(path).resolve() == Path(self.db_path).resolve()
        )

    def _snapshot(self, selected_id):
        invalid = self.db.execute(
            "SELECT npc_id FROM npcs WHERE slot='live' AND active=1 AND epsilon NOT BETWEEN -1 AND 1 LIMIT 1"
        ).fetchone()
        if invalid:
            raise ValueError(f"{invalid['npc_id']}: update personality ε to a value between -1 and +1 before saving.")
        data = read_slot(self.db, "live")
        if selected_id is not _CURRENT_SELECTION:
            if selected_id is not None:
                self._require(selected_id)
            data["worlds"] = [(self.game_day, selected_id)]
        return data

    def _save_checkpoint(self, selected_id, name=LEGACY_SAVE_NAME):
        data = self._snapshot(selected_id)
        replace_slot(self.db, checkpoint_slot(name), data)
        self._log("save", data["worlds"][0][1], in_timeline=False, save_name=name)

    def _apply_checkpoint_profile(self, npc_id, epsilon, positive_half_life, negative_half_life):
        if self.selected_id != npc_id:
            raise ValueError("选中的 NPC 已改变，请重新选择角色。")
        values = profile(epsilon, positive_half_life, negative_half_life)
        current = self._require(npc_id)
        if values != (current["epsilon"], current["positive_half_life"], current["negative_half_life"]):
            self._write_profile(current, values)

    def save_profile_checkpoint(self, npc_id, epsilon, positive_half_life, negative_half_life):
        """Apply the selected profile and save the entire world in one transaction."""
        with transaction(self.db):
            self._apply_checkpoint_profile(npc_id, epsilon, positive_half_life, negative_half_life)
            self._save_checkpoint(_CURRENT_SELECTION)

    def _legacy_file(self, *, include_deleted=False):
        if self.db_path != ":memory:":
            path = Path(self.db_path).with_name("npc_save.json")
            if path.is_file():
                if include_deleted:
                    return path
                hidden = self._last_deletion(LEGACY_SAVE_NAME).get("json_sha256")
                if hidden is None or sha256(path.read_bytes()).hexdigest() != hidden:
                    return path
        return None

    def _last_deletion(self, name):
        row = self.db.execute(
            """SELECT details FROM operation_log
               WHERE action='delete_save' AND json_extract(details, '$.save_name')=?
               ORDER BY id DESC LIMIT 1""", (name,),
        ).fetchone()
        return json.loads(row[0]) if row else {}

    def save_revision(self, name):
        """Return a confirmation version that stays unique if a deleted name is reused."""
        name = save_name(name)
        slot = checkpoint_slot(name)
        row = self.db.execute("SELECT revision FROM worlds WHERE slot=?", (slot,)).fetchone()
        if row is None and (slot != "saved" or self._legacy_file() is None):
            return None
        # JSON occupies revision zero. A recreated name starts after its previous deletion.
        offset = self._last_deletion(name).get("revision", -1) + 1
        return (row[0] if row else 0) + offset

    def list_saves(self):
        """Map display names to (game day, active NPC count); both are unknown for unimported JSON."""
        rows = self.db.execute(
            """SELECT w.slot, w.game_day, (SELECT COUNT(*) FROM npcs n WHERE n.slot=w.slot AND n.active=1)
               FROM worlds w WHERE w.slot <> 'live'"""
        )
        saves = {}
        for slot, day, count in rows:
            name = LEGACY_SAVE_NAME if slot == "saved" else slot[len("named/"):]
            saves[name] = (day, count)
        if LEGACY_SAVE_NAME not in saves and self._legacy_file() is not None:
            saves[LEGACY_SAVE_NAME] = (None, None)
        return dict(sorted(saves.items(), key=lambda item: item[0].casefold()))

    def save_named(self, name, *, expected_revision=None, profile_update=None):
        """Create a named snapshot, or replace exactly the revision the user confirmed."""
        name = save_name(name)
        with transaction(self.db):
            revision = self.save_revision(name)
            if revision != expected_revision:
                if revision is None:
                    raise ValueError("原存档已不存在，请重新保存。")
                raise SaveNameConflict(name, revision)
            if profile_update is not None:
                self._apply_checkpoint_profile(*profile_update)
            self._save_checkpoint(_CURRENT_SELECTION, name)
        return name

    def delete_named(self, name, *, expected_revision):
        name = save_name(name)
        with transaction(self.db):
            revision = self.save_revision(name)
            if revision is None:
                raise FileNotFoundError(f"找不到存档「{name}」。")
            if revision != expected_revision:
                raise ValueError("这个存档已更改，请重新选择后再删除。")
            self.db.execute("DELETE FROM worlds WHERE slot=?", (checkpoint_slot(name),))
            details = {"save_name": name, "revision": revision}
            if name == LEGACY_SAVE_NAME:
                source = self._legacy_file(include_deleted=True)
                if source is not None:
                    details["json_sha256"] = sha256(source.read_bytes()).hexdigest()
            self._log("delete_save", in_timeline=False, **details)

    def load_named(self, name):
        name = save_name(name)
        slot = checkpoint_slot(name)
        with transaction(self.db):
            try:
                data = read_slot(self.db, slot)
            except FileNotFoundError:
                legacy = self._legacy_file() if slot == "saved" else None
                if legacy is None:
                    raise FileNotFoundError(f"找不到存档「{name}」。") from None
                data = read_legacy(legacy)
                replace_slot(self.db, slot, data)
            return self._restore(data, name)

    def save(self, path=None, selected_id=_CURRENT_SELECTION):
        """Save an explicit checkpoint, normally in the same database as the live session."""
        if self._local(path):
            with transaction(self.db):
                self._save_checkpoint(selected_id)
        else:
            with transaction(self.db, write=False):
                data = self._snapshot(selected_id)
            with closing(connect(path)) as target, transaction(target):
                replace_slot(target, "saved", data)

    def _restore(self, data, name=None):
        before = self.game_day
        replace_slot(self.db, "live", data)
        if name in (None, LEGACY_SAVE_NAME):
            self._add_missing_starters()
        details = {"from_day": before}
        if name is not None:
            details["save_name"] = name
        self._log("load", self.selected_id, in_timeline=False, **details)
        return self.selected_id

    def load(self, path=None):
        """Load a checkpoint. Offer the old adjacent JSON file when no checkpoint exists."""
        if self._local(path):
            return self.load_named(LEGACY_SAVE_NAME)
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
