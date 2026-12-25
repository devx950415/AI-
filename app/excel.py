"""Excel出力。数式を入れて出すので、受け取った人がExcel上で検算・修正できる。"""
from __future__ import annotations

import io

import xlsxwriter

from .estimate import digits_of
from .models import DOCS, Item, Method, Project
from .review import evaluate, fmt as number

METHOD_LABEL = {
    Method.volume: "長さ×幅×高さ×箇所", Method.area: "長さ×幅×箇所",
    Method.side_area: "2×(長さ+幅)×高さ×箇所", Method.section: "平均断面積×長さ×箇所", Method.length: "長さ×箇所",
    Method.count: "箇所", Method.mass: "長さ×本数×単位質量", Method.stated: "図面記載値",
}
CONFIDENCE_LABEL = {"high": "高", "medium": "中", "low": "低"}
FLAG_LABEL = {
    "same": "一致", "more": "施工図で増", "less": "施工図で減", "changed": "寸法・規格の違い", "missing": "施工図に見当たらない",
    "added": "設計図にない", "table": "数量表と計算が違う", "unit": "単位が違う", "incomplete": "数量が未確定",
}
RESULT_LABEL = {"ok": "基準内", "ng": "基準外", "unknown": "値の記載なし"}


def _formula(method: Method, r: int, digits: int) -> str:
    body = {
        Method.volume: f"F{r}*G{r}*H{r}*I{r}", Method.area: f"F{r}*G{r}*I{r}",
        Method.side_area: f"2*(F{r}+G{r})*H{r}*I{r}", Method.section: f"(G{r}+H{r})/2*F{r}*I{r}", Method.length: f"F{r}*I{r}",
        Method.count: f"I{r}", Method.mass: f"F{r}*I{r}*J{r}/1000",
    }[method]
    return f"=ROUND({body},{digits})"


def _sizes(item: Item) -> tuple:
    """長さ・幅・高さの3列に入れる値。断面積の行は、幅と高さの列に断面積を入れる。"""
    if item.method is Method.section:
        return item.length_m, item.area1_m2, item.area1_m2 if item.area2_m2 is None else item.area2_m2
    return item.length_m, item.width_m, item.height_m


def write_takeoff(take, project: Project, name: str, lines: list[dict], f: dict) -> tuple[int, int]:
    """数量計算書を1枚書き、明細の先頭行と最終行を返す。fは書式の一覧。"""
    doc = getattr(project, name)
    take.write("A1", f"数量計算書（{DOCS[name]}）", f["title"])
    take.write("A2", doc.title or project.title, f["small"])
    heads = ["内訳No", "工種", "名称", "規格", "計算方法", "長さ(m)", "幅(m) または 断面積1(m2)", "高さ(m) または 断面積2(m2)", "箇所数",
             "単位質量(kg/m)", "数量", "単位", "確度", "確認", "ページ", "図面の根拠", "備考"]
    take.write_row("A4", heads, f["head"])
    top = 5
    for i, (item, line) in enumerate(zip(doc.items, lines)):
        r = top + i
        row = r - 1
        if line["group"] is None:
            take.write_string(row, 0, "-", f["center"])
        else:
            take.write_number(row, 0, line["group"], f["center"])
        for c, text in enumerate((item.category, item.name, item.spec, METHOD_LABEL[item.method]), 1):
            take.write_string(row, c, text, f["cell"])
        for c, value in enumerate(_sizes(item), 5):
            take.write(row, c, None if value is None else float(value), f["num3"])
        for c, value in enumerate((item.count, item.unit_mass_kg_m), 8):
            take.write(row, c, None if value is None else float(value), f["general"])
        digits = digits_of(line["unit"])
        if line["quantity"] is None:
            take.write_string(row, 10, "未入力", f["warn"])
        elif item.method is Method.stated:
            take.write_number(row, 10, float(line["quantity"]), f["qty_fmt"][digits])
        else:
            take.write_formula(row, 10, _formula(item.method, r, digits), f["qty_fmt"][digits], float(line["quantity"]))
        take.write_string(row, 11, line["unit"], f["center"])
        take.write_string(row, 12, CONFIDENCE_LABEL[item.confidence], f["center"])
        take.write_string(row, 13, "済" if item.checked else "", f["center"])
        take.write(row, 14, item.page, f["center"])
        take.write_string(row, 15, item.evidence, f["cell"])
        take.write_string(row, 16, item.note, f["cell"])
    last = max(top, top + len(doc.items) - 1)
    for col, width in zip("ABCDEFGHIJKLMNOPQ", (7, 13, 24, 16, 22, 9, 11, 11, 8, 10, 11, 6, 6, 6, 7, 34, 40)):
        take.set_column(f"{col}:{col}", width)
    take.freeze_panes(4, 3)
    take.set_landscape()
    take.set_paper(9)  # A4
    take.fit_to_pages(1, 0)
    return top, last


