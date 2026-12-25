"""設計図と施工図の比較、共通仕様書などの基準との照合、実際の見積との照査。AIは使わない。"""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from .estimate import LABELS, REQUIRED, calculate, normalize_unit, quantity_of, round_to, unit_of
from .models import DOCS, ActualRow, Document, Item, Method, Project, Rates

RULE_FILE = Path(__file__).resolve().parent.parent / "data" / "spec_rules.csv"
TOLERANCE = Decimal("0.01")  # 数量表との照合で、丸めの違いとみなす幅（1%）


def load_rules(path: Path = RULE_FILE) -> dict[str, dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r["ID"]: {
            "id": r["ID"], "field": r["分野"], "topic": r["確認項目"], "condition": r["条件"], "limit": r["基準"],
            "value": Decimal(r["値"]), "unit": r["単位"], "source": r["出典"], "clause": r["条項"], "url": r["URL"],
        } for r in csv.DictReader(f) if r["ID"]}


def fmt(value: Decimal | None) -> str:
    return "未入力" if value is None else f"{value.normalize():f}"


def normalize(text: str) -> str:
    return re.sub(r"[\s・,、（）()「」/]+", "", unicodedata.normalize("NFKC", text)).lower().replace("×", "x")


# --- 設計図と施工図 ---
def _total(items: list[Item]) -> tuple[Decimal | None, bool]:
    """(合計, すべて計算できたか)。行がなければ (None, True)。"""
    quantities = [quantity_of(i)[0] for i in items]
    if not items:
        return None, True
    if None in quantities:
        return None, False
    return sum(quantities, Decimal(0)), True


def _changes(before: Item, after: Item) -> list[str]:
    out = []
    if before.method is not after.method:
        out.append("計算方法が違います")
    else:
        names = [*REQUIRED[before.method], *(["area2_m2"] if before.method is Method.section else [])]
        for name in names:
            a, b = getattr(before, name), getattr(after, name)
            if a != b and not (name == "area2_m2" and None in (a, b) and before.area1_m2 == before.area2_m2):
                unit = "m²" if name.startswith("area") else "m" if name.endswith("_m") else ""
                out.append(f"{LABELS[name] if name != 'count' else '数'} {fmt(a)}→{fmt(b)}{unit}")
    if normalize(before.spec) != normalize(after.spec):
        out.append(f"規格 {before.spec or 'なし'}→{after.spec or 'なし'}")
    return out


def _matches_table(calculated: Decimal, stated: Decimal) -> bool:
    digits = max(0, -stated.normalize().as_tuple().exponent)
    return abs(calculated - stated) <= abs(stated) * TOLERANCE or round_to(calculated, digits) == stated


def compare(design: Document, construction: Document | None) -> dict:
    d_items, c_items = design.items, construction.items if construction else []
    d_ids = {i.id for i in d_items}
    c_by_design = defaultdict(list)
    added = []
    for n, item in enumerate(c_items):
        c_by_design[item.link].append(n) if item.link in d_ids else added.append(n)

    groups, table_ids = [], {t.id for t in design.table}
    for t in design.table:
        members = [n for n, i in enumerate(d_items) if i.link == t.id]
        groups.append((t, members))
    groups += [(None, [n]) for n, i in enumerate(d_items) if i.link not in table_ids]

    rows = []
    for table, members in groups:
        ds = [d_items[n] for n in members]
        cn = [m for n in members for m in c_by_design[d_items[n].id]]
        cs = [c_items[m] for m in cn]
        d_qty, d_ok = _total(ds)
        c_qty, c_ok = _total(cs)
        unit = normalize_unit(table.unit) if table else unit_of(ds[0])
        units = {unit_of(i) for i in ds + cs} | {unit}
        changes = []
        for n in members:
            pair = c_by_design[d_items[n].id]
            prefix = f"{d_items[n].name}：" if len(ds) > 1 else ""
            if not pair:
                if cs:
                    changes.append(f"{prefix}施工図に見当たりません")
            elif len(pair) == 1:
                changes += [prefix + c for c in _changes(d_items[n], c_items[pair[0]])]
            else:
                changes.append(f"{prefix}施工図では{len(pair)}行に分かれています")
        flags, diff, amount, pct = [], None, None, None
        if not (d_ok and c_ok) or (table and not ds):
            flags.append("incomplete")
        if len(units) > 1:
            flags.append("unit")
        elif d_qty is not None:
            if table and not _matches_table(d_qty, table.quantity):
                flags.append("table")
            if c_qty is not None:
                diff = c_qty - d_qty
                pct = None if d_qty == 0 else round_to(diff / d_qty * 100, 1)
                if diff:
                    flags.append("more" if diff > 0 else "less")
        if construction and not cs and ds:
            flags.append("missing")
        if changes and not {"more", "less"} & set(flags):
            flags.append("changed")
        # 金額への影響。行ごとの単価で計算し、1つでも決まらなければ出さない
        if diff or "missing" in flags:
            parts = [(-1, i) for i in ds] + [(1, i) for i in cs]
            # 数量の差だけを金額にするため、対応する行には設計図側と同じ単価を使う
            price = {i.id: i.unit_price for i in ds if i.unit_price is not None}
            values = [(sign, quantity_of(i)[0], price.get(i.link if sign > 0 else i.id, i.unit_price)) for sign, i in parts]
            if all(None not in v for v in values):
                amount = round_to(sum((s * q * p for s, q, p in values), Decimal(0)), 0)
        head = table or ds[0]
        rows.append({
            "name": head.name, "spec": head.spec, "unit": unit, "table": table.quantity if table else None,
            "table_id": table.id if table else None, "design": d_qty, "construction": c_qty, "diff": diff, "pct": pct,
            "amount": amount, "flags": flags or ["same"], "changes": changes, "design_items": members, "construction_items": cn,
            "price_check": any("規格 " in c for c in changes),  # 規格が変わると単価も変わりうる
        })
    for n in added:
        item = c_items[n]
        qty, _ = quantity_of(item)
        rows.append({
            "name": item.name, "spec": item.spec, "unit": unit_of(item), "table": None, "table_id": None, "design": None,
            "construction": qty, "diff": qty, "pct": None,
            "amount": None if qty is None or item.unit_price is None else round_to(qty * item.unit_price, 0),
            "flags": ["added"] + ([] if qty is not None else ["incomplete"]), "changes": [], "design_items": [], "construction_items": [n],
            "price_check": False,
        })
    return {
        "rows": rows, "has_construction": construction is not None,
        "different": sum(r["flags"] != ["same"] for r in rows),
        "amount": sum((r["amount"] for r in rows if r["amount"] is not None), Decimal(0)),
        "amount_unknown": sum(r["amount"] is None and bool(set(r["flags"]) & {"more", "less", "missing", "added", "unit", "incomplete"}) for r in rows),
    }


