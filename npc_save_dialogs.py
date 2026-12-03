"""Modal controls for naming, choosing and replacing NPC game saves."""

from html import escape

import pygame
from pygame_gui.elements import UIButton, UILabel, UISelectionList, UITextBox, UITextEntryLine, UIWindow

from npc_import_dialogs import centered
from npc_system import display_save_name, save_choices


class SaveDialog(UIWindow):
    def __init__(self, manager, day, npc_count, profile_update=None):
        super().__init__(centered(manager, (526, 292)), manager, window_display_title="Save game")
        self.set_blocking(True)
        self.profile_update = profile_update
        UILabel(pygame.Rect(21, 12, 474, 25), f"Game day {day:g}  ·  NPCs: {npc_count}",
                manager, container=self, object_id="#field_label")
        UILabel(pygame.Rect(21, 53, 474, 25), "Save name", manager, container=self, object_id="#field_label")
        self.name = UITextEntryLine(pygame.Rect(21, 82, 474, 37), manager, container=self)
        self.feedback = UILabel(pygame.Rect(21, 128, 474, 30), "", manager, container=self, object_id="#field_error")
        self.cancel = UIButton(pygame.Rect(276, 194, 100, 36), "Cancel", manager, container=self)
        self.confirm = UIButton(pygame.Rect(388, 194, 107, 36), "Save", manager, container=self, object_id="#submit")
        manager.set_focus_set(self.name)


class OverwriteDialog(UIWindow):
    def __init__(self, manager, form, conflict, *, changed):
        super().__init__(centered(manager, (526, 258)), manager, window_display_title="Confirm overwrite")
        self.set_blocking(True)
        self.form = form
        self.conflict = conflict
        question = "This save changed while you were confirming. Overwrite the latest version?" if changed else "A save with this name already exists. Overwrite it with your current progress?"
        label = display_save_name(form.name.get_text().strip())
        self.message = UITextBox(f"{escape(label)}<br>{question}", pygame.Rect(20, 21, 478, 104),
                                 manager, container=self)
        self.cancel = UIButton(pygame.Rect(238, 155, 120, 36), "Go back", manager, container=self)
        self.confirm = UIButton(pygame.Rect(370, 155, 128, 36), "Overwrite", manager, container=self, object_id="#delete")


class LoadDialog(UIWindow):
    def __init__(self, manager, saves):
        super().__init__(centered(manager, (552, 406)), manager, window_display_title="Load game")
        self.set_blocking(True)
        self.pending_delete = None
        self.heading = UILabel(pygame.Rect(18, 11, 510, 29), "", manager, container=self, object_id="#field_label")
        self.choices = UISelectionList(pygame.Rect(18, 48, 510, 190), [], manager, container=self,
                                       allow_multi_select=False, allow_double_clicks=False)
        self.question = UITextBox("", pygame.Rect(18, 48, 510, 190), manager, container=self)
        self.question.hide()
        self.detail = UILabel(pygame.Rect(18, 246, 510, 30), "", manager, container=self, object_id="#field_label")
        self.delete = UIButton(pygame.Rect(18, 302, 118, 36), "Delete save", manager, container=self, object_id="#delete")
        self.cancel = UIButton(pygame.Rect(304, 302, 100, 36), "Cancel", manager, container=self)
        self.confirm = UIButton(pygame.Rect(416, 302, 112, 36), "Load", manager, container=self, object_id="#submit")
        self.confirm_delete = UIButton(pygame.Rect(416, 302, 112, 36), "Delete", manager, container=self, object_id="#delete")
        self.confirm_delete.hide()
        self.set_saves(saves)

    def set_saves(self, saves):
        self.saves = saves
        self.names_by_label = save_choices(saves)
        self.choices.set_item_list(list(self.names_by_label))
        self.selection_changed()

    def selected_name(self):
        return self.names_by_label.get(self.choices.get_single_selection())

    def ask_delete(self, name, revision):
        self.pending_delete = (name, revision)
        self.choices.hide()
        self.delete.disable()
        self.confirm.hide()
        self.confirm_delete.show()
        self.heading.set_text("Delete this save?")
        self.question.set_text(escape(self.choices.get_single_selection()))
        self.question.show()

    def cancel_delete(self):
        self.pending_delete = None
        self.confirm_delete.hide()
        self.confirm.show()
        self.question.hide()
        self.choices.show()
        self.selection_changed()

    def selection_changed(self):
        if self.pending_delete is not None:
            return
        self.heading.set_text("Select a save" if self.saves else "No saved games yet. Use Save on the main panel.")
        name = self.selected_name()
        if name is None:
            self.detail.set_text("")
            self.confirm.disable()
            self.delete.disable()
            return
        day, count = self.saves[name]
        self.detail.set_text("Legacy JSON save" if day is None else f"Game day {day:g}  ·  NPCs: {count}")
        self.confirm.enable()
        self.delete.enable()
