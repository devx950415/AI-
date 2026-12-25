"""実際の見積書（Excel・CSV）を読み込む。見出し行を探すので、列の順番や上の余白は問わない。"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from decimal import Decimal, InvalidOperation

import openpyxl

from .estimate import normalize_unit
from .models import ActualRow

HEADERS = {
    "category": ("工種", "種別", "工事区分", "費目"),
    "name": ("名称", "品名", "項目", "工事名称", "細別", "内容"),
    "spec": ("規格", "仕様", "摘要", "規格・仕様", "形状寸法", "規格寸法"),
    "quantity": ("数量",), "unit": ("単位",), "unit_price": ("単価",), "amount": ("金額",),
}
KINDS = [  # 上から順に調べる
    ("tax", ("消費税",)), ("temporary", ("共通仮設費",)), ("site", ("現場管理費",)), ("general", ("一般管理費",)),
    ("direct", ("直接工事費",)), ("price", ("工事価格", "税抜合計", "合計税抜")),
    ("total", ("工事費計", "請負金額", "総合計", "総計", "税込合計", "合計税込", "御見積金額")), ("subtotal", ("小計", "合計", "計")),
]
MAX_ROWS = 5000


class ActualError(ValueError):
    """利用者にそのまま見せるエラー。"""


def _clean(value) -> str:
    return "" if value is None else unicodedata.normalize("NFKC", str(value)).strip()


def _key(value) -> str:
    return re.sub(r"[\s()円]", "", _clean(value))


def _number(value) -> Decimal | None:
    text = re.sub(r"[,\s円¥\\]", "", _clean(value))
    if text[:1] in "△▲" and text:
        text = "-" + text[1:]
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _sheets(data: bytes) -> list[list[list]]:
    if data[:2] == b"PK":
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            return [[list(row) for row, _ in zip(sheet.iter_rows(values_only=True), range(MAX_ROWS))] for sheet in book.worksheets]
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
            raise ActualError("Excelファイルを開けませんでした。破損しているか、パスワードで保護されています。") from e
    if data[:4] == b"\xd0\xcf\x11\xe0":
        raise ActualError("古い形式（.xls）か、パスワード付きのExcelです。パスワードなしの .xlsx で保存し直してください。")
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return [list(csv.reader(io.StringIO(data.decode(encoding), newline="")))[:MAX_ROWS]]
        except (UnicodeDecodeError, csv.Error):
            continue
    raise ActualError("Excel（.xlsx）かCSVのファイルを選んでください。")


def _header(row: list) -> dict[str, int]:
    keys, found = [_key(c) for c in row], {}
    for field, names in HEADERS.items():
        for name in names:
            if name in keys and keys.index(name) not in found.values():
                found[field] = keys.index(name)
                break
    if "name" not in found and "category" in found:  # 「工種」だけの表では、それを名称とみなす
        found["name"] = found.pop("category")
    return found if "name" in found and {"quantity", "amount"} & set(found) else {}


def _kind(name: str, quantity: Decimal | None) -> str:
    key = _key(name)
    if key.startswith("小計") or (key.endswith("計") and quantity is None and len(key) > 2 and not any(key.startswith(w) for _, ws in KINDS for w in ws)):
        return "subtotal"
    for kind, words in KINDS:
        if any(key == w or (len(w) >= 3 and key.startswith(w)) for w in words):
            return kind
    return "item"


def load_actual(data: bytes) -> list[ActualRow]:
    for sheet in _sheets(data):
        start = next((i for i, row in enumerate(sheet) if _header(row)), None)
        if start is None:
            continue
        columns, rows, category = _header(sheet[start]), [], ""
        for raw in sheet[start + 1:]:
            cells = {f: raw[c] if c < len(raw) else None for f, c in columns.items()}
            name = _clean(cells["name"]) or _clean(cells.get("category"))
            quantity, price, amount = (_number(cells.get(k)) for k in ("quantity", "unit_price", "amount"))
            if _header(raw):  # ページごとに繰り返される見出し
                continue
            category = _clean(cells.get("category")) or category
            if not name or (quantity is None and price is None and amount is None):
                if name and not _clean(cells.get("category")):
                    category = name  # 数字のない行は工種の見出し
                continue
            if amount is None and quantity is not None and price is not None:
                amount = (quantity * price).quantize(Decimal(1))
            if price is None and quantity and amount is not None:
                price = (amount / quantity).quantize(Decimal(1))
            rows.append(ActualRow(id=f"a{len(rows) + 1}", kind=_kind(name, quantity), category=category, name=name, spec=_clean(cells.get("spec")),
                                  quantity=quantity, unit=normalize_unit(_clean(cells.get("unit"))), unit_price=price, amount=amount))
        if any(r.kind == "item" for r in rows):
            return rows[:2000]
    raise ActualError("見積の明細が見つかりませんでした。「名称」「数量」「単位」「単価」「金額」の見出しがある表を入れてください。")
