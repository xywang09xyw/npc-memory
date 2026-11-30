"""Open this file in VS Code and run it with the project's Python interpreter."""

import json
import sqlite3
from pathlib import Path

import pygame
import pygame_gui

from npc_import_dialogs import ImportMenu, ImportReport, ProfileDialog, choose_excel_file
from npc_save_dialogs import LoadDialog, OverwriteDialog, SaveDialog
from npc_storage import DB_PATH, transaction
from npc_system import DEFAULT_NPC_IDS, NPCSystem, SaveNameConflict, trust_at


WINDOW_SIZE = (1024, 680)
WINDOW_TITLE = "NPC Memory | Control panel v2.3.1"
PAGE_SIZE = 6
NPC_RADIUS = 21
BG, CARD, BORDER = "#101923", "#192634", "#314457"
TEXT, MUTED, ACCENT = "#eff4f8", "#acbfcd", "#81daca"
ERROR = "#ffada8"


def visible_positions(records, page):
    start = page * PAGE_SIZE
    return {
        name: (115 + (i % 3) * 188, 150 + (i // 3) * 84)
        for i, name in enumerate(list(records)[start:start + PAGE_SIZE])
    }


def ui_font():
    path = pygame.font.match_font("microsoftyahei,notosanscjksc,pingfangsc,wenquanyimicrohei")
    if path:
        return path
    for path in (Path("/mnt/c/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/msyh.ttc")):
        if path.is_file():
            return str(path)
    return pygame.font.match_font("segoeui,notosans,dejavusans")


def short(value):
    return format(value, ".10g")


def signed(value):
    return "0.000" if abs(value) < 0.0005 else f"{value:+.3f}"


def recall_label(epsilon):
    if not -1 <= epsilon <= 1:
        return "out of range — edit profile"
    if epsilon > 0:
        return "recalls positive trust"
    if epsilon < 0:
        return "recalls negative trust"
    return "neutral"


def fit(text, font, width):
    if font.size(text)[0] <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if font.size(text[:mid] + "…")[0] <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low] + "…"


class ControlPanel:
    def __init__(self, game, screen):
        self.game = game
        self.screen = screen
        self.database_path = game.db.execute("PRAGMA database_list").fetchone()["file"] or ":memory:"
        self.page = 0
        self.dialog = None
        self.dialog_stack = []
        self.import_directory = Path.cwd()
        self.error = False
        self.status = "Current session is saved automatically."
        font_path = ui_font()
        self.fonts = {size: pygame.font.Font(font_path, size) for size in (13, 15, 17, 20, 25)}
        theme = {
            "button": {"colours": {"normal_bg": "#2a4051", "hovered_bg": "#395669",
                                   "normal_text": TEXT, "normal_border": BORDER}},
            "text_entry_line": {"colours": {"dark_bg": "#101c29", "normal_border": "#486071",
                                            "selected_border": ACCENT, "normal_text": TEXT}},
            "#submit": {"colours": {"normal_bg": "#216d63", "hovered_bg": "#278477",
                                 "normal_text": "#ffffff", "normal_border": "#39978a"}},
            "#field_label": {"misc": {"text_horiz_alignment": "left"}},
            "#field_error": {"misc": {"text_horiz_alignment": "left"}, "colours": {"normal_text": ERROR}},
            "#delete": {"colours": {"normal_bg": "#463139", "hovered_bg": "#694046",
                                    "normal_text": "#f4d7d8", "normal_border": "#79505a"}},
        }
        if font_path:
            for element, size in (("button", 15), ("label", 15), ("text_box", 16), ("text_entry_line", 17)):
                theme.setdefault(element, {})["font"] = {"name": "npc_ui", "size": str(size), "regular_path": font_path}
        self.manager = pygame_gui.UIManager(WINDOW_SIZE, theme_path=theme)

        def entry(rect, value="", hint=""):
            return pygame_gui.elements.UITextEntryLine(
                pygame.Rect(rect), manager=self.manager, initial_text=value, placeholder_text=hint,
            )

        def button(text, rect, object_id=None):
            return pygame_gui.elements.UIButton(
                pygame.Rect(rect), text, manager=self.manager, object_id=object_id,
            )

        self.days = entry((624, 404, 172, 37), "1")
        self.buttons = {
            "import": button("导入 NPC", (172, 81, 118, 34), "#submit"),
            "edit": button("编辑参数", (846, 81, 134, 34)),
            "advance": button("Advance", (811, 404, 169, 37)),
            "delete": button("Delete NPC", (296, 332, 106, 33), "#delete"),
            "help": button("Help", (413, 332, 72, 33)),
            "take": button("Take", (495, 332, 76, 33)),
            "save": button("存档", (624, 557, 83, 35)),
            "load": button("读档", (716, 557, 83, 35)),
            "reset": button("Reset interactions", (810, 557, 170, 35)),
            "previous": button("Prev", (447, 83, 58, 29)),
            "next": button("Next", (513, 83, 58, 29)),
        }
        self.refresh(follow=True)
        invalid = next((name for name, rec in self.records.items() if not -1 <= rec["epsilon"] <= 1), None)
        if invalid:
            self.error = True
            self.status = f"Saved ε for {invalid} is outside [-1, +1]. Select the NPC and edit its profile."

    def refresh(self, *, follow=False):
        with transaction(self.game.db, write=False):
            self.day = self.game.game_day
            self.selected = self.game.selected_id
            self.records = self.game.records
            self.activity = self.game.recent_events(3)
        self.pages = max(1, (len(self.records) + PAGE_SIZE - 1) // PAGE_SIZE)
        if follow and self.selected is not None:
            self.page = list(self.records).index(self.selected) // PAGE_SIZE
        self.page = min(self.page, self.pages - 1)
        for key in ("help", "take", "edit", "delete"):
            control = self.buttons[key]
            if self.selected is None:
                control.disable()
            else:
                control.enable()
        for key, enabled in (("previous", self.page > 0), ("next", self.page < self.pages - 1)):
            control = self.buttons[key]
            if self.pages == 1:
                control.hide()
            else:
                control.show()
                if enabled:
                    control.enable()
                else:
                    control.disable()

    def close_dialog(self):
        if self.dialog is not None and self.dialog.alive():
            self.dialog.kill()
        self.dialog = self.dialog_stack.pop() if self.dialog_stack else None
        if self.dialog is not None:
            self.dialog.show()
            if isinstance(self.dialog, SaveDialog):
                self.manager.set_focus_set(self.dialog.name)

    def push_dialog(self, child):
        if self.dialog is not None:
            self.dialog.hide()
            self.dialog_stack.append(self.dialog)
        self.dialog = child

    def open_save(self, profile_update=None):
        self.push_dialog(SaveDialog(self.manager, self.day, len(self.records), profile_update))

    def write_save(self, form, confirmation=None):
        requested_name = confirmation.name if confirmation else form.name.get_text()
        revision = confirmation.revision if confirmation else None
        try:
            name = self.game.save_named(requested_name, expected_revision=revision,
                                        profile_update=form.profile_update)
        except SaveNameConflict as conflict:
            if self.dialog is not form:
                self.close_dialog()
            self.push_dialog(OverwriteDialog(self.manager, form, conflict, changed=revision is not None))
            return
        except (ValueError, OSError, sqlite3.Error) as exc:
            if self.dialog is not form:
                self.close_dialog()
            form.feedback.set_text(str(exc))
            return
        while self.dialog is not None:
            self.close_dialog()
        self.refresh(follow=True)
        self.error = False
        self.status = f"已保存「{name}」。"

    def delete_save(self, dialog):
        try:
            if dialog.pending_delete is None:
                name = dialog.choices.get_single_selection()
                revision = self.game.save_revision(name)
                if revision is None:
                    raise FileNotFoundError(f"找不到存档「{name}」。")
                dialog.ask_delete(name, revision)
                return
            name, revision = dialog.pending_delete
            self.game.delete_named(name, expected_revision=revision)
            message = f"已删除「{name}」。"
        except (ValueError, OSError, sqlite3.Error) as exc:
            message = str(exc)
        dialog.cancel_delete()
        try:
            dialog.set_saves(self.game.list_saves())
        except (OSError, sqlite3.Error) as exc:
            message += f" 列表刷新失败：{exc}"
        dialog.detail.set_text(message)

    def handle_save_dialog(self, dialog, event):
        if isinstance(dialog, LoadDialog) and event.type in (
            pygame_gui.UI_SELECTION_LIST_NEW_SELECTION, pygame_gui.UI_SELECTION_LIST_DROPPED_SELECTION
        ) and event.ui_element is dialog.choices:
            dialog.selection_changed()
        elif event.type == pygame_gui.UI_BUTTON_PRESSED:
            if event.ui_element is dialog.cancel:
                self.close_dialog()
            elif isinstance(dialog, LoadDialog) and (
                (event.ui_element is dialog.delete and dialog.delete.is_enabled)
                or (event.ui_element is dialog.confirm_delete and dialog.pending_delete is not None)
            ):
                self.delete_save(dialog)
            elif event.ui_element is dialog.confirm and dialog.confirm.is_enabled and dialog.confirm.visible:
                if isinstance(dialog, OverwriteDialog):
                    self.write_save(dialog.form, dialog.conflict)
                elif isinstance(dialog, SaveDialog):
                    self.write_save(dialog)
                else:
                    name = dialog.choices.get_single_selection()
                    if name is None:
                        return
                    try:
                        self.game.load_named(name)
                    except (ValueError, OSError, sqlite3.Error) as exc:
                        dialog.detail.set_text(str(exc))
                        return
                    self.close_dialog()
                    self.page = 0
                    self.refresh(follow=True)
                    self.error = False
                    self.status = f"已读取「{name}」。"
        elif isinstance(dialog, SaveDialog) and event.type in (
            pygame_gui.UI_TEXT_ENTRY_CHANGED, pygame_gui.UI_TEXT_ENTRY_FINISHED
        ) and event.ui_element is dialog.name:
            if event.type == pygame_gui.UI_TEXT_ENTRY_CHANGED:
                dialog.feedback.set_text("")
            else:
                self.write_save(dialog)

    def open_file_picker(self):
        self.close_dialog()
        picked = choose_excel_file(self.manager, self.import_directory)
        if isinstance(picked, Path):
            self.import_file(picked)
        else:
            self.dialog = picked

    def import_file(self, path):
        self.close_dialog()
        self.import_directory = path.parent
        try:
            names = self.game.import_excel(path)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.error = True
            self.status = "Excel 导入失败，本次写入 0 个 NPC。"
            self.dialog = ImportReport(self.manager, f"{path.name}\n{exc}")
            return
        self.refresh(follow=True)
        self.error = False
        self.status = f"已从「{path.name}」导入 {len(names)} 个 NPC。"

    def handle_dialog(self, event):
        dialog = self.dialog
        escape = event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
        if isinstance(dialog, LoadDialog) and dialog.pending_delete is not None and (
            escape or (event.type == pygame_gui.UI_BUTTON_PRESSED and event.ui_element is dialog.cancel)
        ):
            dialog.cancel_delete()
        elif escape:
            self.close_dialog()
        elif event.type == pygame_gui.UI_WINDOW_CLOSE and event.ui_element is dialog:
            self.close_dialog()
        elif isinstance(dialog, (SaveDialog, LoadDialog, OverwriteDialog)):
            self.handle_save_dialog(dialog, event)
        elif event.type == pygame_gui.UI_FILE_DIALOG_PATH_PICKED and event.ui_element is dialog:
            self.import_file(Path(event.text))
        elif (event.type == pygame_gui.UI_SELECTION_LIST_DOUBLE_CLICKED_SELECTION
              and isinstance(dialog, pygame_gui.windows.UIFileDialog) and event.ui_element is dialog.file_selection_list):
            path = dialog.current_file_path
            if path is not None and path.name == event.text and path.is_file():
                self.import_file(path)
        elif (event.type == pygame_gui.UI_TEXT_ENTRY_CHANGED and isinstance(dialog, ProfileDialog)
              and event.ui_element is dialog.epsilon):
            dialog.check_epsilon()
        elif event.type == pygame_gui.UI_BUTTON_PRESSED:
            pressed = event.ui_element
            if isinstance(dialog, ImportMenu):
                if pressed is dialog.manual:
                    self.close_dialog()
                    self.dialog = ProfileDialog(self.manager)
                elif pressed is dialog.file:
                    self.open_file_picker()
            elif isinstance(dialog, ImportReport):
                if pressed is dialog.retry:
                    self.open_file_picker()
                elif pressed is dialog.close_button:
                    self.close_dialog()
                elif pressed is dialog.previous:
                    dialog.show_page(dialog.page - 1)
                elif pressed is dialog.next_page:
                    dialog.show_page(dialog.page + 1)
            elif isinstance(dialog, ProfileDialog):
                if pressed is dialog.cancel:
                    self.close_dialog()
                elif pressed in (dialog.confirm, dialog.save):
                    try:
                        name, *values = dialog.read_profile()
                        if dialog.npc_id is None:
                            self.game.add_npc(name, *values)
                            self.status = f"已导入 NPC「{name}」。"
                        elif pressed is dialog.save:
                            self.open_save((name, *values))
                            return
                        else:
                            self.game.update_profile(name, *values)
                            self.status = f"已更新「{name}」的参数。"
                    except (ValueError, OSError, sqlite3.Error) as exc:
                        dialog.feedback.set_text(str(exc))
                        return
                    self.close_dialog()
                    self.error = False
                    self.refresh(follow=True)

    def command(self, action):
        if action == "import":
            self.dialog = ImportMenu(self.manager)
            return
        elif action == "edit":
            self.dialog = ProfileDialog(self.manager, self.selected, self.records[self.selected])
            return
        elif action == "delete":
            self.game.delete_npc(self.selected)
            self.status = f"Deleted {self.selected}."
        elif action == "advance":
            day = self.game.advance_time(self.days.get_text())
            self.status = f"Advanced to game day {short(day)}."
        elif action in ("help", "take"):
            self.game.handle_event(self.selected, action)
            self.status = f"Recorded {action.title()} for {self.selected}."
        elif action == "save":
            self.open_save()
            return
        elif action == "load":
            self.dialog = LoadDialog(self.manager, self.game.list_saves())
            return
        elif action == "reset":
            self.game.reset()
            self.page = 0
            self.status = "Cleared interaction state. Profiles, time and history are retained."
        elif action in ("previous", "next"):
            self.page += -1 if action == "previous" else 1
            self.page = max(0, min(self.pages - 1, self.page))
            self.game.select(None)
        self.refresh()

    def handle(self, event):
        self.manager.process_events(event)
        try:
            if self.dialog is not None:
                self.handle_dialog(event)
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for name, position in visible_positions(self.records, self.page).items():
                    if pygame.Vector2(event.pos).distance_to(position) <= NPC_RADIUS:
                        self.game.select(name)
                        self.refresh()
                        self.error = False
                        self.status = f"Selected {name}."
                        break
            if event.type == pygame_gui.UI_BUTTON_PRESSED:
                for action, control in self.buttons.items():
                    if event.ui_element == control and control.is_enabled:
                        self.command(action)
                        self.error = False
                        break
        except (OSError, ValueError, OverflowError, sqlite3.Error) as exc:
            self.error = True
            self.status = str(exc)

    def text(self, content, x, y, size=15, color=TEXT, width=None, center=False):
        font = self.fonts[size]
        if width:
            content = fit(content, font, width)
        surface = font.render(content, True, color)
        self.screen.blit(surface, (x - surface.get_width() // 2 if center else x, y))

    def card(self, rect):
        pygame.draw.rect(self.screen, CARD, rect, border_radius=10)
        pygame.draw.rect(self.screen, BORDER, rect, width=1, border_radius=10)

    def draw(self):
        self.screen.fill(BG)
        self.text("NPC Memory", 23, 10, 25)
        self.text("Game day  " + short(self.day), 767, 15, 20, ACCENT, width=232)
        for rect in ((22, 70, 568, 237), (22, 319, 568, 162), (22, 493, 568, 136),
                     (604, 70, 398, 249), (604, 331, 398, 136), (604, 480, 398, 149)):
            self.card(rect)

        self.text(f"NPCs  ·  {len(self.records)}", 41, 81, 20)
        if not self.records:
            self.text("点击「导入 NPC」添加第一个角色。", 41, 153, 15, MUTED)
        if self.pages > 1:
            self.text(f"{self.page + 1} / {self.pages}", 382, 87, 13, MUTED)
        for name, pos in visible_positions(self.records, self.page).items():
            active = name == self.selected
            pygame.draw.circle(self.screen, "#71d2bd" if active else "#86abc5", pos, NPC_RADIUS)
            if active:
                pygame.draw.circle(self.screen, ACCENT, pos, NPC_RADIUS + 4, 2)
            self.text(name[0], pos[0], pos[1] - 15, 20, BG, width=32, center=True)
            self.text(name, pos[0], pos[1] + 25, 15, TEXT, width=168, center=True)

        self.text(self.selected or "Select an NPC", 41, 328, 20, width=245)
        if self.selected is not None:
            rec = self.records[self.selected]
            last = rec["last_interaction_day"]
            last_day = "—" if last is None else short(last)
            helped = "Yes" if rec["rescued"] else "No"
            self.text(f"Helped  {helped}     Takes  {rec['take_count']}     Added day  {short(rec['created_day'])}     Last interaction day  {last_day}",
                      41, 369, 13, MUTED, width=528)
            positive, negative = trust_at(rec, self.day)
            response = "—" if rec["last_response"] is None else signed(rec["last_response"])
            self.text(f"T+ {signed(positive)}     T− {signed(negative)}     Last R {response}     Last recall {signed(rec['last_recall'])}",
                      41, 411, 15, TEXT, width=528)
            self.text(rec["last_reaction"], 41, 444, 15, width=528)
        else:
            self.text("Choose a circle to view its profile and interactions.", 41, 383, 15, MUTED)

        self.text("Recent activity", 41, 501, 17)
        labels = {"add": "Added NPC", "delete": "Deleted NPC", "profile": "Updated profile", "help": "Help", "take": "Take",
                  "reset": "Reset interactions", "import": "Imported previous save"}
        for index, event in enumerate(self.activity):
            action = event["action"]
            description = labels.get(action, action)
            effect = ""
            if action == "advance":
                days = json.loads(event["details"])["days"]
                description = f"Advanced by {short(days)} game days"
            elif action in ("help", "take"):
                key = "g" if action == "help" else "h"
                intensity = json.loads(event["details"]).get(key)
                if intensity is None:
                    effect = "Effect unrecorded"
                elif intensity == 0:
                    effect = f"{key} = 0 (no effect)"
                else:
                    effect = f"{key} = {short(intensity)}"
            if event["npc_id"] is not None:
                description += "  ·  " + event["npc_id"]
            y = 537 + index * 26
            self.text(f"Day {short(event['game_day'])}", 41, y, 13, ACCENT, width=112)
            self.text(description, 158, y, 15, width=250 if effect else 406)
            if effect:
                self.text(effect, 414, y, 13, MUTED, width=153)

        self.text("NPC profile", 624, 81, 20)
        if self.selected is None:
            self.text("选择一个 NPC 查看或修改参数。", 624, 158, 15, MUTED, width=354)
        else:
            rec = self.records[self.selected]
            self.text("姓名", 624, 125, 13, MUTED)
            self.text(self.selected, 624, 146, 20, width=357)
            for label, key, x in (("正半衰期（游戏日）", "positive_half_life", 624),
                                  ("负半衰期（游戏日）", "negative_half_life", 811)):
                self.text(label, x, 187, 13, MUTED)
                self.text(short(rec[key]), x, 208, 17)
            epsilon = rec["epsilon"]
            epsilon_text = f"{epsilon:+.5g}" if epsilon else "0"
            self.text("人格小量 ε", 624, 247, 13, MUTED)
            self.text(f"{epsilon_text}   ({recall_label(epsilon)})", 624, 268, 17,
                      ACCENT if -1 <= epsilon <= 1 else ERROR, width=358)
        self.text("Game clock", 624, 341, 20)
        self.text("Advance by (game days)", 624, 376, 13, MUTED)
        self.text("Database", 624, 491, 20)
        self.text(self.database_path, 624, 524, 13, MUTED, width=356)
        self.text("存档时为当前进度命名，读档时从列表选择。", 624, 597, 13, MUTED, width=360)
        self.text(self.status, 23, 642, 15, ERROR if self.error else ACCENT, width=977)
        self.manager.draw_ui(self.screen)


def main(save_path=DB_PATH, npc_ids=DEFAULT_NPC_IDS):
    game = NPCSystem(npc_ids, db_path=save_path)
    try:
        pygame.init()
        screen = pygame.display.set_mode(WINDOW_SIZE)
        pygame.display.set_caption(WINDOW_TITLE)
        panel = ControlPanel(game, screen)
        print(f"Control panel: {Path(__file__).resolve()}\nSQLite database: {panel.database_path}", flush=True)
        clock = pygame.time.Clock()
        while True:
            dt = clock.tick(60) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return
                panel.handle(event)
            panel.manager.update(dt)
            panel.draw()
            pygame.display.flip()
    finally:
        game.close()
        pygame.quit()


if __name__ == "__main__":
    try:
        main()
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise SystemExit(f"NPC Memory: {exc}") from None
