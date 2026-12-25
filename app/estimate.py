"""数量と金額の計算。AIは使わず、同じ入力なら必ず同じ結果になる。"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from decimal import ROUND_HALF_UP, Context, Decimal
from pathlib import Path

from .models import LIMIT, ExtractedItem, Item, Method, Rates

PRICE_FILE = Path(__file__).resolve().parent.parent / "data" / "unit_prices.csv"

# 異形鉄筋の単位質量 kg/m（JIS G 3112）
REBAR_KG_M = {
    "D6": "0.249", "D10": "0.560", "D13": "0.995", "D16": "1.56", "D19": "2.25",
    "D22": "3.04", "D25": "3.98", "D29": "5.04", "D32": "6.23", "D35": "7.51",
    "D38": "8.95", "D41": "10.5", "D51": "15.9",
}

REQUIRED = {
    Method.volume: ("length_m", "width_m", "height_m", "count"),
    Method.area: ("length_m", "width_m", "count"),
    Method.side_area: ("length_m", "width_m", "height_m", "count"),
    Method.section: ("length_m", "area1_m2", "count"),
    Method.length: ("length_m", "count"),
    Method.count: ("count",),
    Method.mass: ("length_m", "count", "unit_mass_kg_m"),
    Method.stated: ("stated_quantity",),
}
UNITS = {
    Method.volume: "m3", Method.area: "m2", Method.side_area: "m2",
    Method.section: "m3", Method.length: "m", Method.mass: "t",
}
COUNT_UNITS = {"箇所", "本", "台", "基", "組", "個", "面", "枚", "式", "口", "局", "戸", "脚", "セット"}
LABELS = {
    "length_m": "長さ", "width_m": "幅", "height_m": "高さ", "area1_m2": "断面積1", "area2_m2": "断面積2", "count": "箇所数",
    "unit_mass_kg_m": "単位質量", "stated_quantity": "記載数量",
}


WIDE = Context(prec=80)  # 桁の打ち間違いで大きな数になっても、計算を止めない


def round_to(value: Decimal, digits: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP, context=WIDE)


def unit_of(item: Item) -> str:
    if item.method in (Method.stated, Method.count):
        return normalize_unit(item.unit) or ("箇所" if item.method is Method.count else "")
    return UNITS[item.method]


def normalize_unit(unit: str) -> str:
    unit = unicodedata.normalize("NFKC", unit).strip()  # ㎥→m3、㎡→m2、ｍ→m もここで直る
    return "箇所" if unit in ("ヶ所", "ケ所", "か所", "カ所", "個所", "ヵ所") else unit


def digits_of(unit: str) -> int:
    return 3 if unit == "t" else 0 if unit in COUNT_UNITS else 2


def rebar_mass(*texts: str) -> Decimal | None:
    """「D13」などの呼び名が1種類だけ見つかれば、その単位質量を返す。"""
    found = {m for t in texts for m in re.findall(r"(?<![A-Za-z0-9])D\d{1,2}(?!\d)", t)}
    known = [REBAR_KG_M[d] for d in found if d in REBAR_KG_M]
    return Decimal(known[0]) if len(found) == 1 and known else None


def quantity_of(item: Item) -> tuple[Decimal | None, list[str]]:
    """(数量, 不足している項目名)。不足があれば数量はNoneで、0とはみなさない。"""
    missing = [LABELS[f] for f in REQUIRED[item.method] if getattr(item, f) is None]
    if missing:
        return None, missing
    L, W, H, N = item.length_m, item.width_m, item.height_m, item.count
    match item.method:
        case Method.volume:
            q = L * W * H * N
        case Method.area:
            q = L * W * N
        case Method.side_area:
            q = 2 * (L + W) * H * N
        case Method.section:
            q = (item.area1_m2 + (item.area1_m2 if item.area2_m2 is None else item.area2_m2)) / 2 * L * N
        case Method.length:
            q = L * N
        case Method.count:
            q = N
        case Method.mass:
            q = L * N * item.unit_mass_kg_m / 1000
        case Method.stated:
            q = item.stated_quantity
    return round_to(q, digits_of(unit_of(item))), []


def calculate(items: list[Item], rates: Rates) -> dict:
    lines, groups = [], {}
    for index, item in enumerate(items):
        qty, missing = quantity_of(item)
        unit = unit_of(item)
        key = (item.category, item.name, item.spec, unit, item.unit_price)
        if qty is not None:
            group = groups.setdefault(key, {
                "category": item.category, "name": item.name,
                "spec": item.spec, "unit": unit, "unit_price": item.unit_price, "price_code": item.price_code,
                "quantity": Decimal(0), "items": [],
            })
            group["quantity"] += qty
            group["items"].append(index)
        lines.append({
            "quantity": qty, "unit": unit, "missing": missing,
            "group": None,
        })

    order = list(dict.fromkeys(g["category"] for g in groups.values()))
    breakdown = sorted(groups.values(), key=lambda g: order.index(g["category"]))  # 同じ工種を1か所にまとめる（並びは図面の順）
    for no, g in enumerate(breakdown, 1):
        g["no"] = no
        for index in g["items"]:
            lines[index]["group"] = no
        g["amount"] = None if g["unit_price"] is None else round_to(g["quantity"] * g["unit_price"], 0)

    def pct(base: Decimal, rate: Decimal) -> Decimal:
        return round_to(base * rate / 100, 0)

    direct = sum((g["amount"] for g in breakdown if g["amount"] is not None), Decimal(0))
    temporary = pct(direct, rates.temporary)
    site = pct(direct + temporary, rates.site)
    general = pct(direct + temporary + site, rates.general)
    price = direct + temporary + site + general
    tax = pct(price, rates.tax)
    return {
        "lines": lines,
        "breakdown": breakdown,
        "totals": {
            "direct": direct, "temporary": temporary, "site": site, "general": general,
            "price": price, "tax": tax, "total": price + tax,
        },
        # 金額に入っていない行を必ず知らせるための件数
        "unpriced": sum(g["amount"] is None for g in breakdown),
        "incomplete": sum(line["quantity"] is None for line in lines),
        "unchecked": sum(i.confidence != "high" and not i.checked for i in items),
    }


def load_prices(path: Path = PRICE_FILE) -> dict[str, dict]:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp932")  # 日本語版WindowsのExcelで「CSV」として保存した場合
    return {
        row["コード"]: {
            "code": row["コード"], "name": row["名称"], "spec": row["規格"],
            "unit": normalize_unit(row["単位"]), "price": Decimal(row["単価"].replace(",", "")),
            "note": row["備考"], "field": row.get("分野") or "",
        }
        for row in csv.DictReader(io.StringIO(text, newline=""))
        if row["コード"]
    }


def to_decimals(data: dict) -> dict:
    # けた外れの値は読み間違いとみなし、未入力として人に確認してもらう
    return {k: (Decimal(str(v)) if abs(v) <= LIMIT else None) if isinstance(v, float) else v for k, v in data.items()}


def to_item(src: ExtractedItem, prices: dict[str, dict], id: str = "", link: str = "") -> Item:
    """AIの抽出結果を編集用の行にする。鉄筋の単位質量と単価はここで付ける。"""
    item = Item(id=id, link=link, **to_decimals(src.model_dump(exclude={"table_no", "design_no"})))
    notes = [item.note] if item.note else []

    if item.method is Method.mass:
        mass = rebar_mass(item.spec, item.name)
        if mass is not None:
            item.unit_mass_kg_m = mass

    price = prices.get(src.price_code)
    item.price_code = ""
    if price and price["unit"] == unit_of(item):
        item.price_code, item.unit_price = price["code"], price["price"]
    elif price:
        notes.append(f"単価表の単位（{price['unit']}）と数量の単位（{unit_of(item)}）が違うため、単価は未設定です。")

    _, missing = quantity_of(item)
    if missing:
        item.confidence = "low"
        notes.append("図面から読み取れない値：" + "、".join(missing))
    item.note = " ".join(notes)
    return item
