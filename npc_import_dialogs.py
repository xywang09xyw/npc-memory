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
        super().__init__(centered(manager, (404, 166)), manager, window_display_title="Import NPCs")
        self.set_blocking(True)
        self.manual = UIButton(pygame.Rect(20, 32, 153, 45), "Enter manually", manager, container=self)
        self.file = UIButton(pygame.Rect(188, 32, 178, 45), "Import from Excel", manager, container=self)


class ProfileDialog(UIWindow):
    def __init__(self, manager, name=None, record=None):
        title = "Add NPC" if name is None else "Edit NPC profile"
        super().__init__(centered(manager, (490, 372)), manager, window_display_title=title)
        self.set_blocking(True)
        self.npc_id = name
        epsilon, positive, negative = DEFAULT_PROFILE
        if record is not None:
            epsilon, positive, negative = (record["epsilon"], record["positive_half_life"], record["negative_half_life"])

        def field(x, y, width, label, value):
            UILabel(pygame.Rect(x, y, width, 23), label, manager, container=self, object_id="#field_label")
            return UITextEntryLine(pygame.Rect(x, y + 25, width, 34), manager, container=self, initial_text=value)

        self.name = field(18, 10, 435, "Name", name or "")
        self.positive = field(18, 82, 209, "Positive half-life (days)", str(positive))
        self.negative = field(243, 82, 210, "Negative half-life (days)", str(negative))
        self.epsilon = field(18, 154, 210, "Personality ε (−1 to +1)", f"+{epsilon}" if epsilon > 0 else str(epsilon))
        self.feedback = UILabel(pygame.Rect(18, 222, 435, 26), "", manager, container=self, object_id="#field_error")
        self.confirm = UIButton(pygame.Rect(18, 265, 126, 35), "Add NPC" if name is None else "Update profile",
                                manager, container=self, object_id="#submit")
        self.save = None
        if name is not None:
            self.name.disable()
            self.save = UIButton(pygame.Rect(154, 265, 146, 35), "Update and save", manager, container=self)
        self.cancel = UIButton(pygame.Rect(353, 265, 100, 35), "Cancel", manager, container=self)
        manager.set_focus_set(self.name if name is None else self.epsilon)
        self.check_epsilon()

    def check_epsilon(self):
        try:
            epsilon_value(self.epsilon.get_text())
        except ValueError as exc:
            self.feedback.set_text(str(exc))
        else:
            self.feedback.set_text("")

    def read_profile(self):
        name = self.name.get_text().strip()
        if not valid_name(name):
            raise ValueError("Enter a nonempty, single-line name.")
        halves = []
        for field, label in ((self.positive, "Positive half-life"), (self.negative, "Negative half-life")):
            halves.append(number(field.get_text(), label, positive=True))
        epsilon = epsilon_value(self.epsilon.get_text())
        return name, epsilon, *halves


class CustomTrustDialog(UIWindow):
    def __init__(self, manager, npc_id):
        super().__init__(centered(manager, (480, 301)), manager, window_display_title="Custom trust input")
        self.set_blocking(True)
        self.npc_id = npc_id
        UILabel(pygame.Rect(18, 9, 434, 25), f"Adjust trust for {npc_id}", manager, container=self,
                object_id="#field_label")
        UILabel(pygame.Rect(18, 42, 434, 24), "Signed input (−1 to +1, inclusive)", manager, container=self,
                object_id="#field_label")
        self.value = UITextEntryLine(pygame.Rect(18, 73, 434, 36), manager, container=self,
                                     placeholder_text="e.g. -0.25")
        UILabel(pygame.Rect(18, 114, 434, 24), "Updates trust without triggering an NPC response.",
                manager, container=self, object_id="#field_label")
        self.feedback = UILabel(pygame.Rect(18, 143, 434, 27), "", manager, container=self, object_id="#field_error")
        self.cancel = UIButton(pygame.Rect(213, 201, 104, 35), "Cancel", manager, container=self)
        self.apply = UIButton(pygame.Rect(328, 201, 124, 35), "Apply", manager, container=self, object_id="#submit")
        manager.set_focus_set(self.value)


class ImportReport(UIWindow):
    PER_PAGE = 12

    def __init__(self, manager, message):
        super().__init__(centered(manager, (690, 418)), manager, window_display_title="Excel import errors")
        self.set_blocking(True)
        inner = self.get_container().get_rect()
        lines = message.splitlines()
        self.heading, self.issues = lines[:2], lines[2:]
        self.pages = max(1, (len(self.issues) + self.PER_PAGE - 1) // self.PER_PAGE)
        self.report = UITextBox("", pygame.Rect(14, 12, inner.w - 28, inner.h - 78), manager, container=self)
        self.previous = self.next_page = None
        if self.pages > 1:
            self.previous = UIButton(pygame.Rect(14, inner.h - 51, 85, 34), "Previous", manager, container=self)
            self.next_page = UIButton(pygame.Rect(107, inner.h - 51, 85, 34), "Next", manager, container=self)
        self.retry = UIButton(pygame.Rect(inner.w - 268, inner.h - 51, 141, 34), "Choose another file", manager, container=self)
        self.close_button = UIButton(pygame.Rect(inner.w - 114, inner.h - 51, 100, 34), "Close", manager, container=self)
        self.show_page(0)

    def show_page(self, index):
        self.page = max(0, min(index, self.pages - 1))
        start = self.page * self.PER_PAGE
        lines = list(self.heading)
        if self.pages > 1:
            lines.append(f"{len(self.issues)} issues · Page {self.page + 1} of {self.pages}")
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
                path = filedialog.askopenfilename(parent=root, title="Choose an Excel roster",
                        initialdir=str(directory), filetypes=[("Excel", "*.xlsx *.xls *.XLSX *.XLS")])
                return Path(path) if path else None
            finally:
                root.destroy()
        except (tk.TclError, OSError):
            pass

    dialog = pygame_gui.windows.UIFileDialog(centered(manager, (704, 500)), manager,
            window_title="Choose an Excel roster", initial_file_path=str(directory),
            allow_existing_files_only=True, allow_picking_directories=False,
            allowed_suffixes={".xlsx", ".xls", ".XLSX", ".XLS"})
    dialog.delete_button.hide()
    dialog.ok_button.set_text("Open")
    dialog.ok_button.disable()
    dialog.cancel_button.set_text("Cancel")
    dialog.set_blocking(True)
    return dialog
