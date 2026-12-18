"""Excel reading (T031): every sheet, including hidden and very-hidden ones, with cell locators. Formula cells that
carry no cached value (files written by a script) are evaluated here from the sheet itself."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

import openpyxl
from openpyxl.utils import get_column_letter


@dataclass
class Cell:
    coord: str
    value: object
    formula: str | None = None


@dataclass
class Sheet:
    name: str
    state: str                      # visible | hidden | veryHidden
    rows: list[list[Cell]] = field(default_factory=list)


@dataclass
class XlsxResult:
    sheets: list[Sheet] = field(default_factory=list)
    error: str | None = None


_REF = re.compile(r"(?:(?P<sheet>'[^']+'|[A-Za-z_][A-Za-z0-9_]*)!)?\$?(?P<col>[A-Z]{1,3})\$?(?P<row>\d+)")


def _round_half_up(x, digits=0):
    q = Decimal(1).scaleb(-int(digits))
    return float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


def _eval_formula(formula: str, wb, sheet_name: str, depth: int = 0):
    """A small, safe evaluator for =ROUND(A1*Sheet!$B$2,0) and plain arithmetic over cell references."""
    if depth > 8:
        return None
    expr = formula.lstrip("=")

    def sub(m):
        sheet = (m.group("sheet") or sheet_name).strip("'")
        try:
            raw = wb[sheet][f"{m.group('col')}{m.group('row')}"].value
        except KeyError:
            return "None"
        if isinstance(raw, str) and raw.startswith("="):
            raw = _eval_formula(raw, wb, sheet, depth + 1)
        return repr(raw if isinstance(raw, (int, float)) else None)

    expr = re.sub(r"\bROUND\b", "_round", _REF.sub(sub, expr))
    try:
        tree = ast.parse(expr, mode="eval")
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Call, ast.Name,
                                     ast.Load, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd)):
                return None
        return eval(compile(tree, "<formula>", "eval"), {"__builtins__": {}}, {"_round": _round_half_up})
    except Exception:
        return None


def read_xlsx(path: str) -> XlsxResult:
    res = XlsxResult()
    try:
        wb = openpyxl.load_workbook(path)                    # formulas as written
        cached = openpyxl.load_workbook(path, data_only=True)  # values Excel saved, when present
    except Exception as exc:
        res.error = type(exc).__name__
        return res
    for ws in wb.worksheets:
        sheet = Sheet(ws.title, ws.sheet_state)
        for row in ws.iter_rows():
            cells = []
            for c in row:
                if c.value is None:
                    continue
                if isinstance(c.value, str) and c.value.startswith("="):
                    val = cached[ws.title][c.coordinate].value
                    if val is None:
                        val = _eval_formula(c.value, wb, ws.title)
                    cells.append(Cell(c.coordinate, val, c.value))
                else:
                    cells.append(Cell(c.coordinate, c.value))
            if cells:
                sheet.rows.append(cells)
        res.sheets.append(sheet)
    return res


def col_letter(idx: int) -> str:
    return get_column_letter(idx)