def build(project: Project, prices: dict[str, dict]) -> bytes:
    calc = evaluate(project, prices)
    basis, rates = calc["basis"], project.rates
    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    base = {"font_name": "游ゴシック", "font_size": 10, "valign": "vcenter"}

    def fmt(**kw):
        return book.add_format({**base, **kw})

    title = fmt(bold=True, font_size=16)
    small = fmt(font_color="#555555")
    warn = fmt(font_color="#B42318", bold=True)
    head = fmt(bold=True, bg_color="#E6ECF2", border=1, align="center", text_wrap=True)
    cell = fmt(border=1, text_wrap=True)
    center = fmt(border=1, align="center")
    num3 = fmt(border=1, num_format="#,##0.000")
    num2 = fmt(border=1, num_format="#,##0.00")
    general = fmt(border=1, num_format="General")
    yen = fmt(border=1, num_format="#,##0")
    percent = fmt(border=1, num_format='0.0%')
    label = fmt(border=1, bold=True)
    total = fmt(border=1, bold=True, num_format="#,##0", bg_color="#E6ECF2")
    total_label = fmt(border=1, bold=True, bg_color="#E6ECF2")
    signed = fmt(border=1, num_format="+#,##0;-#,##0;0")
    signed_qty = {0: signed, 2: fmt(border=1, num_format="+#,##0.00;-#,##0.00;0.00"), 3: fmt(border=1, num_format="+#,##0.000;-#,##0.000;0.000")}
    signed_pct = fmt(border=1, num_format='+0.0%;-0.0%;0.0%')
    bad = fmt(border=1, text_wrap=True, bold=True, font_color="#B42318", bg_color="#FCEBE8")
    good = fmt(border=1, text_wrap=True, font_color="#1F6640")
    qty_fmt = {0: yen, 2: num2, 3: num3}
    styles = {"title": title, "small": small, "warn": warn, "head": head, "cell": cell, "center": center,
              "num3": num3, "general": general, "qty_fmt": qty_fmt}

    docs = [name for name in DOCS if getattr(project, name)]
    names = {name: f"数量計算書（{DOCS[name]}）" for name in docs}
    est = book.add_worksheet("見積内訳書")
    sheets = {name: book.add_worksheet(names[name]) for name in sorted(docs, key=lambda n: n != basis)}

    def number_or_blank(sheet, row, col, value, style):
        sheet.write(row, col, "" if value is None else float(value), style)

    # --- 数量計算書 ---
    ranges = {}
    for name, take in sheets.items():
        ranges[name] = write_takeoff(take, project, name, calc["lines"][name], styles)
    top, last = ranges.get(basis, (5, 5))
    takeoff = names.get(basis, "")
    # --- 見積内訳書 ---
    est.write("A1", "概算見積内訳書", title)
    est.write("A2", f"{project.title}　（数量の基準：{DOCS[basis]}）", small)
    est.write("A3", "テスト版による概算です。単価と経費率は仮の値を含むため、正式な見積には使用しないでください。", warn)
    issues = []
    if calc["unpriced"]:
        issues.append(f"単価未設定 {calc['unpriced']}件（合計に含まれていません）")
    if calc["incomplete"]:
        issues.append(f"数量未確定 {calc['incomplete']}件（合計に含まれていません）")
    if calc["unchecked"]:
        issues.append(f"未確認の読み取り {calc['unchecked']}件")
    est.write("A4", "　".join(issues), warn)
    est.write_row("A6", ["No", "工種", "名称", "規格", "数量", "単位", "単価(円)", "金額(円)"], head)
    first = 7
    for i, g in enumerate(calc["breakdown"]):
        r, row = first + i, first + i - 1
        digits = digits_of(g["unit"])
        est.write_number(row, 0, g["no"], center)
        for c, key in enumerate(("category", "name", "spec"), 1):
            est.write_string(row, c, g[key], cell)
        est.write_formula(
            row, 4, f"=ROUND(SUMIF('{takeoff}'!$A${top}:$A${last},A{r},'{takeoff}'!$K${top}:$K${last}),{digits})",
            qty_fmt[digits], float(g["quantity"]),
        )
        est.write_string(row, 5, g["unit"], center)
        if g["unit_price"] is None:
            est.write_string(row, 6, "未設定", warn)
            est.write_formula(row, 7, f'=IF(ISNUMBER(G{r}),ROUND(E{r}*G{r},0),"")', yen, "")
        else:
            est.write_number(row, 6, float(g["unit_price"]), yen)
            est.write_formula(row, 7, f'=IF(ISNUMBER(G{r}),ROUND(E{r}*G{r},0),"")', yen, float(g["amount"]))
    end = max(first, first + len(calc["breakdown"]) - 1)

    t, s = calc["totals"], end + 2  # s: 直接工事費の行番号
    rows = [
        ("直接工事費", None, f"=SUM(H{first}:H{end})", t["direct"]),
        ("共通仮設費", rates.temporary, f"=ROUND(H{s}*G{s+1},0)", t["temporary"]),
        ("現場管理費", rates.site, f"=ROUND(SUM(H{s}:H{s+1})*G{s+2},0)", t["site"]),
        ("一般管理費等", rates.general, f"=ROUND(SUM(H{s}:H{s+2})*G{s+3},0)", t["general"]),
        ("工事価格（税抜）", None, f"=SUM(H{s}:H{s+3})", t["price"]),
        ("消費税", rates.tax, f"=ROUND(H{s+4}*G{s+5},0)", t["tax"]),
        ("合計（税込）", None, f"=H{s+4}+H{s+5}", t["total"]),
    ]
    for i, (name, rate, formula, value) in enumerate(rows):
        row, strong = s - 1 + i, name.startswith(("工事価格", "合計"))
        est.merge_range(row, 4, row, 5, name, total_label if strong else label)
        est.write(row, 6, None if rate is None else float(rate / 100), total_label if strong else percent)
        est.write_formula(row, 7, formula, total if strong else yen, float(value))
    for col, width in zip("ABCDEFGH", (5, 14, 30, 18, 11, 8, 13, 15)):
        est.set_column(f"{col}:{col}", width)
    est.freeze_panes(6, 0)

    # --- 図面比較表 ---
    if calc["compare"] and calc["compare"]["has_construction"]:
        sheet = book.add_worksheet("図面比較表")
        sheet.write("A1", "設計図と施工図の比較", title)
        sheet.write("A2", "数量表は設計図に書かれた値、設計図と施工図は寸法から計算した値です。金額への影響は、概算の単価による直接工事費の差です。", small)
        sheet.write_row("A4", ["判定", "名称", "規格", "単位", "数量表", "設計図", "施工図", "差（施工図−設計図）", "差(%)", "金額への影響(円)", "変わった点"], head)
        for n, row in enumerate(calc["compare"]["rows"]):
            r, x = n + 5, n + 4
            style = qty_fmt[digits_of(row["unit"])]
            sheet.write_string(x, 0, "、".join(FLAG_LABEL[k] for k in row["flags"]), good if row["flags"] == ["same"] else bad)
            for c, key in enumerate(("name", "spec", "unit"), 1):
                sheet.write_string(x, c, row[key], cell)
            for c, key in enumerate(("table", "design", "construction"), 4):
                number_or_blank(sheet, x, c, row[key], style)
            if row["design"] is not None and row["construction"] is not None and "unit" not in row["flags"]:
                sheet.write_formula(x, 7, f"=G{r}-F{r}", signed_qty[digits_of(row["unit"])], float(row["diff"]))
                sheet.write_formula(x, 8, f'=IF(F{r}=0,"",(G{r}-F{r})/F{r})', signed_pct, "" if row["pct"] is None else float(row["pct"]) / 100)
            else:
                sheet.write_blank(x, 7, None, cell)
                sheet.write_blank(x, 8, None, cell)
            number_or_blank(sheet, x, 9, row["amount"], signed)
            sheet.write_string(x, 10, "、".join(row["changes"] + (["単価の見直しが必要か確認"] if row["price_check"] else [])), cell)
        for col, width in zip("ABCDEFGHIJK", (20, 26, 20, 6, 11, 11, 11, 12, 9, 14, 50)):
            sheet.set_column(f"{col}:{col}", width)
        sheet.freeze_panes(4, 2)

    # --- 仕様書チェック ---
    if calc["spec"]["rows"]:
        sheet = book.add_worksheet("仕様書チェック")
        sheet.write("A1", "共通仕様書などの基準との照合", title)
        sheet.write("A2", "登録済みの基準だけを確認しています。仕様書全体への適合を示すものではありません。特記仕様書がある場合はそちらが優先します。", small)
        sheet.write_row("A4", ["判定", "確認項目", "条件", "部位", "基準", "設計図", "施工図", "出典", "条項"], head)
        for n, row in enumerate(calc["spec"]["rows"]):
            rule, x = row["rule"], n + 4
            unit = "" if rule["unit"] == "1/n" else rule["unit"]
            show = (lambda v: f"1/{number(v)}") if rule["unit"] == "1/n" else (lambda v, u=unit: f"{number(v)} {u}")
            sheet.write_string(x, 0, RESULT_LABEL[row["result"]], good if row["result"] == "ok" else bad)
            limit = f"{show(rule['value'])} {'以上の勾配' if rule['unit'] == '1/n' else rule['limit']}"
            for c, value in enumerate((rule["topic"].replace("（1/nのn）", ""), rule["condition"], row["place"], limit), 1):
                sheet.write_string(x, c, value, cell)
            for c, name in enumerate(("design", "construction"), 5):
                v = row[name]
                text = "" if v is None else "記載なし" if v["value"] is None else show(v["value"])
                sheet.write_string(x, c, text, bad if v and v["result"] == "ng" else cell)
            sheet.write_string(x, 7, rule["source"], cell)
            sheet.write_string(x, 8, rule["clause"], cell)
        for col, width in zip("ABCDEFGHI", (13, 26, 36, 18, 18, 12, 12, 40, 14)):
            sheet.set_column(f"{col}:{col}", width)
        sheet.freeze_panes(4, 0)

    # --- 見積照査 ---
    if calc["actual"]:
        sheet, result = book.add_worksheet("見積照査"), calc["actual"]
        sheet.write("A1", "実際の見積との照査", title)
        sheet.write("A2", "差は、概算から実際の見積を引いた値です。", small)
        sheet.write_row("A4", ["名称（実際）", "規格（実際）", "単位", "実際 数量", "実際 単価", "実際 金額", "概算 数量", "概算 単価", "概算 金額", "差額", "差(%)", "要因"], head)
        items = {a.id: a for a in project.actual}
        for n, row in enumerate(result["rows"]):
            a, r, x = items[row["id"]], n + 5, n + 4
            for c, value in enumerate((a.name, a.spec, a.unit)):
                sheet.write_string(x, c, value, cell)
            style = qty_fmt[digits_of(a.unit)]
            for c, value, st in ((3, a.quantity, style), (4, a.unit_price, yen), (5, a.amount, yen), (6, row["quantity"], style), (7, row["unit_price"], yen), (8, row["amount"], yen)):
                number_or_blank(sheet, x, c, value, st)
            if row["diff"] is None:
                sheet.write_blank(x, 9, None, cell)
                sheet.write_blank(x, 10, None, cell)
            else:
                sheet.write_formula(x, 9, f"=I{r}-F{r}", signed, float(row["diff"]))
                sheet.write_formula(x, 10, f'=IF(F{r}=0,"",(I{r}-F{r})/F{r})', signed_pct, "" if row["pct"] is None else float(row["pct"]) / 100)
            sheet.write_string(x, 11, "、".join(row["reasons"]), cell)
        x = len(result["rows"]) + 5
        for g, link in zip(calc["breakdown"], result["assigned"]):
            if not link:
                sheet.write_string(x, 0, f"実際の見積に見当たらない項目：{g['name']} {g['spec']}", warn)
                x += 1
        x += 1
        sheet.write_row(x, 7, ["総額", "概算", "実際", "差額", "差(%)"], head)
        for n, row in enumerate(result["totals"], x + 1):
            r = n + 1
            sheet.write_string(n, 7, row["label"], label)
            sheet.write_number(n, 8, float(row["estimate"]), yen)
            number_or_blank(sheet, n, 9, row["actual"], yen)
            if row["diff"] is None:
                sheet.write_blank(n, 10, None, cell)
                sheet.write_blank(n, 11, None, cell)
            else:
                sheet.write_formula(n, 10, f"=I{r}-J{r}", signed, float(row["diff"]))
                sheet.write_formula(n, 11, f'=IF(J{r}=0,"",(I{r}-J{r})/J{r})', signed_pct, "" if row["pct"] is None else float(row["pct"]) / 100)
        for col, width in zip("ABCDEFGHIJKL", (28, 22, 6, 10, 11, 13, 10, 16, 13, 13, 13, 34)):
            sheet.set_column(f"{col}:{col}", width)
        sheet.freeze_panes(4, 1)

    for sheet in book.worksheets():
        if sheet not in sheets.values():
            sheet.set_paper(9)  # A4
            sheet.fit_to_pages(1, 0)
            if sheet is not est:
                sheet.set_landscape()
    est.set_portrait()
    book.close()
    return buf.getvalue()
