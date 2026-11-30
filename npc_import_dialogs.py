"""The import menu, profile editor and workbook file chooser for the Pygame panel."""

import os
import shutil
import subprocess
from html import escape
from pathlib import Path, PureWindowsPath

import pygame
import pygame_gui
from pygame_gui.elements import UIButton, UILabel, UITextBox, UITextEntryLine, UIWindow

from npc_storage import DEFAULT_PROFILE
from npc_system import epsilon_value, number, valid_name


def centered(manager, size):
    rect = pygame.Rect((0, 0), size)
    rect.center = manager.get_root_container().get_rect().center
    return rect


class ImportMenu(UIWindow):
    def __init__(self, manager):
        super().__init__(centered(manager, (404, 166)), manager, window_display_title="导入 NPC")
        self.set_blocking(True)
        self.manual = UIButton(pygame.Rect(20, 32, 153, 45), "手动导入", manager, container=self)
        self.file = UIButton(pygame.Rect(188, 32, 178, 45), "从 Excel 文件导入", manager, container=self)


class ProfileDialog(UIWindow):
    def __init__(self, manager, name=None, record=None):
        title = "手动导入 NPC" if name is None else "编辑 NPC 参数"
        super().__init__(centered(manager, (490, 372)), manager, window_display_title=title)
        self.set_blocking(True)
        self.npc_id = name
        epsilon, positive, negative = DEFAULT_PROFILE
        if record is not None:
            epsilon, positive, negative = (record["epsilon"], record["positive_half_life"], record["negative_half_life"])

        def field(x, y, width, label, value):
            UILabel(pygame.Rect(x, y, width, 23), label, manager, container=self, object_id="#field_label")
            return UITextEntryLine(pygame.Rect(x, y + 25, width, 34), manager, container=self, initial_text=value)

        self.name = field(18, 10, 435, "姓名", name or "")
        self.positive = field(18, 82, 209, "正半衰期（游戏日）", str(positive))
        self.negative = field(243, 82, 210, "负半衰期（游戏日）", str(negative))
        self.epsilon = field(18, 154, 210, "人格小量 ε（−1 至 +1）", f"+{epsilon}" if epsilon > 0 else str(epsilon))
        self.feedback = UILabel(pygame.Rect(18, 222, 435, 26), "", manager, container=self, object_id="#field_error")
        self.confirm = UIButton(pygame.Rect(18, 265, 126, 35), "确认导入" if name is None else "更新参数",
                                manager, container=self, object_id="#submit")
        self.save = None
        if name is not None:
            self.name.disable()
            self.save = UIButton(pygame.Rect(154, 265, 146, 35), "更新并存档", manager, container=self)
        self.cancel = UIButton(pygame.Rect(353, 265, 100, 35), "取消", manager, container=self)
        manager.set_focus_set(self.name if name is None else self.epsilon)
        self.check_epsilon()

    def check_epsilon(self):
        try:
            epsilon_value(self.epsilon.get_text())
        except ValueError:
            self.feedback.set_text("人格小量须为 −1 到 +1 之间的数值（含两端）。")
        else:
            self.feedback.set_text("")

    def read_profile(self):
        name = self.name.get_text().strip()
        if not valid_name(name):
            raise ValueError("请输入非空的单行姓名。")
        halves = []
        for field, label in ((self.positive, "正半衰期"), (self.negative, "负半衰期")):
            try:
                halves.append(number(field.get_text(), label, positive=True))
            except ValueError:
                raise ValueError(f"{label}须为大于 0 的有限数值。") from None
        try:
            epsilon = epsilon_value(self.epsilon.get_text())
        except ValueError:
            raise ValueError("人格小量须为 −1 到 +1 之间的数值（含两端）。") from None
        return name, epsilon, *halves