# --- 基準との照合 ---
def judge(rule: dict, value: Decimal | None) -> str:
    if value is None:
        return "unknown"
    ok = value >= rule["value"] if rule["limit"] == "以上" else value <= rule["value"]
    return "ok" if ok else "ng"


def check_spec(docs: dict[str, Document | None]) -> dict:
    """基準ごとに、設計図と施工図の値を同じ行に並べる。部位の書き方が違っても、値が1つずつなら対にする。"""
    rules = load_rules()
    found = {name: defaultdict(list) for name in DOCS}
    for name, doc in docs.items():
        for n, s in enumerate(doc.spec_values if doc else []):
            if s.rule_id in rules:
                found[name][s.rule_id].append((n, s))
    rows = []
    for rule_id, rule in rules.items():
        ds, cs = found["design"][rule_id], found["construction"][rule_id]
        if len(ds) == 1 and len(cs) == 1:
            pairs = [(ds[0], cs[0])]
        else:
            rest, pairs = list(cs), []
            for d in ds:
                match = next((c for c in rest if normalize(c[1].place) == normalize(d[1].place)), None)
                if match:
                    rest.remove(match)
                pairs.append((d, match))
            pairs += [(None, c) for c in rest]
        for d, c in pairs:
            cells = {}
            for name, found_value in (("design", d), ("construction", c)):
                cells[name] = None if found_value is None else {
                    "index": found_value[0], "value": found_value[1].value, "result": judge(rule, found_value[1].value)}
            results = {v["result"] for v in cells.values() if v}
            values = {v["value"] for v in cells.values() if v and v["value"] is not None}
            rows.append({
                "rule": rule, "place": (c or d)[1].place, **cells, "different": len(values) > 1,
                "result": "ng" if "ng" in results else "unknown" if "unknown" in results else "ok",
            })
    order = {"ng": 0, "unknown": 1, "ok": 2}
    rows.sort(key=lambda r: order[r["result"]])
    return {"rows": rows, "ng": sum(r["result"] == "ng" for r in rows), "unknown": sum(r["result"] == "unknown" for r in rows)}


# --- 実際の見積 ---
_CODE = re.compile(r"[a-zφ]+-?\d+(?:[.x×]\d+)*")


def _bigrams(text: str) -> set[str]:
    return {text[i:i + 2] for i in range(len(text) - 1)}


def similarity(a: str, b: str) -> float:
    """名称と規格の近さ（0〜1前後）。Fc24、D13などの記号が食い違うものは下げる。"""
    a, b = normalize(a), normalize(b)
    x, y = _bigrams(a), _bigrams(b)
    score = 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0
    ca, cb = set(_CODE.findall(a)), set(_CODE.findall(b))
    if ca and cb:
        score += 0.25 if ca & cb else -0.25
    return score


def group_key(g: dict) -> str:
    return "|".join((g["category"], g["name"], g["spec"], g["unit"]))


