"""テスト図面（すべて架空）を分野ごとに作る。設計図・施工図のPDF、正しい読み取り結果、実際の見積の例。

    .venv/bin/python scripts/make_samples.py
"""
import importlib
import json
import sys
from pathlib import Path

import xlsxwriter

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from app.models import FIELDS, Extraction  # noqa: E402
from samples.sheet import Sheet  # noqa: E402


def write_actual(path: Path, module) -> None:
    """見積書の例。列の並びや表題は、実際の見積書でよくある形にしている。"""
    book = xlsxwriter.Workbook(str(path))
    sheet = book.add_worksheet("内訳書")
    title, head = book.add_format({"bold": True, "font_size": 14}), book.add_format({"bold": True, "border": 1, "bg_color": "#EEEEEE"})
    cell, yen = book.add_format({"border": 1}), book.add_format({"border": 1, "num_format": "#,##0"})
    sheet.write("A1", "工事費内訳書", title)
    sheet.write("A2", f"{module.PROJECT}　※動作確認用の架空の見積です")
    sheet.write_row("A4", ["工種", "名称", "規格・仕様", "数量", "単位", "単価", "金額", "備考"], head)
    row, direct = 4, 0
    for category, name, spec, quantity, unit, price in module.ACTUAL:
        amount = int(quantity * price + 0.5)
        direct += amount
        sheet.write_row(row, 0, [category, name, spec, quantity, unit], cell)
        sheet.write_row(row, 5, [price, amount], yen)
        row += 1
    temporary = round(direct * 0.062)
    site = round((direct + temporary) * 0.135)
    general = round((direct + temporary + site) * 0.112)
    price = direct + temporary + site + general
    for name, amount in (("直接工事費計", direct), ("共通仮設費", temporary), ("現場管理費", site), ("一般管理費等", general),
                         ("工事価格（税抜）", price), ("消費税（10%）", round(price * 0.1)), ("工事費計（税込）", price + round(price * 0.1))):
        sheet.write(row, 1, name, cell)
        sheet.write(row, 6, amount, yen)
        row += 1
    for col, width in zip("ABCDEFGH", (12, 28, 34, 9, 7, 11, 13, 10)):
        sheet.set_column(f"{col}:{col}", width)
    book.close()


def main():
    for field in FIELDS:
        module = importlib.import_module(f"samples.{field}")
        out = ROOT / "samples" / field
        out.mkdir(parents=True, exist_ok=True)
        design = None
        for doc, params in module.VARIANTS.items():
            reading = module.read(params)
            rows = reading.table_rows(module.WRONG) if doc == "design" else []
            sheet = Sheet(out / f"{doc}.pdf", doc, module.PROJECT)
            module.draw(sheet, params, rows)
            sheet.save()
            data = reading.finish(sheet, rows, design)
            Extraction.model_validate(data)
            (out / f"{doc}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            design = design or reading
        write_actual(out / "actual.xlsx", module)
        print(FIELDS[field], len(design.items), "項目")


if __name__ == "__main__":
    main()
