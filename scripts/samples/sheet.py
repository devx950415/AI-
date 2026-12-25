"""テスト図面（架空）を描くための部品と、正しく読み取った場合の結果を組み立てる部品。"""
from __future__ import annotations

from decimal import Decimal

from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from app.drawing import fit_scale
from app.estimate import digits_of, load_prices, quantity_of, round_to, to_item, unit_of
from app.models import DOCS, ExtractedItem

FONT = "HeiseiKakuGo-W5"
pdfmetrics.registerFont(UnicodeCIDFont(FONT))
W, H = landscape(A3)


class Sheet:
    """A3横の図面。座標はmm（左下原点）。boxで名前を付けた範囲を、読み取り位置として使う。"""

    def __init__(self, path, doc: str, project: str):
        self.c = canvas.Canvas(str(path), pagesize=(W, H), invariant=1)
        self.doc, self.project, self.page, self.boxes = doc, project, 0, {}
        self.c.setTitle(f"{project} {DOCS[doc]}（架空）")

    def new_page(self, name: str, scale: str, number: str, notes: list[str], notes_at=(240, 100)):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.rect(10, 10, 400, 277, 1.0)
        self.rect(368, 272, 38, 11, 1.0)
        self.text(387, 275, DOCS[self.doc], 16, "c")
        self.table("title", 270, 40, (24, 112), [("工事名", self.project), ("図面名", name), ("縮尺", f"{scale}（A3）　　図番 {number}")], 8, head=False)
        x, y = notes_at
        self.text(x, y, "特記事項", 11)
        lines = notes + ["単位は特記なき限りmmとする。", "本図はソフトウェアの動作確認用に作成した架空の図面である。"]
        for i, s in enumerate(lines, 1):
            self.text(x, y - 2 - i * 6, f"{i}. {s}", 8)
            self.box(f"note{self.page}.{i}", x - 1, y - 4 - i * 6, x + 128, y + 2 - i * 6)

    def box(self, name, x1, y1, x2, y2):
        self.boxes[name] = (self.page, x1, y1, x2, y2)

    def text(self, x, y, s, size=9, align="l"):
        self.c.setFont(FONT, size)
        {"l": self.c.drawString, "c": self.c.drawCentredString, "r": self.c.drawRightString}[align](x * mm, y * mm, s)

    def line(self, x1, y1, x2, y2, w=0.3, dash=None):
        self.c.setLineWidth(w)
        self.c.setDash(*(dash or ([],)))
        self.c.line(x1 * mm, y1 * mm, x2 * mm, y2 * mm)
        self.c.setDash()

    def rect(self, x, y, w, h, lw=0.6, fill=None, dash=None):
        self.c.setLineWidth(lw)
        self.c.setDash(*(dash or ([],)))
        if fill is not None:
            self.c.setFillGray(fill)
        self.c.rect(x * mm, y * mm, w * mm, h * mm, fill=fill is not None)
        self.c.setFillGray(0)
        self.c.setDash()

    def poly(self, points, lw=0.8, fill=None):
        path = self.c.beginPath()
        for i, (x, y) in enumerate(points):
            (path.lineTo if i else path.moveTo)(x * mm, y * mm)
        path.close()
        self.c.setLineWidth(lw)
        if fill is not None:
            self.c.setFillGray(fill)
        self.c.drawPath(path, fill=fill is not None)
        self.c.setFillGray(0)

    def circle(self, x, y, r, lw=0.4, fill=0):
        self.c.setLineWidth(lw)
        self.c.circle(x * mm, y * mm, r * mm, fill=fill)

    def dim_h(self, x1, x2, y, s, size=8):
        self.line(x1, y, x2, y)
        for x in (x1, x2):
            self.line(x - 0.8, y - 0.8, x + 0.8, y + 0.8, 0.5)
            self.line(x, y - 1.5, x, y + 1.5, 0.2)
        self.text((x1 + x2) / 2, y + 1.2, s, size, "c")

    def dim_v(self, x, y1, y2, s, size=8):
        self.line(x, y1, x, y2)
        for y in (y1, y2):
            self.line(x - 0.8, y - 0.8, x + 0.8, y + 0.8, 0.5)
            self.line(x - 1.5, y, x + 1.5, y, 0.2)
        self.c.saveState()
        self.c.translate((x - 1.2) * mm, (y1 + y2) / 2 * mm)
        self.c.rotate(90)
        self.c.setFont(FONT, size)
        self.c.drawCentredString(0, 0, s)
        self.c.restoreState()

    def leader(self, x1, y1, x2, y2, s, size=8):
        self.line(x1, y1, x2, y2, 0.2)
        self.circle(x1, y1, 0.5, fill=1)
        end = x2 + (6 if x2 >= x1 else -6)
        self.line(x2, y2, end, y2, 0.2)
        self.text(end + (1 if x2 >= x1 else -1), y2 - 1, s, size, "l" if x2 >= x1 else "r")

    def axis(self, xs, ys, over=14):
        """通り芯。"""
        for i, x in enumerate(xs, 1):
            self.line(x, ys[0] - over, x, ys[-1] + over, 0.2, ([8, 2, 2, 2],))
            self.circle(x, ys[-1] + over + 4, 4)
            self.text(x, ys[-1] + over + 2.7, f"X{i}", 9, "c")
        for i, y in enumerate(ys, 1):
            self.line(xs[0] - over, y, xs[-1] + over, y, 0.2, ([8, 2, 2, 2],))
            self.circle(xs[0] - over - 4, y, 4)
            self.text(xs[0] - over - 4, y - 1.3, f"Y{i}", 9, "c")

    def table(self, name, x, y, widths, rows, height=7, size=8, title=None, head=True):
        """表。行ごとに「name.行番号」の範囲を登録する（見出しは0行目）。"""
        if title:
            self.text(x, y + 2.5, title, 11)
        for r, row in enumerate(rows):
            cx, top = x, y - r * height
            for w, value in zip(widths, row):
                self.rect(cx, top - height, w, height, 0.4, fill=0.9 if head and r == 0 else None)
                self.text(cx + w / 2, top - height / 2 - 1.1, str(value), size, "c")
                cx += w
            self.box(f"{name}.{r}", x, top - height, cx, top)

    def save(self):
        self.c.save()

    def pixels(self, name) -> tuple[int, list[float]]:
        """範囲を、解析用の画像のピクセル座標（左上原点）に直す。"""
        page, x1, y1, x2, y2 = self.boxes[name]
        k = fit_scale(W, H)
        return page, [round(v, 1) for v in (x1 * mm * k, H * k - y2 * mm * k, x2 * mm * k, H * k - y1 * mm * k)]


