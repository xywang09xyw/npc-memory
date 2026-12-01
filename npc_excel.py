"""Read the four NPC columns, retaining the physical row numbers from Excel."""

import re
import unicodedata
from pathlib import Path


class ExcelImportError(ValueError):
    def __init__(self, sheet, issues):
        self.sheet = sheet
        self.issues = tuple(issues)
        super().__init__(f'Worksheet "{sheet}"\n' + "\n".join(self.issues))


HEADERS = (
    {"姓名", "名称", "npc姓名", "npc名称", "name", "npcname"},
    {"正半衰期", "正向半衰期", "正信任半衰期", "正向信任半衰期", "positivehalflife"},
    {"负半衰期", "负向半衰期", "负信任半衰期", "负向信任半衰期", "negativehalflife"},
    {"人格小量", "人格小量ε", "人格系数", "ε", "epsilon", "personality", "personalityε", "personalityepsilon"},
)
_EXCEL_ERROR = object()


def _header_key(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold().strip()
    text = re.sub(r"\s*\((?:游戏日|天|days|game days)\)\s*$", "", text)
    return re.sub(r"[\s_()\-]", "", text)


def _data_rows(rows):
    result = []
    first = True
    for index, cells in enumerate(rows, start=1):
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in cells):
            continue
        if first:
            first = False
            if all(_header_key(value) in labels for value, labels in zip(cells, HEADERS)):
                continue
        result.append((index, cells))
    return result


def _read_xlsx(path):
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        sheet = next((s for s in book.worksheets if s.sheet_state == "visible"), None)
        if sheet is None:
            raise ValueError("The workbook has no visible worksheet.")
        # Some Excel writers leave a stale A1:A1 dimension in an otherwise populated sheet.
        sheet.reset_dimensions()
        rows = (
            tuple(_EXCEL_ERROR if cell.data_type == "e" else cell.value for cell in row)
            for row in sheet.iter_rows(min_row=1, max_col=4)
        )
        return sheet.title, _data_rows(rows)
    finally:
        book.close()


def _read_xls(path):
    import xlrd

    book = xlrd.open_workbook(str(path), on_demand=True)
    try:
        sheet = next((s for s in (book.sheet_by_index(i) for i in range(book.nsheets)) if s.visibility == 0), None)
        if sheet is None:
            raise ValueError("The workbook has no visible worksheet.")

        def cells(index):
            values = []
            for cell in sheet.row_slice(index, 0, 4):
                if cell.ctype in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_TEXT):
                    values.append(cell.value)
                elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    values.append(None)
                else:
                    values.append(_EXCEL_ERROR)
            return tuple(values + [None] * (4 - len(values)))

        return sheet.name, _data_rows(cells(i) for i in range(sheet.nrows))
    finally:
        book.release_resources()


def read_roster(path):
    path = Path(path)
    readers = {".xlsx": _read_xlsx, ".xls": _read_xls}
    reader = readers.get(path.suffix.lower())
    if reader is None:
        raise ValueError("Choose an Excel file in .xlsx or .xls format.")
    try:
        title, rows = reader(path)
    except ImportError as exc:
        raise ValueError("Install openpyxl and xlrd in the project Python environment to read Excel files.") from exc
    except Exception as exc:
        # Libraries raise different exceptions for incomplete, corrupt or password-protected files.
        raise ValueError(f'Cannot read "{path.name}". Check that it opens in Excel and is not password-protected.\n{exc}') from exc
    if not rows:
        raise ExcelImportError(title, ["No NPCs to import. Enter roster data in columns A through D."])
    return title, rows
