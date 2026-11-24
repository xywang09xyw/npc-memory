"""Open this file in VS Code and run it with the project's Python interpreter."""

import json
import sqlite3
from pathlib import Path

import pygame
import pygame_gui

from npc_storage import DB_PATH, DEFAULT_PROFILE, transaction
from npc_system import DEFAULT_NPC_IDS, NPCSystem


WINDOW_SIZE = (1024, 680)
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
        self.page = 0
        self.error = False
        self.status = "Current session is saved automatically."
        font_path = ui_font()
        self.fonts = {size: pygame.font.Font(font_path, size) for size in (13, 15, 17, 20, 25)}
        theme = {
            "button": {"colours": {"normal_bg": "#2a4051", "hovered_bg": "#395669",
                                   "normal_text": TEXT, "normal_border": BORDER}},
            "text_entry_line": {"colours": {"dark_bg": "#101c29", "normal_border": "#486071",
                                            "selected_border": ACCENT, "normal_text": TEXT}},
            "#add": {"colours": {"normal_bg": "#216d63", "hovered_bg": "#278477",
                                 "normal_text": "#ffffff", "normal_border": "#39978a"}},
        }
        if font_path:
            theme["text_entry_line"]["font"] = {"name": "npc_input", "size": "17", "regular_path": font_path}
        self.manager = pygame_gui.UIManager(WINDOW_SIZE, theme_path=theme)

        def entry(rect, value="", hint=""):
            return pygame_gui.elements.UITextEntryLine(
                pygame.Rect(rect), manager=self.manager, initial_text=value, placeholder_text=hint,
            )

        def button(text, rect, object_id=None):
            return pygame_gui.elements.UIButton(
                pygame.Rect(rect), text, manager=self.manager, object_id=object_id,
            )

        self.name = entry((624, 144, 210, 37), hint="NPC name")
        self.epsilon = entry((846, 144, 134, 37), short(DEFAULT_PROFILE[0]))
        self.positive = entry((624, 213, 171, 37), short(DEFAULT_PROFILE[1]))
        self.negative = entry((809, 213, 171, 37), short(DEFAULT_PROFILE[2]))
        self.days = entry((624, 404, 172, 37), "1")
        self.buttons = {
            "add": button("Add NPC", (624, 267, 140, 36), "#add"),
            "update": button("Update selected", (777, 267, 203, 36)),
            "advance": button("Advance", (811, 404, 169, 37)),
            "help": button("Help", (413, 332, 72, 33)),
            "take": button("Take", (495, 332, 76, 33)),
            "save": button("Save", (624, 557, 83, 35)),
            "load": button("Load", (716, 557, 83, 35)),
            "reset": button("Reset interactions", (810, 557, 170, 35)),
            "previous": button("Prev", (447, 83, 58, 29)),
            "next": button("Next", (513, 83, 58, 29)),
        }
        self.refresh(fill=True, follow=True)

    def refresh(self, *, fill=False, follow=False):
        with transaction(self.game.db, write=False):
            self.day = self.game.game_day
            self.selected = self.game.selected_id
            self.records = self.game.records
            self.activity = self.game.recent_events(3)
        self.pages = max(1, (len(self.records) + PAGE_SIZE - 1) // PAGE_SIZE)
        if follow and self.selected is not None:
            self.page = list(self.records).index(self.selected) // PAGE_SIZE
        self.page = min(self.page, self.pages - 1)
        for key in ("help", "take", "update"):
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
        if fill:
            rec = self.records.get(self.selected)
            values = (rec["epsilon"], rec["positive_half_life"], rec["negative_half_life"]) if rec else DEFAULT_PROFILE
            self.name.set_text(self.selected or "")
            for field, value in zip((self.epsilon, self.positive, self.negative), values):
                field.set_text(str(value))

    def command(self, action):
        values = (self.epsilon.get_text(), self.positive.get_text(), self.negative.get_text())
        if action == "add":
            name = self.game.add_npc(self.name.get_text(), *values)
            self.status = f"Added {name}."
        elif action == "update":
            if self.name.get_text() != self.selected:
                raise ValueError("Select the NPC to edit its profile, or use Add NPC for a new name.")
            self.game.update_profile(self.selected, *values)
            self.status = f"Updated the profile for {self.selected}."
        elif action == "advance":
            day = self.game.advance_time(self.days.get_text())
            self.status = f"Advanced to game day {short(day)}."
        elif action in ("help", "take"):
            self.game.handle_event(self.selected, action)
            self.status = f"Recorded {action.title()} for {self.selected}."
        elif action == "save":
            self.game.save()
            self.status = "Saved the current session as a checkpoint."
        elif action == "load":
            self.game.load()
            self.page = 0
            self.status = "Restored the saved checkpoint."
        elif action == "reset":
            self.game.reset()
            self.page = 0
            self.status = "Cleared interaction state. Profiles, time and history are retained."
        elif action in ("previous", "next"):
            self.page += -1 if action == "previous" else 1
            self.page = max(0, min(self.pages - 1, self.page))
            self.game.select(None)
        self.refresh(fill=action in ("add", "update", "load", "reset", "previous", "next"),
                     follow=action in ("add", "load"))

    def handle(self, event):
        self.manager.process_events(event)
        try:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for name, position in visible_positions(self.records, self.page).items():
                    if pygame.Vector2(event.pos).distance_to(position) <= NPC_RADIUS:
                        self.game.select(name)
                        self.refresh(fill=True)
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
        if self.pages > 1:
            self.text(f"{self.page + 1} / {self.pages}", 382, 87, 13, MUTED)
        for name, pos in visible_positions(self.records, self.page).items():
            active = name == self.selected
            pygame.draw.circle(self.screen, "#71d2bd" if active else "#86abc5", pos, NPC_RADIUS)
            if active:
                pygame.draw.circle(self.screen, ACCENT, pos, NPC_RADIUS + 4, 2)
            self.text(name[0], pos[0], pos[1] - 15, 20, BG, width=32, center=True)
            self.text(name, pos[0], pos[1] + 25, 15, TEXT, width=168, center=True)

        self.text(self.selected or "Select an NPC", 41, 328, 20, width=361)
        if self.selected is not None:
            rec = self.records[self.selected]
            last = rec["last_interaction_day"]
            last_day = "—" if last is None else short(last)
            helped = "Yes" if rec["rescued"] else "No"
            self.text(f"Helped  {helped}     Takes  {rec['take_count']}     Added day  {short(rec['created_day'])}     Last interaction day  {last_day}",
                      41, 369, 13, MUTED, width=528)
            self.text(f"ε  {short(rec['epsilon'])}      L+  {short(rec['positive_half_life'])} d      L−  {short(rec['negative_half_life'])} d",
                      41, 396, 15, ACCENT, width=528)
            self.text(rec["last_reaction"], 41, 433, 15, width=528)
        else:
            self.text("Choose a circle to view its profile and interactions.", 41, 383, 15, MUTED)

        self.text("Recent activity", 41, 501, 17)
        labels = {"add": "Added NPC", "profile": "Updated profile", "help": "Help", "take": "Take",
                  "reset": "Reset interactions", "import": "Imported previous save"}
        for index, event in enumerate(self.activity):
            action = event["action"]
            description = labels.get(action, action)
            if action == "advance":
                days = json.loads(event["details"])["days"]
                description = f"Advanced by {short(days)} game days"
            if event["npc_id"] is not None:
                description += "  ·  " + event["npc_id"]
            y = 537 + index * 26
            self.text(f"Day {short(event['game_day'])}", 41, y, 13, ACCENT, width=112)
            self.text(description, 158, y, 15, width=406)

        self.text("NPC profile", 624, 81, 20)
        for text, x, y in (("Name", 624, 117), ("Personality ε", 846, 117),
                           ("Positive half-life (days)", 624, 186), ("Negative half-life (days)", 809, 186)):
            self.text(text, x, y, 13, MUTED)
        self.text("Game clock", 624, 341, 20)
        self.text("Advance by (game days)", 624, 376, 13, MUTED)
        self.text("Database", 624, 491, 20)
        self.text(Path(self.game.db_path).name, 624, 524, 15, MUTED, width=349)
        self.text("Save creates a checkpoint. Load restores it.", 624, 597, 13, MUTED)
        self.text(self.status, 23, 642, 15, ERROR if self.error else ACCENT, width=977)
        self.manager.draw_ui(self.screen)


def main(save_path=DB_PATH, npc_ids=DEFAULT_NPC_IDS):
    game = NPCSystem(npc_ids, db_path=save_path)
    try:
        pygame.init()
        screen = pygame.display.set_mode(WINDOW_SIZE)
        pygame.display.set_caption("NPC Memory | Control panel")
        panel = ControlPanel(game, screen)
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
