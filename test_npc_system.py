import json
import sqlite3
import struct
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from npc_excel import ExcelImportError
from npc_storage import (
    APPLICATION_ID, DEFAULT_PROFILE, MIGRATE_V1, MIGRATE_V2, MIGRATE_V3, MIGRATE_V4,
    SCHEMA_VERSION, V1_SCHEMA, read_slot,
)
from npc_system import DEFAULT_NPC_IDS, LEGACY_SAVE_NAME, NPCSystem, SaveNameConflict, trust_at


class ControlPanelTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.path = self.folder / "npc_memory.sqlite3"

    def open(self, ids=DEFAULT_NPC_IDS):
        game = NPCSystem(ids, db_path=self.path)
        self.addCleanup(game.close)
        return game

    def test_typed_profile_clock_and_interactions_survive_restart_without_manual_save(self):
        game = self.open()
        game.advance_time("2.5")
        name = game.add_npc("铁匠 O'Lin", "−0.10", "８", "3.5")
        game.handle_event(name, "help")
        game.advance_time(0.25)
        game.handle_event(name, "take")
        game.update_profile(name, "0.125", "6", "4")
        before = game.records
        game.close()

        reopened = self.open()
        self.assertEqual(reopened.game_day, 2.75)
        self.assertEqual(reopened.selected_id, name)
        self.assertEqual(reopened.records, before)
        npc = reopened.records[name]
        self.assertEqual((npc["epsilon"], npc["positive_half_life"], npc["negative_half_life"]), (.125, 6, 4))
        self.assertEqual((npc["created_day"], npc["last_interaction_day"], npc["take_count"]), (2.5, 2.75, 1))
        self.assertEqual(reopened.records["A"]["take_count"], 0)
        self.assertEqual(reopened.handle_event(name, "take"), "I already asked you to stop. Return those items.")
        self.assertEqual(self.path.read_bytes()[:16], b"SQLite format 3\x00")

    def test_load_restores_checkpoint_and_keeps_complete_operation_log(self):
        game = self.open()
        game.add_npc("Lin", .1, 8, 4)
        game.advance_time(2.5)
        game.handle_event("Lin", "help")
        expected = game.records, game.recent_events(-1)
        game.save()
        game.advance_time(5)
        game.update_profile("Lin", -.2, 2, 9)
        game.add_npc("Later")
        game.handle_event("Later", "take")
        game.close()

        reopened = self.open()
        self.assertEqual(reopened.game_day, 7.5)
        self.assertEqual(reopened.load(), "Lin")
        self.assertEqual(reopened.game_day, 2.5)
        self.assertEqual((reopened.records, reopened.recent_events(-1)), expected)
        self.assertNotIn("Later", reopened.records)
        actions = reopened.db.execute("SELECT action FROM operation_log WHERE npc_id='Later' ORDER BY id")
        self.assertEqual([r[0] for r in actions], ["add", "take"])
        self.assertEqual(reopened.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_invalid_form_entries_and_duplicate_names_change_nothing(self):
        game = self.open()
        state = game.records, game.game_day, game.selected_id, game.recent_events(-1)
        for args in (("", 0, 8, 4), ("  ", 0, 8, 4), ("A", 0, 8, 4),
                     ("D", "nan", 8, 4), ("D", 0, 0, 4), ("D", 0, 8, "-3"),
                     ("D", 0, "inf", 4), ("D", "x", 8, 4)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                game.add_npc(*args)
        for value in ("", -1, 0, "nan", "inf", True):
            with self.subTest(days=value), self.assertRaises(ValueError):
                game.advance_time(value)
        with self.assertRaises(ValueError):
            game.update_profile("A", 0, 8, 0)
        self.assertEqual((game.records, game.game_day, game.selected_id, game.recent_events(-1)), state)

    def test_time_alone_preserves_last_interaction_and_typed_values(self):
        game = self.open()
        game.add_npc("Merchant", -.09, 4.25, 8.5)
        game.advance_time(1.25)
        game.handle_event("Merchant", "help")
        before = game.records
        game.advance_time(2.5)
        self.assertEqual(game.records, before)
        self.assertEqual(game.game_day, 3.75)
        latest = game.recent_events(1)[0]
        self.assertEqual((latest["action"], latest["game_day"]), ("advance", 3.75))
        self.assertEqual(json.loads(latest["details"]), {"from_day": 1.25, "days": 2.5})

    def test_older_roster_checkpoint_accepts_a_new_starting_npc(self):
        game = self.open()
        game.advance_time(3)
        game.handle_event("A", "take")
        game.save(selected_id="A")
        game.close()
        updated = self.open((*DEFAULT_NPC_IDS, "New villager"))
        self.assertEqual(updated.load(), "A")
        self.assertEqual(updated.records["A"]["take_count"], 1)
        self.assertEqual(updated.records["New villager"]["created_day"], 3)
        updated.handle_event("New villager", "help")
        self.assertFalse(updated.records["C"]["rescued"])

    def test_valid_legacy_json_can_be_imported_once_and_is_preserved(self):
        legacy = self.folder / "npc_save.json"
        content = json.dumps({"version": 1, "selected_id": "D", "records": {
            "D": {"rescued": True, "take_count": 2, "last_reaction": "Please return the items.",
                  "note": "先前存档的扩展字段"}
        }})
        legacy.write_text(content, encoding="utf-8")
        game = self.open()
        self.assertEqual(game.load(), "D")
        self.assertEqual(legacy.read_text(encoding="utf-8"), content)
        record = game.records["D"]
        self.assertEqual((record["epsilon"], record["positive_half_life"], record["negative_half_life"]), DEFAULT_PROFILE)
        self.assertTrue(record["rescued"])
        self.assertEqual(record["take_count"], 2)
        self.assertEqual(record["note"], "先前存档的扩展字段")
        self.assertIsNone(record["last_interaction_day"])
        self.assertEqual(game.game_day, 0)
        self.assertEqual(game.recent_events(-1)[-1]["action"], "import")
        legacy.write_text("changed after import", encoding="utf-8")
        self.assertEqual(game.load(), "D")

    def test_no_checkpoint_or_corrupt_legacy_leaves_live_state_intact(self):
        game = self.open()
        game.advance_time(1)
        with self.assertRaises(FileNotFoundError):
            game.load()
        (self.folder / "npc_save.json").write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            game.load()
        self.assertEqual(game.game_day, 1)
        self.assertEqual(game.recent_events(1)[0]["action"], "advance")

    def test_failed_checkpoint_rolls_back_even_after_old_checkpoint_removal(self):
        game = self.open()
        game.add_npc("D", .1, 8, 4)
        game.save()
        game.advance_time(5)
        game.db.execute("""CREATE TRIGGER simulate_write_failure BEFORE INSERT ON npcs
                           WHEN NEW.slot='saved' BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            game.save()
        self.assertEqual(game.game_day, 5)
        self.assertEqual(game.load(), "D")
        self.assertEqual(game.game_day, 0)

    def test_repeated_external_interactions_and_reset(self):
        a = self.open()
        b = self.open()
        for game in (a, b, a):
            game.handle_event("A", "take")
        self.assertEqual(b.records["A"]["take_count"], 3)
        b.advance_time(4)
        b.update_profile("A", -.22, 3.5, 9)
        a.reset()
        self.assertEqual((b.game_day, b.records["A"]["epsilon"], b.records["A"]["take_count"]), (4, -.22, 0))
        self.assertEqual([r["action"] for r in b.recent_events(-1)].count("take"), 3)

    def test_previous_save_and_load_call_signatures_accept_database_path(self):
        standalone = NPCSystem(db_path=":memory:")
        self.addCleanup(standalone.close)
        name = standalone.add_npc()
        standalone.handle_event(name, "rescue")
        self.assertTrue(standalone.records[name]["rescued"])
        self.assertFalse(standalone.records[name]["favor_done"])
        self.assertEqual(standalone.recent_events(1)[0]["action"], "secure")
        standalone.save(self.path, name)
        other = NPCSystem(db_path=":memory:")
        self.addCleanup(other.close)
        self.assertEqual(other.load(self.path), name)
        self.assertEqual(other.records, standalone.records)

    def test_deleted_starters_follow_the_saved_roster_even_when_empty(self):
        game = self.open()
        game.select("A")
        game.handle_event("A", "help")
        game.save()
        game.delete_npc("B")
        self.assertEqual(game.selected_id, "A")
        game.delete_npc("A")
        self.assertIsNone(game.selected_id)
        game.delete_npc("C")
        game.close()
        game = self.open()
        self.assertEqual(game.records, {})
        with self.assertRaises(ValueError):
            game.handle_event("A", "take")
        self.assertEqual(game.load(), "A")
        self.assertTrue(game.records["A"]["favor_done"])
        self.assertFalse(game.records["A"]["rescued"])
        for name in DEFAULT_NPC_IDS:
            game.delete_npc(name)
        game.save()
        game.add_npc("A", -1, 8, 4)
        self.assertEqual(game.records["A"]["positive_trust"], 0)
        self.assertFalse(game.records["A"]["favor_done"])
        self.assertFalse(game.records["A"]["rescued"])
        self.assertEqual(game.recent_events(1)[0]["action"], "add")
        game.load()
        self.assertEqual(game.records, {})
        self.assertTrue(any(r["action"] == "delete" for r in game.recent_events(-1)))
        self.assertEqual(game.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        game.close()
        self.assertEqual(self.open().records, {})

    def test_take_then_help_remembers_the_take_and_thanks_for_the_current_help(self):
        game = self.open()
        for name, epsilon in (("A", -1), ("B", 1), ("C", 0)):
            with self.subTest(epsilon=epsilon):
                game.update_profile(name, epsilon, 8, 4)
                game.handle_event(name, "take")
                line = game.handle_event(name, "help")
                words = line.lower()
                self.assertIn("took", words)
                self.assertIn("thank", words)
                self.assertLess(words.index("took"), words.rindex("thank"))
                self.assertNotIn("return", words)
                self.assertEqual(game.records[name]["last_reaction"], line)
                event = game.recent_events(1)[0]
                self.assertEqual((event["action"], json.loads(event["details"])["reaction"]), ("help", line))

    def test_secure_and_hurt_use_memory_and_restore_with_the_world(self):
        game = self.open()
        game.select("A")
        self.assertIn("saved my life", game.handle_event("A", "secure"))
        first = game.records["A"]["positive_trust"]
        self.assertAlmostEqual(first, .9 / 1.9)
        self.assertIn("already", game.handle_event("A", "secure"))
        self.assertEqual(game.records["A"]["positive_trust"], first)
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)
        self.assertIn("wrench", game.handle_event("A", "help"))
        self.assertIn("hurt me", game.handle_event("A", "hurt"))
        after = game.records
        self.assertTrue(after["A"]["favor_done"])
        self.assertFalse(after["A"]["rescued"])
        self.assertEqual((after["A"]["hurt_count"], after["A"]["take_count"]), (1, 0))
        self.assertAlmostEqual(after["A"]["negative_trust"], -.72 / 1.72)
        game.save_named("After injury")
        game.handle_event("A", "help")
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)
        self.assertFalse(game.records["A"]["rescued"])
        line = game.handle_event("A", "secure").lower()
        self.assertIn("thank", line)
        self.assertIn("afraid", line)
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], .90)
        game.reset()
        self.assertFalse(game.records["A"]["favor_done"])
        self.assertFalse(game.records["A"]["rescued"])
        self.assertEqual(game.records["A"]["hurt_count"], 0)
        game.close()
        game = self.open()
        game.load_named("After injury")
        self.assertEqual(game.records, after)
        self.assertIn("again", game.handle_event("A", "hurt"))

    def test_small_favor_and_rescue_resolve_different_needs(self):
        game = self.open()
        self.assertIn("wrench", game.handle_event("A", "help"))
        self.assertTrue(game.records["A"]["favor_done"])
        self.assertFalse(game.records["A"]["rescued"])
        self.assertAlmostEqual(game.records["A"]["positive_trust"], .10 / 1.10)
        self.assertIn("already", game.handle_event("A", "help"))
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)
        self.assertIn("saved my life", game.handle_event("A", "secure"))
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], .90)
        self.assertTrue(game.records["A"]["rescued"])
        self.assertIn("already", game.handle_event("A", "secure"))
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)

    def test_hurt_then_secure_expresses_gratitude_and_fear_even_with_positive_response(self):
        game = self.open()
        for name, epsilon in (("A", -1), ("B", 0), ("C", 1)):
            with self.subTest(epsilon=epsilon):
                game.update_profile(name, epsilon, 8, 4)
                game.handle_event(name, "hurt")
                negative = game.records[name]["negative_trust"]
                dialogue = game.handle_event(name, "secure")
                self.assertIn("saved my life", dialogue)
                self.assertIn("thank", dialogue.lower())
                self.assertIn("afraid", dialogue)
                self.assertIn("hurt me again", dialogue)
                rec = game.records[name]
                self.assertEqual(rec["last_reaction"], dialogue)
                self.assertGreater(rec["last_response"], 0)
                self.assertEqual(rec["negative_trust"], negative)
                self.assertAlmostEqual(rec["positive_trust"], .9 / 1.9)
                self.assertTrue(rec["rescued"])

    def test_advance_then_aid_accumulates_on_decayed_trust_only_once(self):
        game = self.open()
        cases = (("A", "help", .10), ("B", "secure", .90))
        for name, action, g in cases:
            game.handle_event(name, action)
            self.assertAlmostEqual(game.records[name]["positive_trust"], g / (1 + g))
            self.assertAlmostEqual(game.records[name]["last_response"], 2 * g / (2 + g))
        game.advance_time(1)
        for name, action, g in cases:
            with self.subTest(action=action):
                decayed = g / (1 + g) * 2 ** (-1 / 8)
                self.assertAlmostEqual(trust_at(game.records[name], game.game_day)[0], decayed)
                game.handle_event(name, "custom", 0)
                game.handle_event(name, "take")
                self.assertNotIn("already", game.handle_event(name, action))
                self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], g)
                expected = (decayed + g) / (1 + g)
                self.assertAlmostEqual(game.records[name]["positive_trust"], expected)
                self.assertIn("already", game.handle_event(name, action))
                self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)
                self.assertAlmostEqual(game.records[name]["positive_trust"], expected)

    def test_fractional_clock_and_independent_aid_restore_with_each_saved_npc(self):
        game = self.open()
        game.handle_event("A", "help")
        game.handle_event("A", "secure")
        game.handle_event("B", "help")
        game.save_named("At zero")
        with self.assertRaises(ValueError):
            game.advance_time(0)
        self.assertIn("already", game.handle_event("A", "help"))
        game.advance_time(".25")
        game.handle_event("A", "secure")
        game.handle_event("B", "help")
        game.save_named("Quarter day")
        game.close()

        game = self.open()
        game.load_named("Quarter day")
        self.assertNotIn("already", game.handle_event("A", "help"))
        self.assertIn("already", game.handle_event("A", "secure"))
        self.assertIn("already", game.handle_event("B", "help"))
        self.assertNotIn("already", game.handle_event("B", "secure"))
        game.load_named("At zero")
        self.assertEqual(game.game_day, 0)
        self.assertIn("already", game.handle_event("A", "help"))
        self.assertIn("already", game.handle_event("A", "secure"))
        game.handle_event("A", "hurt")
        self.assertIn("afraid", game.handle_event("A", "secure"))
        self.assertIn("already", game.handle_event("A", "help"))
        game.reset()
        self.assertNotIn("already", game.handle_event("A", "help"))
        self.assertNotIn("already", game.handle_event("A", "secure"))

    def test_rescue_dialogue_uses_the_npcs_decayed_negative_trust(self):
        game = self.open(())
        for name, half_life in (("Short memory", 1), ("Long memory", 16)):
            game.add_npc(name, -1, 8, half_life)
            game.handle_event(name, "hurt")
        game.advance_time(4)
        game.add_npc("Newcomer")
        warm = game.handle_event("Newcomer", "secure")
        self.assertIn("saved my life", warm)
        self.assertNotIn("afraid", warm)
        self.assertEqual(game.handle_event("Short memory", "secure"), warm)
        self.assertIn("afraid", game.handle_event("Long memory", "secure"))

    def test_v4_rescues_and_shelters_keep_their_original_meanings(self):
        with sqlite3.connect(self.path) as old:
            for sql in (*V1_SCHEMA, *MIGRATE_V1, *MIGRATE_V2, *MIGRATE_V3):
                old.execute(sql)
            old.execute(f"PRAGMA application_id={APPLICATION_ID}")
            old.execute("PRAGMA user_version=4")
            for slot in ("live", "saved", "named/Village"):
                old.execute("INSERT INTO worlds (slot,game_day,selected_id) VALUES (?,2,'B')", (slot,))
                for pos, (name, rescued, shelter, line) in enumerate((
                    ("A", 1, 0, "Thank you for saving me."), ("B", 0, 1, "My shelter is safe."),
                )):
                    old.execute("""INSERT INTO npcs (slot,npc_id,position,epsilon,positive_half_life,
                                   negative_half_life,created_day,rescued,secured,take_count,last_reaction,positive_trust)
                                   VALUES (?,?,?,0,8,4,0,?,?,0,?,.4)""", (slot, name, pos, rescued, shelter, line))
        external = self.folder / "v4.sqlite3"
        external.write_bytes(self.path.read_bytes())
        game = self.open(())
        for source in ("live", "named", "external"):
            with self.subTest(source=source):
                if source == "named":
                    game.load_named("Village")
                elif source == "external":
                    game.load(external)
                records = game.records
                self.assertTrue(records["A"]["rescued"])
                self.assertFalse(records["B"]["rescued"])
                self.assertTrue(records["B"]["secured"])
                self.assertFalse(records["A"]["favor_done"] or records["B"]["favor_done"])
                self.assertEqual((records["B"]["last_reaction"], records["B"]["positive_trust"]), ("My shelter is safe.", .4))
                self.assertIn("already", game.handle_event("A", "secure"))
                self.assertIn("wrench", game.handle_event("A", "help"))
                self.assertIn("saved my life", game.handle_event("B", "secure"))
        with sqlite3.connect(external) as old:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 4)

    def test_old_saves_recover_aid_dates_from_credited_events(self):
        with sqlite3.connect(self.path) as old:
            for sql in (*V1_SCHEMA, *MIGRATE_V1, *MIGRATE_V2, *MIGRATE_V3, *MIGRATE_V4):
                old.execute(sql)
            old.execute(f"PRAGMA application_id={APPLICATION_ID}")
            old.execute("PRAGMA user_version=5")
            history = (
                (0, "secure", {"g": .9, "secured": True}),  # The earlier shelter interaction.
                (1, "help", {"g": .1, "favor_done": True}),
                (1.75, "secure", {"g": .9, "favor_done": True}),
                (2.5, "help", {"g": 0, "favor_done": True}),
                (2.5, "secure", {"g": 0, "favor_done": True}),
                (2.5, "custom", {"g": .5}),
            )
            for slot, day in (("live", 2.5), ("named/Earlier", 1.75), ("saved", 1.75)):
                old.execute("INSERT INTO worlds (slot,game_day,selected_id) VALUES (?,?,'A')", (slot, day))
                old.execute("""INSERT INTO npcs (slot,npc_id,position,epsilon,positive_half_life,negative_half_life,
                               created_day,last_interaction_day,rescued,take_count,last_reaction,favor_done,positive_trust)
                               VALUES (?,'A',0,0,8,4,0,?,1,0,'Old line',1,.5)""", (slot, day))
                old.executemany("INSERT INTO events VALUES (?,?,?,'A',?,?)", (
                    (slot, seq, when, action, json.dumps(details))
                    for seq, (when, action, details) in enumerate(history, start=1) if when <= day
                ))
        external = self.folder / "earlier.sqlite3"
        external.write_bytes(self.path.read_bytes())
        game = self.open(())
        rec = game.records["A"]
        self.assertEqual((rec["favor_done_day"], rec["rescued_day"], rec["last_reaction"]), (1, 1.75, "Old line"))
        self.assertNotIn("already", game.handle_event("A", "help"))
        self.assertNotIn("already", game.handle_event("A", "secure"))
        game.load_named("Earlier")
        self.assertIn("already", game.handle_event("A", "secure"))
        self.assertNotIn("already", game.handle_event("A", "help"))
        game.load(external)
        self.assertIn("already", game.handle_event("A", "secure"))
        self.assertNotIn("already", game.handle_event("A", "help"))
        with sqlite3.connect(external) as old:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 5)

    def test_signed_custom_changes_only_trust_and_is_saved_without_a_response(self):
        game = self.open()
        game.handle_event("A", "take")
        untouched = game.records["B"]
        before = game.records["A"]
        game.advance_time(4)
        self.assertIsNone(game.handle_event("A", "custom", "+1"))
        after = game.records["A"]
        self.assertEqual(after["positive_trust"], .5)
        self.assertAlmostEqual(after["negative_trust"], before["negative_trust"] / 2)
        self.assertIsNone(game.handle_event("A", "custom", "−1"))
        expected_negative = (after["negative_trust"] - 1) / 2
        self.assertAlmostEqual(game.records["A"]["negative_trust"], expected_negative)
        self.assertIsNone(game.handle_event("A", "custom", "-0"))
        final = game.records["A"]
        self.assertEqual((final["positive_trust"], final["negative_trust"], final["trust_day"]),
                         (.5, expected_negative, 4))
        for field in ("last_reaction", "last_response", "last_recall", "last_interaction_day",
                      "favor_done", "rescued", "favor_done_day", "rescued_day", "secured", "take_count", "hurt_count"):
            self.assertEqual(final[field], before[field])
        events = game.recent_events(3)
        self.assertEqual([item["action"] for item in events], ["custom"] * 3)
        details = [json.loads(item["details"]) for item in events]
        self.assertEqual([e["value"] for e in details], [0, -1, 1])
        self.assertTrue(all("reaction" not in e and "response" not in e for e in details))
        self.assertEqual(game.records["B"], untouched)
        game.save_named("Adjusted")
        game.handle_event("A", "hurt")
        game.load_named("Adjusted")
        self.assertEqual(game.records["A"], final)

    def test_custom_validation_and_failed_log_roll_back_entire_adjustment(self):
        game = self.open()
        for value in ("", "words", True, None, float("nan"), float("inf"), "-1.01", "1.0000000000000000001"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                game.handle_event("A", "custom", value)
        before = read_slot(game.db, "live")
        game.db.execute("""CREATE TRIGGER fail_custom BEFORE INSERT ON events WHEN NEW.action='custom'
                           BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            game.handle_event("A", "custom", ".375")
        self.assertEqual(read_slot(game.db, "live"), before)
        self.assertEqual(game.db.execute("SELECT COUNT(*) FROM operation_log WHERE action='custom'").fetchone()[0], 0)

    def test_custom_trust_influences_future_dialogue_without_inventing_an_event(self):
        game = self.open()
        game.update_profile("C", 1, 8, 4)
        game.handle_event("C", "custom", ".75")
        self.assertIsNone(game.records["C"]["last_response"])
        line = game.handle_event("C", "take")
        self.assertIn("trust", line)
        self.assertNotIn("help", line)
        game.update_profile("B", -1, 8, 4)
        game.handle_event("B", "custom", "-.75")
        line = game.handle_event("B", "secure").lower()
        self.assertIn("thank", line)
        self.assertNotIn("took", line)
        self.assertNotIn("hurt", line)

    def test_signed_recall_changes_only_the_response_to_opposing_events(self):
        game = self.open(())
        positive_memory = .1 / 1.1
        wariness = .2 / 1.2
        for first, second in (("help", "take"), ("take", "help")):
            for epsilon in (-1, 0, 1):
                with self.subTest(first=first, epsilon=epsilon):
                    name = f"{first}{epsilon}"
                    game.add_npc(name, epsilon, 8, 4)
                    game.handle_event(name, first)
                    self.assertEqual(game.records[name]["last_recall"], 0)
                    game.handle_event(name, second)
                    rec = game.records[name]
                    if second == "take":
                        recall = positive_memory if epsilon > 0 else 0
                        r, s = positive_memory + recall, .2
                    else:
                        recall = -wariness if epsilon < 0 else 0
                        r, s = .10, wariness - recall
                    self.assertAlmostEqual(rec["last_recall"], recall)
                    self.assertAlmostEqual(rec["last_response"], 2 * (r - s) / (r + s + 2))
                    self.assertAlmostEqual(rec["positive_trust"], positive_memory)
                    self.assertAlmostEqual(rec["negative_trust"], -wariness)
                    game.handle_event(name, "help")
                    last = json.loads(game.recent_events(1)[0]["details"])
                    self.assertEqual((last["g"], last["h"], last["recall"]), (0, 0, 0))
                    self.assertEqual(last["positive_trust"], rec["positive_trust"])
                    self.assertEqual(last["negative_trust"], rec["negative_trust"])

    def test_epsilon_bounds_signed_zero_and_failed_inputs(self):
        game = self.open(())
        for name, text, expected in (("positive", "＋１", 1), ("negative", "−1", -1),
                                     ("zero", "-0.0", 0), ("plus zero", "+0", 0)):
            game.add_npc(name, text)
            self.assertEqual(game.records[name]["epsilon"], expected)
        game.save()
        before = game.records
        for text in ("1.01", "−1.01", "1.000000000000000001", "-1.000000000000000001"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, "between -1 and"):
                    game.update_profile("positive", text, 4, 8)
                with self.assertRaises(ValueError):
                    game.add_npc("Invalid", text)
        self.assertEqual(game.records, before)
        with self.assertRaisesRegex(ValueError, "too small"):
            game.update_profile("zero", "1e-999", 8, 4)
        game.load()
        self.assertEqual(game.records, before)

    def test_half_life_edits_start_at_the_current_day(self):
        game = self.open(())
        game.add_npc("Lin", .5, 8, 4)
        game.handle_event("Lin", "help")
        game.handle_event("Lin", "take")
        original = game.records["Lin"]
        game.advance_time(8)
        game.update_profile("Lin", -.5, 2, 2)
        at_edit = game.records["Lin"]
        self.assertAlmostEqual(at_edit["positive_trust"], original["positive_trust"] / 2)
        self.assertAlmostEqual(at_edit["negative_trust"], original["negative_trust"] / 4)
        game.advance_time(2)
        positive, negative = trust_at(at_edit, game.game_day)
        self.assertAlmostEqual(positive, at_edit["positive_trust"] / 2)
        self.assertAlmostEqual(negative, at_edit["negative_trust"] / 2)
        game.reset()
        self.assertEqual(trust_at(game.records["Lin"], game.game_day), (0, 0))
        self.assertIsNone(game.records["Lin"]["last_response"])

    def test_save_button_can_repair_a_legacy_epsilon_and_keep_old_interactions(self):
        game = self.open()
        game.select("A")
        game.advance_time(2.5)
        game.handle_event("A", "help")
        game.save()
        game.db.execute("UPDATE npcs SET epsilon=2 WHERE npc_id='A'")
        game.close()
        game = self.open()
        with self.assertRaisesRegex(ValueError, "between -1 and"):
            game.save_profile_checkpoint("A", "2.0", 8, 4)
        with self.assertRaisesRegex(ValueError, "between -1 and"):
            game.handle_event("A", "take")
        self.assertEqual(game.records["A"]["take_count"], 0)
        game.save_profile_checkpoint("A", "-0", 8, 4)
        values = game.db.execute("SELECT epsilon FROM npcs WHERE npc_id='A' ORDER BY slot").fetchall()
        self.assertEqual([row[0] for row in values], [0.0, 0.0])
        self.assertTrue(game.records["A"]["favor_done"])
        self.assertFalse(game.records["A"]["rescued"])
        game.handle_event("A", "help")
        self.assertEqual(json.loads(game.recent_events(1)[0]["details"])["g"], 0)
        self.assertEqual(game.load(), "A")
        self.assertEqual(game.game_day, 2.5)
        self.assertEqual(game.recent_events(1)[0]["action"], "profile")

    def test_saving_an_edited_profile_rolls_back_on_checkpoint_failure(self):
        game = self.open()
        game.select("A")
        game.save()
        before = game.records
        history = game.recent_events(-1)
        game.db.execute("""CREATE TRIGGER fail_save BEFORE INSERT ON npcs
                           WHEN NEW.slot='saved' BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            game.save_profile_checkpoint("A", "-0.3", 2, 7)
        self.assertEqual(game.records, before)
        self.assertEqual(game.recent_events(-1), history)
        self.assertEqual(game.load(), "A")
        self.assertEqual(game.records, before)

    def test_v1_database_and_external_save_keep_roster_history_and_profile(self):
        old = self.folder / "old.sqlite3"
        with sqlite3.connect(old) as db:
            for statement in V1_SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute("PRAGMA user_version = 1")
            for slot in ("live", "saved"):
                db.execute("INSERT INTO worlds VALUES (?, 3, 'A')", (slot,))
                db.execute("INSERT INTO npcs VALUES (?, 'A', 0, 1.2, 8, 4, 0, 3, 1, 1, 'Old line', '{}')", (slot,))
                db.execute("INSERT INTO events VALUES (?, 1, 3, 'A', 'take', '{}')", (slot,))
            db.execute("INSERT INTO operation_log (game_day,npc_id,action,details) VALUES (3,'A','take','{}')")
        db.close()
        original = old.read_bytes()
        game = self.open(())
        self.assertEqual(game.load(old), "A")
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(game.records["A"]["last_reaction"], "Old line")
        self.assertEqual(game.records["A"]["positive_trust"], 0)
        with self.assertRaisesRegex(ValueError, "before saving"):
            game.save()
        upgraded = NPCSystem((), db_path=old)
        self.addCleanup(upgraded.close)
        self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.assertEqual(upgraded.load(), "A")
        self.assertEqual(upgraded.records["A"]["epsilon"], 1.2)
        self.assertEqual(upgraded.recent_events(1)[0]["action"], "take")
        self.assertEqual(upgraded.db.execute("SELECT count(*) FROM operation_log WHERE action='take'").fetchone()[0], 1)
        upgraded.update_profile("A", 0, 8, 4)
        upgraded.save()
        upgraded.handle_event("A", "take")
        self.assertEqual(upgraded.load(), "A")
        self.assertEqual(upgraded.records["A"]["take_count"], 1)

    def test_named_saves_restore_entire_world_and_independent_timelines_after_restart(self):
        g = self.open()
        g.advance_time(2.25)
        g.add_npc("商人", -.35, 6.5, 3.25)
        g.handle_event("商人", "take")
        g.advance_time(2)
        g.handle_event("商人", "help")
        g.delete_npc("C")
        g.select("商人")
        g.db.execute("UPDATE npcs SET extra_json=? WHERE slot='live' AND npc_id='商人'",
                     (json.dumps({"note": "角色扩展数据"}),))
        first = read_slot(g.db, "live")
        self.assertEqual(g.save_named("  相遇  "), "相遇")
        g.advance_time(4)
        g.update_profile("商人", .75, 9, 2)
        g.delete_npc("B")
        g.handle_event("商人", "take")
        g.add_npc("C", 1, 1, 2)
        second = read_slot(g.db, "live")
        g.save_named("告别")
        g.reset()
        g.close()
        g = self.open()
        self.assertEqual(g.list_saves(), {"相遇": (4.25, 3), "告别": (8.25, 3)})
        log_before = g.db.execute("SELECT COUNT(*) FROM operation_log").fetchone()[0]
        for name, expected in (("相遇", first), ("告别", second), ("相遇", first)):
            self.assertEqual(g.load_named(name), expected["worlds"][0][1])
            self.assertEqual(read_slot(g.db, "live"), expected)
        self.assertEqual(g.db.execute("SELECT COUNT(*) FROM operation_log").fetchone()[0], log_before + 3)
        self.assertEqual(g.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_delete_selected_checkpoint_preserves_live_and_other_saves_after_restart(self):
        g = self.open()
        g.handle_event("A", "help")
        g.save_named("live")
        g.advance_time(2)
        g.save_named("村口")
        kept = read_slot(g.db, "named/村口")
        g.handle_event("B", "take")
        current = read_slot(g.db, "live")
        g.delete_named("live", expected_revision=g.save_revision("live"))
        for table in ("worlds", "npcs", "events"):
            self.assertIsNone(g.db.execute(f"SELECT 1 FROM {table} WHERE slot='named/live'").fetchone())
        self.assertEqual(g.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        g.close()
        g = self.open()
        self.assertEqual(read_slot(g.db, "live"), current)
        self.assertEqual(list(g.list_saves()), ["村口"])
        with self.assertRaises(FileNotFoundError):
            g.load_named("live")
        g.load_named("村口")
        self.assertEqual(read_slot(g.db, "live"), kept)
        g.delete_named("村口", expected_revision=g.save_revision("村口"))
        self.assertEqual(g.list_saves(), {})

    def test_delete_confirmation_expires_after_overwrite_or_name_reuse(self):
        a, b = self.open(), self.open()
        a.save_named("村口")
        first = a.save_revision("村口")
        b.save_named("村口", expected_revision=first)
        with self.assertRaises(ValueError):
            a.delete_named("村口", expected_revision=first)
        second = b.save_revision("村口")
        b.delete_named("村口", expected_revision=second)
        b.save_named("村口")
        for stale in (first, second):
            with self.assertRaises(ValueError):
                a.delete_named("村口", expected_revision=stale)
        self.assertEqual(list(a.list_saves()), ["村口"])

    def test_deleted_legacy_save_stays_out_of_list_even_when_json_is_present(self):
        path = self.folder / "npc_save.json"
        data = json.dumps({"version": 1, "records": {}, "selected_id": None})
        path.write_text(data, encoding="utf-8")
        for import_first in (False, True):
            with self.subTest(import_first=import_first):
                self.path = self.folder / f"legacy-{import_first}.sqlite3"
                g = self.open(())
                if import_first:
                    g.load_named(LEGACY_SAVE_NAME)
                g.delete_named(LEGACY_SAVE_NAME, expected_revision=g.save_revision(LEGACY_SAVE_NAME))
                g.close()
                g = self.open(())
                self.assertEqual(g.list_saves(), {})
                with self.assertRaises(FileNotFoundError):
                    g.load_named(LEGACY_SAVE_NAME)
                self.assertEqual(path.read_text(encoding="utf-8"), data)
                g.save_named(LEGACY_SAVE_NAME)
                self.assertEqual(g.list_saves(), {LEGACY_SAVE_NAME: (0, 0)})
                g.delete_named(LEGACY_SAVE_NAME, expected_revision=g.save_revision(LEGACY_SAVE_NAME))
                self.assertEqual(g.list_saves(), {})
                path.write_text(json.dumps({"version": 1, "records": {"新角色": {}}}), encoding="utf-8")
                self.assertIn(LEGACY_SAVE_NAME, g.list_saves())
                path.write_text(data, encoding="utf-8")

    def test_duplicate_needs_current_confirmation_and_draft_is_applied_only_on_success(self):
        a, b = self.open(), self.open()
        a.select("A")
        a.save_named("村口")
        a.save_named("其他")
        original = read_slot(a.db, "named/村口")
        before = read_slot(a.db, "live")
        draft = ("A", .5, 2, 12)
        old_log = a.db.execute("SELECT COUNT(*) FROM operation_log").fetchone()[0]
        with self.assertRaises(SaveNameConflict) as pending:
            a.save_named(" 村口 ", profile_update=draft)
        self.assertEqual(read_slot(a.db, "live"), before)
        self.assertEqual(read_slot(a.db, "named/村口"), original)
        self.assertEqual(a.db.execute("SELECT COUNT(*) FROM operation_log").fetchone()[0], old_log)
        b.advance_time(.5)
        b.save_named("村口", expected_revision=pending.exception.revision)
        with self.assertRaises(SaveNameConflict) as changed:
            a.save_named("村口", expected_revision=pending.exception.revision, profile_update=draft)
        self.assertNotEqual(changed.exception.revision, pending.exception.revision)
        self.assertEqual(a.records["A"]["epsilon"], 0)
        a.save_named("村口", expected_revision=changed.exception.revision, profile_update=draft)
        self.assertEqual(a.list_saves(), {"其他": (0, 3), "村口": (.5, 3)})
        self.assertEqual(read_slot(a.db, "named/其他"), original)
        a.load_named("其他")
        self.assertEqual(a.records["A"]["epsilon"], 0)
        a.load_named("村口")
        self.assertEqual(tuple(a.records["A"][k] for k in ("epsilon","positive_half_life","negative_half_life")),
                         draft[1:])

    def test_invalid_names_unicode_and_missing_load_keep_saves_isolated(self):
        g = self.open(())
        self.assertEqual(g.list_saves(), {})
        for name in ("", "   ", "\n", "a\u2028b", "a\tb", None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                g.save_named(name)
        self.assertEqual(g.save_named("Cafe\u0301"), "Café")
        with self.assertRaises(SaveNameConflict):
            g.save_named("Café")
        g.advance_time(1)
        for name in ("live", "saved", "带/斜线 ' 和空格", LEGACY_SAVE_NAME):
            g.save_named(name)
        self.assertEqual(len(g.list_saves()), 5)
        g.advance_time(1)
        before = read_slot(g.db, "live")
        with self.assertRaises(FileNotFoundError):
            g.load_named("不存在")
        self.assertEqual(read_slot(g.db, "live"), before)
        g.load_named("live")
        self.assertEqual((g.game_day, g.records), (1, {}))
        g.load_named("Cafe\u0301")
        self.assertEqual(g.game_day, 0)

    def test_partial_named_overwrite_and_failed_load_both_roll_back(self):
        g = self.open()
        g.select("A")
        g.handle_event("A", "help")
        g.save_named("战后")
        old = read_slot(g.db, "named/战后")
        g.advance_time(12)
        live = read_slot(g.db, "live")
        with self.assertRaises(SaveNameConflict) as pending:
            g.save_named("战后")
        log = [tuple(r) for r in g.db.execute("SELECT * FROM operation_log ORDER BY id")]
        g.db.execute("""CREATE TRIGGER fail_replace BEFORE INSERT ON events WHEN NEW.slot='named/战后'
                        BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            g.save_named("战后", expected_revision=pending.exception.revision, profile_update=("A", .7, 1, 5))
        g.db.execute("""CREATE TRIGGER fail_restore BEFORE INSERT ON events WHEN NEW.slot='live'
                        BEGIN SELECT RAISE(ABORT, 'read failed'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            g.load_named("战后")
        self.assertEqual(read_slot(g.db, "named/战后"), old)
        self.assertEqual(read_slot(g.db, "live"), live)
        self.assertEqual([tuple(r) for r in g.db.execute("SELECT * FROM operation_log ORDER BY id")], log)
        self.assertEqual(g.db.execute("SELECT revision FROM worlds WHERE slot='named/战后'").fetchone()[0],
                         pending.exception.revision)

    def test_v2_single_checkpoint_is_listed_alongside_named_games_after_migration(self):
        with sqlite3.connect(self.path) as db:
            for sql in (*V1_SCHEMA, *MIGRATE_V1):
                db.execute(sql)
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute("PRAGMA user_version=2")
            for slot, day in (("live", 5), ("saved", 2)):
                db.execute("INSERT INTO worlds VALUES (?,?, 'A')", (slot, day))
                db.execute("""INSERT INTO npcs (slot,npc_id,position,epsilon,positive_half_life,negative_half_life,
                           created_day,rescued,take_count,last_reaction,positive_trust)
                           VALUES (?, 'A', 0, -.1, 4, 6, 0, 1, 1, 'old reaction', .3)""", (slot,))
                db.execute("INSERT INTO events VALUES (?,1,?,'A','help','{}')", (slot, day))
        g = self.open(())
        self.assertEqual(g.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(g.list_saves(), {LEGACY_SAVE_NAME: (2, 1)})
        g.save_named("当前")
        self.assertEqual(g.load_named(LEGACY_SAVE_NAME), "A")
        self.assertEqual(g.game_day, 2)
        self.assertEqual((g.records["A"]["positive_trust"], g.recent_events(1)[0]["game_day"]), (.3, 2))
        g.load_named("当前")
        self.assertEqual(g.game_day, 5)
        self.assertEqual(g.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_json_checkpoint_can_be_selected_without_blocking_other_names(self):
        path = self.folder / "npc_save.json"
        g = self.open(())
        path.write_text("{", encoding="utf-8")
        g.save_named("空名单")
        self.assertEqual(g.list_saves(), {LEGACY_SAVE_NAME: (None, None), "空名单": (0, 0)})
        with self.assertRaises(SaveNameConflict):
            g.save_named(LEGACY_SAVE_NAME)
        with self.assertRaises(ValueError):
            g.load_named(LEGACY_SAVE_NAME)
        g.load_named("空名单")
        path.write_text(json.dumps({"version": 1, "selected_id": "X", "records": {
            "X": {"rescued": True, "take_count": 1, "last_reaction": "旧对白"}}}), encoding="utf-8")
        self.assertEqual(g.load_named(LEGACY_SAVE_NAME), "X")
        self.assertEqual(g.list_saves()[LEGACY_SAVE_NAME], (0, 1))
        self.assertEqual(g.records["X"]["last_reaction"], "旧对白")


class ExcelRosterTests(unittest.TestCase):
    header = ("姓名", "正半衰期（游戏日）", "负半衰期（游戏日）", "人格小量")

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.database = self.folder / "npc_memory.sqlite3"
        self.game = NPCSystem(db_path=self.database)
        self.addCleanup(self.game.close)

    def workbook(self, rows, *, hidden_first=False):
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        if hidden_first:
            sheet.append(("不会被读入", 0, 0, 2))
            sheet.sheet_state = "hidden"
            sheet = book.create_sheet()
        sheet.title = "村民"
        for row in rows:
            sheet.append(row)
        path = self.folder / "角色 名单.xlsx"
        book.save(path)
        book.close()
        return path

    def snapshot(self):
        return {table: [tuple(r) for r in self.game.db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in ("worlds", "npcs", "events", "operation_log")}

    def test_header_gaps_extra_columns_and_imported_npcs_join_the_game(self):
        g = self.game
        g.advance_time(2.5)
        path = self.workbook([(), self.header, ("林舟", 2, 4.5, 1, "备注"), (),
                              ("石岚", 3, 6, -1), ("阿禾", 8, 4, 0)], hidden_first=True)
        self.assertEqual(g.import_excel(path), ["林舟", "石岚", "阿禾"])
        self.assertEqual(g.selected_id, "林舟")
        for name, expected in (("林舟", (2, 4.5, 1)), ("石岚", (3, 6, -1)), ("阿禾", (8, 4, 0))):
            rec = g.records[name]
            self.assertEqual((rec["positive_half_life"], rec["negative_half_life"], rec["epsilon"]), expected)
            self.assertEqual(rec["created_day"], 2.5)
        g.handle_event("林舟", "help")
        g.handle_event("林舟", "take")
        self.assertGreater(g.records["林舟"]["last_recall"], 0)
        g.advance_time(2)
        self.assertAlmostEqual(trust_at(g.records["林舟"], g.game_day)[0], g.records["林舟"]["positive_trust"] / 2)
        g.handle_event("石岚", "take")
        g.handle_event("石岚", "help")
        self.assertLess(g.records["石岚"]["last_recall"], 0)
        g.save()
        saved = g.records
        g.delete_npc("阿禾")
        g.close()
        reopened = NPCSystem(db_path=self.database)
        self.addCleanup(reopened.close)
        self.assertNotIn("阿禾", reopened.records)
        reopened.load()
        self.assertEqual(reopened.records, saved)

    def test_reports_all_row_and_column_errors_and_leaves_live_and_saved_intact(self):
        self.game.select("B")
        self.game.save()
        before = self.snapshot()
        path = self.workbook([
            self.header, ("有效", 8, 4, .2), (), ("  有效  ", -2, None, 1.01),
            ("A", "8", False, "文字"), (), (None, date(2026, 1, 1), 0, -1.01),
            ("缺公式结果", 8, "#DIV/0!", "=1/2"),
        ])
        with self.assertRaises(ExcelImportError) as caught:
            self.game.import_excel(path)
        error = caught.exception
        self.assertEqual(error.sheet, "村民")
        for row, col in ((4, "A"), (4, "B"), (4, "C"), (4, "D"), (5, "A"), (5, "B"),
                         (5, "C"), (5, "D"), (7, "A"), (7, "B"), (7, "C"), (7, "D"),
                         (8, "C"), (8, "D")):
            self.assertIn(f"Row {row}, column {col}", str(error))
        self.assertIn("from row 2", str(error))
        self.assertEqual(len(error.issues), 14)
        self.assertEqual(self.snapshot(), before)
        corrected = self.workbook([self.header, ("有效", 8, 4, .2), ("更正", 2.25, 3, -.25)])
        self.assertEqual(self.game.import_excel(corrected), ["有效", "更正"])
        self.game.load()
        self.assertNotIn("有效", self.game.records)

    def test_headerless_first_row_and_reimport_of_deleted_name(self):
        self.game.delete_npc("A")
        path = self.workbook([("A", 1.5, 6, -.125), ("name", 6, 1.5, 0)])
        self.assertEqual(self.game.import_excel(path), ["A", "name"])
        self.assertEqual(self.game.records["A"]["epsilon"], -.125)
        path = self.workbook([("姓名", "8", 4, 0)])
        with self.assertRaisesRegex(ExcelImportError, "Row 1, column B"):
            self.game.import_excel(path)

    def test_cached_numeric_formula_and_stale_used_range(self):
        raw = self.workbook([self.header, (), ("公式角色", "=3+5", 4, -.125)])
        path = self.folder / "Excel 计算结果.xlsx"
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with ZipFile(raw) as original, ZipFile(path, "w") as output:
            for entry in original.infolist():
                data = original.read(entry)
                if entry.filename == "xl/worksheets/sheet1.xml":
                    tree = ElementTree.fromstring(data)
                    tree.find("s:dimension", ns).set("ref", "A1:A1")
                    tree.find(".//s:c[@r='B3']/s:v", ns).text = "8"
                    data = ElementTree.tostring(tree, encoding="utf-8")
                output.writestr(entry, data)
        self.assertEqual(self.game.import_excel(path), ["公式角色"])
        self.assertEqual(self.game.records["公式角色"]["positive_half_life"], 8)

    def test_empty_unreadable_or_unsupported_workbooks(self):
        before = self.snapshot()
        for rows in ([], [self.header, ()]):
            with self.assertRaisesRegex(ExcelImportError, "No NPCs to import"):
                self.game.import_excel(self.workbook(rows))
        bad = self.folder / "损坏.xlsx"
        bad.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "Cannot read"):
            self.game.import_excel(bad)
        with self.assertRaisesRegex(ValueError, "format"):
            self.game.import_excel(self.folder / "wrong.csv")
        self.assertEqual(self.snapshot(), before)

    def test_database_error_during_second_insert_rolls_back_first_and_log(self):
        self.game.select("B")
        self.game.save()
        before = self.snapshot()
        self.game.db.execute("""CREATE TRIGGER block_second BEFORE INSERT ON npcs
                                WHEN NEW.npc_id='Second' BEGIN SELECT RAISE(ABORT, 'test'); END""")
        path = self.workbook([("First", 8, 4, 0), ("Second", 8, 4, 0)])
        with self.assertRaises(sqlite3.IntegrityError):
            self.game.import_excel(path)
        self.assertEqual(self.snapshot(), before)

    def test_binary_xls_imports_numeric_cells(self):
        # Small BIFF2 worksheet with a text name and three genuine NUMBER records.
        def record(kind, data):
            return struct.pack("<HH", kind, len(data)) + data

        data = record(9, struct.pack("<HH", 0, 16)) + record(0x42, struct.pack("<H", 1252))
        attr = bytes(3)
        data += record(4, struct.pack("<HH3sB", 0, 0, attr, 3) + b"Old")
        for column, value in enumerate((6.5, 3, -.5), start=1):
            data += record(3, struct.pack("<HH3sd", 0, column, attr, value))
        path = self.folder / "old.XLS"
        path.write_bytes(data + record(10, b""))
        self.assertEqual(self.game.import_excel(path), ["Old"])
        self.assertEqual(self.game.records["Old"]["positive_half_life"], 6.5)
        self.assertEqual(self.game.records["Old"]["epsilon"], -.5)


if __name__ == "__main__":
    unittest.main()