class Reading:
    """図面を正しく読んだ場合の結果。画面のデモと、AIの精度確認の正解に使う。"""

    def __init__(self, field, title, scale, summary):
        self.head = {"field": field, "drawing_title": title, "scale": scale, "summary": summary}
        self.items, self.keys, self.tables, self.spec, self.warnings = [], [], {}, [], []

    def add(self, key, category, name, spec, method, *, L=None, W=None, H=None, A1=None, A2=None, n=1, mass=None, unit="", code="",
            table=None, at, evidence, conf="high", note=""):
        """tableは数量表の (名称, 規格)。同じ値の行が、数量表の1行にまとまる。"""
        self.keys.append((key, table, at))
        self.items.append(dict(
            category=category, name=name, spec=spec, method=method, length_m=L, width_m=W, height_m=H, area1_m2=A1, area2_m2=A2, count=n,
            unit_mass_kg_m=mass, stated_quantity=None, unit=unit, price_code=code, table_no=0, design_no=0,
            page=1, evidence=evidence, bbox=[], confidence=conf, note=note))

    def check(self, rule_id, place, value, at, evidence, note=""):
        self.spec.append((at, dict(rule_id=rule_id, place=place, value=value, page=1, evidence=evidence, bbox=[], note=note)))

    def table_rows(self, wrong: dict | None = None) -> list[tuple]:
        """数量表の各行。wrongは、照合の確認のためにわざと間違えた値。"""
        prices, totals = load_prices(), {}
        for item, (_, table, _) in zip(self.items, self.keys):
            if table:
                row = to_item(ExtractedItem(**item), prices)
                qty, missing = quantity_of(row)
                assert not missing, (row.name, missing)
                unit, total = totals.get(table, (unit_of(row), Decimal(0)))
                totals[table] = (unit, total + qty)
        rows = []
        for (name, spec), (unit, total) in totals.items():
            value = (wrong or {}).get((name, spec), round_to(total, {3: 2, 2: 1}.get(digits_of(unit), 0)))
            rows.append((name, spec, value, unit))
        self.tables = {row[:2]: n for n, row in enumerate(rows, 1)}
        return rows

    def finish(self, sheet: Sheet, rows=(), design: "Reading | None" = None) -> dict:
        numbers = {key: n for n, (key, _, _) in enumerate(design.keys, 1)} if design else {}
        for item, (key, table, at) in zip(self.items, self.keys):
            item["page"], item["bbox"] = sheet.pixels(at)
            item["design_no"] = numbers.get(key, 0)
            item["table_no"] = self.tables.get(table, 0) if not design else 0
        spec_values = []
        for at, value in self.spec:
            value["page"], value["bbox"] = sheet.pixels(at)
            spec_values.append(value)
        table = []
        for n, (name, spec, quantity, unit) in enumerate(rows, 1):
            page, bbox = sheet.pixels(f"qty.{n}")
            table.append(dict(no=n, name=name, spec=spec, quantity=float(quantity), unit=unit, page=page, bbox=bbox))
        return {**self.head, "quantity_table": table, "items": self.items, "spec_values": spec_values, "warnings": self.warnings}


def quantity_table(sheet: Sheet, x, y, rows, height=5.6, size=7, widths=(44, 40, 18, 12)):
    show = {"m3": "m³", "m2": "m²"}
    sheet.table("qty", x, y, widths, [("名称", "規格", "数量", "単位")] + [(a, b, f"{q:,}", show.get(u, u)) for a, b, q, u in rows],
                height, size, title="数量表")
