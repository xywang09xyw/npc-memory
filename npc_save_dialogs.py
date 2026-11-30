"""Modal controls for naming, choosing and replacing NPC game saves."""

from html import escape

import pygame
from pygame_gui.elements import UIButton, UILabel, UISelectionList, UITextBox, UITextEntryLine, UIWindow

from npc_import_dialogs import centered


class SaveDialog(UIWindow):
    def __init__(self, manager, day, npc_count, profile_update=None):
        super().__init__(centered(manager, (526, 292)), manager, window_display_title="存档")
        self.set_blocking(True)
        self.profile_update = profile_update
        UILabel(pygame.Rect(21, 12, 474, 25), f"游戏日 {day:g}  ·  {npc_count} 个 NPC",
                manager, container=self, object_id="#field_label")
        UILabel(pygame.Rect(21, 53, 474, 25), "存档名称", manager, container=self, object_id="#field_label")
        self.name = UITextEntryLine(pygame.Rect(21, 82, 474, 37), manager, container=self)
        self.feedback = UILabel(pygame.Rect(21, 128, 474, 30), "", manager, container=self, object_id="#field_error")
        self.cancel = UIButton(pygame.Rect(276, 194, 100, 36), "取消", manager, container=self)
        self.confirm = UIButton(pygame.Rect(388, 194, 107, 36), "保存", manager, container=self, object_id="#submit")
        manager.set_focus_set(self.name)


class OverwriteDialog(UIWindow):
    def __init__(self, manager, form, conflict, *, changed):
        super().__init__(centered(manager, (526, 258)), manager, window_display_title="确认覆盖存档")
        self.set_blocking(True)
        self.form = form
        self.conflict = conflict
        question = "确认期间此存档已被更新。是否覆盖最新版本？" if changed else "同名存档已存在。是否用当前进度覆盖它？"
        self.message = UITextBox(f"「{escape(conflict.name)}」<br>{question}", pygame.Rect(20, 21, 478, 104),
                                 manager, container=self)
        self.cancel = UIButton(pygame.Rect(238, 155, 120, 36), "返回修改", manager, container=self)
        self.confirm = UIButton(pygame.Rect(370, 155, 128, 36), "确认覆盖", manager, container=self, object_id="#delete")


class LoadDialog(UIWindow):
    def __init__(self, manager, saves):
        super().__init__(centered(manager, (552, 406)), manager, window_display_title="读档")
        self.set_blocking(True)
        self.pending_delete = None
        self.heading = UILabel(pygame.Rect(18, 11, 510, 29), "", manager, container=self, object_id="#field_label")
        self.choices = UISelectionList(pygame.Rect(18, 48, 510, 190), [], manager, container=self,
                                       allow_multi_select=False, allow_double_clicks=False)
        self.question = UITextBox("", pygame.Rect(18, 48, 510, 190), manager, container=self)
        self.question.hide()
        self.detail = UILabel(pygame.Rect(18, 246, 510, 30), "", manager, container=self, object_id="#field_label")
        self.delete = UIButton(pygame.Rect(18, 302, 118, 36), "删除存档", manager, container=self, object_id="#delete")
        self.cancel = UIButton(pygame.Rect(304, 302, 100, 36), "取消", manager, container=self)
        self.confirm = UIButton(pygame.Rect(416, 302, 112, 36), "读取", manager, container=self, object_id="#submit")
        self.confirm_delete = UIButton(pygame.Rect(416, 302, 112, 36), "确认删除", manager, container=self, object_id="#delete")
        self.confirm_delete.hide()
        self.set_saves(saves)

    def set_saves(self, saves):
        self.saves = saves
        self.choices.set_item_list(list(saves))
        self.selection_changed()

    def ask_delete(self, name, revision):
        self.pending_delete = (name, revision)
        self.choices.hide()
        self.delete.disable()
        self.confirm.hide()
        self.confirm_delete.show()
        self.heading.set_text("确定删除这个存档？")
        self.question.set_text(escape(name))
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
        self.heading.set_text("选择一个存档" if self.saves else "还没有手动存档。可以先在主面板点击「存档」。")
        name = self.choices.get_single_selection()
        if name is None:
            self.detail.set_text("")
            self.confirm.disable()
            self.delete.disable()
            return
        day, count = self.saves[name]
        self.detail.set_text("旧版 JSON 存档" if day is None else f"游戏日 {day:g}  ·  {count} 个 NPC")
        self.confirm.enable()
        self.delete.enable()
