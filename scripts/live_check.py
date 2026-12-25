"""本物のAIでテスト図面を読み取り、正解と比べる（API利用料がかかる）。

    .venv/bin/python scripts/live_check.py                     # 建築だけ
    .venv/bin/python scripts/live_check.py civil railway       # 分野を選ぶ
    .venv/bin/python scripts/live_check.py all                 # 全分野
"""
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.drawing import load_pdf  # noqa: E402
from app.estimate import load_prices, quantity_of, to_item, unit_of  # noqa: E402
from app.extract import ExtractionError, extract, has_credentials  # noqa: E402
from app.models import DOCS, FIELDS, Extraction  # noqa: E402
from app.review import load_rules, similarity  # noqa: E402

TOLERANCE = Decimal("0.01")  # 1%以内なら一致とみなす


def rows(extraction, prices):
    items = [to_item(i, prices) for i in extraction.items]
    return [(i, quantity_of(i)[0], unit_of(i)) for i in items]


def score(expected, actual) -> tuple[int, int]:
    rest, hit = list(actual), 0
    for item, qty, unit in expected:
        found = [a for a in rest if a[2] == unit and a[1] is not None and abs(a[1] - qty) <= abs(qty) * TOLERANCE]
        match = max(found, key=lambda a: similarity(f"{a[0].name} {a[0].spec}", f"{item.name} {item.spec}"), default=None)
        if match:
            rest.remove(match)
            hit += 1
        print(f"  {'一致　' if match else '不一致'}  {item.name}  正解 {qty} {unit}" + (f"  ← {match[0].name} {match[1]}" if match else ""))
    for item, qty, unit in rest:
        print(f"  余分　  {item.name}  {qty} {unit}  確度={item.confidence}  {item.note}")
    return hit, len(rest)


def main():
    fields = sys.argv[1:] or ["building"]
    fields = list(FIELDS) if fields == ["all"] else fields
    if unknown := set(fields) - set(FIELDS):
        sys.exit(f"分野は {' / '.join(FIELDS)} / all から選んでください：{' '.join(unknown)}")
    sys.path.insert(0, str(ROOT))
    from run import load_env
    load_env()
    if not has_credentials():
        sys.exit("AIの認証がありません。.env に ANTHROPIC_API_KEY を設定してください。")
    prices, rules, cost, summary = load_prices(), load_rules(), 0.0, []
    for field in fields:
        design = None
        for doc, label in DOCS.items():
            path = ROOT / "samples" / field / doc
            answer = Extraction.model_validate_json(path.with_suffix(".json").read_text(encoding="utf-8"))
            start = time.time()
            try:
                result, usage = extract(load_pdf(path.with_suffix(".pdf").read_bytes()), prices, rules, doc=doc,
                                        design_items=design.items if design else None)
            except ExtractionError as e:
                sys.exit(f"{FIELDS[field]} {label}：{e}")
            cost += usage["usd"] or 0
            print(f"\n■ {FIELDS[field]} {label}  {time.time() - start:.0f}秒  ${usage['usd']}")
            expected = rows(answer, prices)
            hit, extra = score(expected, rows(result, prices))
            spec = {(v.rule_id, v.value) for v in answer.spec_values}
            spec_hit = len(spec & {(v.rule_id, v.value) for v in result.spec_values})
            table = [t.quantity for t in answer.quantity_table]
            table_hit = sum(a == b for a, b in zip(table, [t.quantity for t in result.quantity_table]))
            summary.append(f"{FIELDS[field]} {label}：数量 {hit}/{len(expected)}（余分 {extra}）、仕様の値 {spec_hit}/{len(spec)}"
                           + (f"、数量表の書き写し {table_hit}/{len(table)}" if table else ""))
            design = design or result
    print("\n" + "\n".join(summary) + f"\n利用料の概算 合計 ${cost:.2f}")


if __name__ == "__main__":
    main()