def match_actual(breakdown: list[dict], actual: list[ActualRow], links: dict[str, str], prices: dict[str, dict]) -> list[str]:
    """内訳の各行に、実際の見積の行idを割り当てる。人の指定を優先し、残りは名称と規格の近さで決める。"""
    items = [a for a in actual if a.kind == "item"]
    ids = {a.id for a in items}
    out = []
    for g in breakdown:
        key = group_key(g)
        if key in links and (links[key] == "" or links[key] in ids):
            out.append(links[key])
            continue
        master = prices.get(g["price_code"] or "")
        texts = [f"{g['name']} {g['spec']}"] + ([f"{master['name']} {master['spec']}"] if master else [])
        best = max(((max(similarity(t, f"{a.name} {a.spec}") for t in texts), a.id) for a in items
                    if normalize_unit(a.unit) == g["unit"]), default=(0, ""), key=lambda s: s[0])
        out.append(best[1] if best[0] >= 0.35 else "")
    return out


def _pct(value: Decimal, base: Decimal | None) -> Decimal | None:
    return None if not base else round_to(value / base * 100, 1)


def reconcile(project: Project, calc: dict, prices: dict[str, dict]) -> dict:
    breakdown, assigned = calc["breakdown"], match_actual(calc["breakdown"], project.actual, project.links, prices)
    rows = []
    for a in (a for a in project.actual if a.kind == "item"):
        members = [n for n, link in enumerate(assigned) if link == a.id]
        gs = [breakdown[n] for n in members]
        same_unit = all(g["unit"] == normalize_unit(a.unit) for g in gs)
        qty = sum((g["quantity"] for g in gs), Decimal(0)) if gs and same_unit else None
        amount = sum((g["amount"] for g in gs), Decimal(0)) if gs and all(g["amount"] is not None for g in gs) else None
        price = round_to(amount / qty, 0) if amount is not None and qty else None
        reasons = []
        if not gs:
            reasons.append("概算に対応する項目がありません")
        elif not same_unit:
            reasons.append("単位が違います")
        else:
            for label, ours, theirs in (("数量", qty, a.quantity), ("単価", price, a.unit_price)):
                p = _pct(ours - theirs, theirs) if ours is not None and theirs is not None else None
                if p is not None and abs(p) >= 1:
                    reasons.append(f"{label}が{abs(p)}%{'大きい' if p > 0 else '小さい'}")
        diff = None if amount is None or a.amount is None else amount - a.amount
        rows.append({"id": a.id, "groups": members, "quantity": qty, "unit_price": price, "amount": amount, "diff": diff,
                     "pct": None if diff is None else _pct(diff, a.amount), "reasons": reasons})

    # 総額の比較。見積書に合計行がなければ、明細と経費から組み立てる
    given = {a.kind: a.amount for a in project.actual if a.kind != "item" and a.amount is not None}
    detail = sum((a.amount for a in project.actual if a.kind == "item" and a.amount is not None), Decimal(0))
    direct = given.get("direct", detail)
    price_total = given.get("price")
    if price_total is None:
        price_total = direct + sum((given.get(k, Decimal(0)) for k in ("temporary", "site", "general")), Decimal(0))
    ours, totals = calc["totals"], []
    for kind, label, value in (("direct", "直接工事費", direct), ("temporary", "共通仮設費", given.get("temporary")),
                               ("site", "現場管理費", given.get("site")), ("general", "一般管理費等", given.get("general")),
                               ("price", "工事価格（税抜）", price_total)):
        totals.append({"kind": kind, "label": label, "actual": value, "estimate": ours[kind],
                       "diff": None if value is None else ours[kind] - value,
                       "pct": None if value is None else _pct(ours[kind] - value, value)})

    # 実際の単価と経費率を概算に反映するための値
    rates, base = {}, direct
    for kind in ("temporary", "site", "general"):
        if given.get(kind) is None or not base:
            break
        rates[kind] = min(round_to(given[kind] / base * 100, 2), Decimal(100))
        base += given[kind]
    by_id = {a.id: a for a in project.actual}
    apply = {str(n): by_id[link].unit_price for n, link in enumerate(assigned)
             if link and by_id[link].unit_price is not None and normalize_unit(by_id[link].unit) == breakdown[n]["unit"]}
    return {"rows": rows, "assigned": assigned, "keys": [group_key(g) for g in breakdown], "totals": totals,
            "unmatched": sum(not link for link in assigned), "apply": {"prices": apply, "rates": rates},
            "detail_mismatch": "direct" in given and abs(detail - given["direct"]) > 1}


def evaluate(project: Project, prices: dict[str, dict]) -> dict:
    """画面とExcelが使う、すべての計算結果。"""
    docs = {name: getattr(project, name) for name in DOCS}
    basis = project.basis if docs[project.basis] else next((n for n in DOCS if docs[n]), project.basis)
    calcs = {name: calculate(doc.items, project.rates) if doc else None for name, doc in docs.items()}
    main = calcs[basis] or calculate([], Rates())
    return {
        "basis": basis,
        "lines": {name: c["lines"] if c else [] for name, c in calcs.items()},
        **{k: main[k] for k in ("breakdown", "totals", "unpriced", "incomplete", "unchecked")},
        "compare": compare(docs["design"], docs["construction"]) if docs["design"] else None,
        "spec": check_spec(docs),
        "actual": reconcile(project, main, prices) if project.actual else None,
    }