class ImportReport(UIWindow):
    PER_PAGE = 12

    def __init__(self, manager, message):
        super().__init__(centered(manager, (690, 418)), manager, window_display_title="Excel 导入错误")
        self.set_blocking(True)
        inner = self.get_container().get_rect()
        lines = message.splitlines()
        self.heading, self.issues = lines[:2], lines[2:]
        self.pages = max(1, (len(self.issues) + self.PER_PAGE - 1) // self.PER_PAGE)
        self.report = UITextBox("", pygame.Rect(14, 12, inner.w - 28, inner.h - 78), manager, container=self)
        self.previous = self.next_page = None
        if self.pages > 1:
            self.previous = UIButton(pygame.Rect(14, inner.h - 51, 85, 34), "上一页", manager, container=self)
            self.next_page = UIButton(pygame.Rect(107, inner.h - 51, 85, 34), "下一页", manager, container=self)
        self.retry = UIButton(pygame.Rect(inner.w - 268, inner.h - 51, 141, 34), "重新选择文件", manager, container=self)
        self.close_button = UIButton(pygame.Rect(inner.w - 114, inner.h - 51, 100, 34), "关闭", manager, container=self)
        self.show_page(0)

    def show_page(self, index):
        self.page = max(0, min(index, self.pages - 1))
        start = self.page * self.PER_PAGE
        lines = list(self.heading)
        if self.pages > 1:
            lines.append(f"共 {len(self.issues)} 处问题 · 第 {self.page + 1} / {self.pages} 页")
            for button, available in ((self.previous, self.page > 0), (self.next_page, self.page + 1 < self.pages)):
                if available:
                    button.enable()
                else:
                    button.disable()
        lines.extend(self.issues[start:start + self.PER_PAGE])
        self.report.set_text("<br>".join(escape(line) for line in lines))


_WINDOWS_PICKER = """
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$picker = New-Object System.Windows.Forms.OpenFileDialog
$picker.Title = 'Import NPCs from Excel'
$picker.Filter = 'Excel workbooks (*.xlsx;*.xls)|*.xlsx;*.xls'
$picker.CheckFileExists = $true
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
try {
    if ($picker.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        [Console]::Write($picker.FileName)
    }
} finally {
    $picker.Dispose()
    $owner.Dispose()
}
"""


def wsl_file_path(path, distro):
    windows = PureWindowsPath(path)
    shares = (fr"\\wsl.localhost\{distro}", fr"\\wsl$\{distro}")
    if windows.drive.casefold() in (share.casefold() for share in shares):
        return Path("/").joinpath(*windows.parts[1:])
    result = subprocess.run(["wslpath", "-u", path], check=True, capture_output=True, encoding="utf-8")
    return Path(result.stdout.rstrip("\r\n"))


def choose_excel_file(manager, directory):
    """Return a path, None for cancellation, or a navigable in-game picker."""
    distro = os.environ.get("WSL_DISTRO_NAME")
    if distro and shutil.which("powershell.exe") and shutil.which("wslpath"):
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", _WINDOWS_PICKER],
                                    capture_output=True, encoding="utf-8-sig", check=True)
            path = result.stdout.rstrip("\r\n")
            return wsl_file_path(path, distro) if path else None
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass

    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        pass
    else:
        try:
            root = tk.Tk()
            try:
                root.withdraw()
                root.attributes("-topmost", True)
                path = filedialog.askopenfilename(parent=root, title="选择 NPC 的 Excel 文件",
                        initialdir=str(directory), filetypes=[("Excel", "*.xlsx *.xls *.XLSX *.XLS")])
                return Path(path) if path else None
            finally:
                root.destroy()
        except (tk.TclError, OSError):
            pass

    dialog = pygame_gui.windows.UIFileDialog(centered(manager, (704, 500)), manager,
            window_title="选择 NPC 的 Excel 文件", initial_file_path=str(directory),
            allow_existing_files_only=True, allow_picking_directories=False,
            allowed_suffixes={".xlsx", ".xls", ".XLSX", ".XLS"})
    dialog.delete_button.hide()
    dialog.ok_button.set_text("打开")
    dialog.ok_button.disable()
    dialog.cancel_button.set_text("取消")
    dialog.set_blocking(True)
    return dialog
