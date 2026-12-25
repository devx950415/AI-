import io
import json
import re
import time
from decimal import Decimal as D
from types import SimpleNamespace as NS

import anthropic
import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import excel, main
from app.actual import ActualError, load_actual
from app.drawing import load_pdf
from app.estimate import REQUIRED, calculate, load_prices, quantity_of, to_item
from app.extract import ExtractionError, build_content, extract
from app.models import FIELDS, ActualRow, Document, ExtractedItem, Extraction, Item, Method, Project, Rates, Spec, Table
from app.review import compare, evaluate, judge, load_rules, similarity

SAMPLES = main.SAMPLES
SAMPLE = json.loads((SAMPLES / "building" / "design.json").read_text(encoding="utf-8"))
PDF = (SAMPLES / "building" / "design.pdf").read_bytes()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    main.jobs.clear()
    return TestClient(main.app)


@pytest.mark.parametrize("method,fields,expected", [
    ("volume", dict(length_m="1.5", width_m="1.5", height_m="0.4", count="4"), "3.60"),
    ("area", dict(length_m="2", width_m="3.5", count="2"), "14.00"),
    ("side_area", dict(length_m="1.5", width_m="1.5", height_m="0.4", count="4"), "9.60"),
    ("length", dict(length_m="12.345", count="1"), "12.35"),  # 四捨五入
    ("count", dict(count="7", unit="台"), "7"),
    ("section", dict(length_m="20", area1_m2="3.2", area2_m2="4", count="1"), "72.00"),  # 平均断面法
    ("section", dict(length_m="40", area1_m2="1.05", count="1"), "42.00"),
    ("mass", dict(length_m="1.36", count="64", unit_mass_kg_m="0.995"), "0.087"),
    ("stated", dict(stated_quantity="8.5", unit="㎥"), "8.50"),
    ("volume", dict(length_m="1", width_m="1", height_m="1", count="-2"), "-2.00"),  # 控除
])
def test_quantity(method, fields, expected):
    assert quantity_of(Item(method=method, **fields)) == (D(expected), [])


def test_missing_dimension_is_not_zero():
    item = Item(method="volume", length_m=1, width_m=1, count=1, unit_price=100)
    assert quantity_of(item) == (None, ["高さ"])
    result = calculate([item], Rates())
    assert result["incomplete"] == 1 and result["totals"]["total"] == 0 and result["breakdown"] == []


def test_totals_and_unpriced():
    items = [Item(name="a", method="count", count=10, unit_price=1000), Item(name="b", method="count", count=1)]
    r = calculate(items, Rates())
    t = r["totals"]
    assert (t["direct"], t["temporary"], t["site"], t["general"], t["price"], t["tax"], t["total"]) == (10000, 500, 1050, 1155, 12705, 1271, 13976)
    assert r["unpriced"] == 1


def extracted(**kw):
    base = dict(category="鉄筋", name="x", spec="D13 SD295", method="mass", length_m=1.0, width_m=None, height_m=None, area1_m2=None, area2_m2=None,
                count=10, unit_mass_kg_m=9.9, stated_quantity=None, unit="", price_code="RB02", table_no=0, design_no=0, page=1, evidence="",
                bbox=[], confidence="high", note="")
    return ExtractedItem(**{**base, **kw})


def test_to_item_rebar_price_and_gaps():
    prices = load_prices()
    item = to_item(extracted(), prices)
    assert item.unit_mass_kg_m == D("0.995") and item.unit_price == 185000  # 鉄筋の質量はAIの値を使わない
    wrong = to_item(extracted(price_code="CO02"), prices)
    assert wrong.unit_price is None and "単位" in wrong.note
    gap = to_item(extracted(length_m=None), prices)
    assert gap.confidence == "low" and "長さ" in gap.note
    assert to_item(extracted(price_code="NOPE"), prices).unit_price is None


def open_sample(client, field):
    job = client.post(f"/api/samples/{field}").json()["job_id"]
    data = client.get(f"/api/jobs/{job}").json()
    assert data["status"] == "done" and data["demo"] is True and data["result"]["usage"] is None
    result = data["result"]
    return job, {**result["docs"], "actual": result["actual"]}


# 手計算した数量（設計図）と、図面に仕込んだ違い・数量表の誤り・基準外
EXPECTED = {
    "building": ({"床掘り F1": "13.29", "柱型コンクリート": "1.05", "柱型型枠": "8.40", "ベース筋 F1": "0.087", "鉄骨柱 C1": "1.048", "外壁 角波鋼板": "125.28", "外壁 開口控除 AW-1": "-5.76"},
                 {"型枠"}, {"床 防塵塗装"}, {"B1"}),
    "civil": ({"掘削 No.0〜No.1": "72.00", "掘削 No.1〜No.2": "76.00", "下層路盤": "252.00", "重力式擁壁コンクリート": "42.00", "擁壁型枠 妻面": "2.10", "外側線": "80.00"},
              {"掘削"}, set(), {"C3"}),
    "railway": ({"レール": "200.00", "PCまくらぎ": "164", "道床バラスト": "165.00", "ホーム舗装 端部": "34.50", "電柱基礎コンクリート": "6.00"},
                set(), {"点状ブロック"}, {"R2"}),
    "electrical": ({"LED照明器具 A": "24", "コンセント": "14", "幹線ケーブル": "35.00", "管路掘削": "7.70"}, {"配線"}, set(), {"E1"}),
    "mechanical": ({"天井カセット形エアコン ACP-1": "4", "角ダクト": "15.60", "排水管": "14.00"}, {"角ダクト"}, set(), {"M2", "M5"}),
}


@pytest.mark.parametrize("field", FIELDS)
def test_samples_find_every_planted_problem(client, field):
    quantities, wrong_table, missing, out_of_spec = EXPECTED[field]
    _, body = open_sample(client, field)
    r = client.post("/api/evaluate", json=body).json()
    names = [i["name"] for i in body["design"]["items"]]
    for name, expected in quantities.items():
        assert D(str(r["lines"]["design"][names.index(name)]["quantity"])) == D(expected), name
    assert r["incomplete"] == 0 and r["unpriced"] == 0
    rows = r["compare"]["rows"]
    assert {x["name"] for x in rows if "table" in x["flags"]} == wrong_table
    assert {x["name"] for x in rows if "missing" in x["flags"]} == missing
    assert not [x for x in rows if set(x["flags"]) & {"added", "unit", "incomplete"}]
    assert {x["rule"]["id"] for x in r["spec"]["rows"] if x["result"] == "ng"} == out_of_spec
    # 設計図そのものは基準内
    assert all(x["design"]["result"] != "ng" for x in r["spec"]["rows"] if x["design"])
    # 実際の見積とは、全項目が自動で対応する。余るのは、図面にない1項目（警備員・試験など）だけ
    actual = r["actual"]
    assert actual["unmatched"] == 0 and sum(not x["groups"] for x in actual["rows"]) == 1
    assert actual["apply"]["rates"] == {"temporary": 6.2, "site": 13.5, "general": 11.2}


def test_readings_point_inside_the_page():
    for path in SAMPLES.glob("*/*.json"):
        x = Extraction.model_validate_json(path.read_text(encoding="utf-8"))
        pages = load_pdf(path.with_suffix(".pdf").read_bytes())
        for row in (*x.items, *x.quantity_table, *x.spec_values):
            page = pages[row.page - 1]
            x1, y1, x2, y2 = row.bbox
            assert 0 <= x1 < x2 <= page.width and 0 <= y1 < y2 <= page.height, (path, row)
        text = "".join(p.text for p in pages).replace(",", "")
        for v in x.spec_values:  # 根拠の文が、本当に図面に書かれている
            assert v.evidence.replace(",", "") in text, (path, v.evidence)


# --- 設計図と施工図 ---
def item(id, link="", name="a", price=100, **kw):
    return Item(**{**dict(id=id, link=link, name=name, method="length", length_m=10, count=1, unit_price=price), **kw})


def rows_of(d, c, table=()):
    return compare(Document(items=d, table=list(table)), Document(items=c) if c is not None else None)["rows"]


def test_compare_cases():
    assert rows_of([item("d1")], [item("c1", "d1")])[0]["flags"] == ["same"]
    more = rows_of([item("d1")], [item("c1", "d1", length_m=12)])[0]
    assert (more["flags"], more["diff"], more["pct"], more["amount"], more["changes"]) == (["more"], 2, 20, 200, ["長さ 10→12m"])
    # 数量が同じでも、寸法や規格が違えば知らせる
    swapped = rows_of([item("d1", method="area", length_m=2, width_m=3)], [item("c1", "d1", method="area", length_m=3, width_m=2)])[0]
    assert swapped["flags"] == ["changed"] and len(swapped["changes"]) == 2
    spec = rows_of([item("d1", spec="VP75")], [item("c1", "d1", spec="VP100")])[0]
    assert spec["flags"] == ["changed"] and spec["price_check"] is True
    # 片方にしかない行、消えた行への対応づけ
    lost, extra = rows_of([item("d1")], [item("c1", "d9", name="b")])
    assert lost["flags"] == ["missing"] and lost["amount"] == -1000 and extra["flags"] == ["added"] and extra["amount"] == 1000
    # 1行が2行に分かれても合計で比べる
    split = rows_of([item("d1")], [item("c1", "d1", length_m=4), item("c2", "d1", length_m=6)])[0]
    assert split["diff"] == 0 and "2行" in split["changes"][0]
    # 寸法が読めないときは、差を0とせず未確定にする
    gap = rows_of([item("d1")], [item("c1", "d1", length_m=None)])[0]
    assert "incomplete" in gap["flags"] and gap["diff"] is None and gap["amount"] is None
    # 単位が違えば、差を出さない
    unit = rows_of([item("d1")], [item("c1", "d1", method="count", count=3)])[0]
    assert "unit" in unit["flags"] and unit["diff"] is None
    # 施工図側の単価が違っていても、金額への影響は数量の差だけで決まる
    assert rows_of([item("d1")], [item("c1", "d1", price=999, length_m=11)])[0]["amount"] == 100


def test_compare_with_quantity_table():
    def flags(stated, unit="m"):
        return rows_of([item("d1", "t1", length_m="3.336")], None, [Table(id="t1", name="a", quantity=stated, unit=unit)])[0]["flags"]
    assert flags("3.3") == ["same"]  # 丸めの違いは一致とみなす
    assert flags("3.6") == ["table"]
    assert "unit" in flags("3.3", "m2")
    # 数量表にあるのに、図面から拾えていない行
    assert rows_of([], None, [Table(id="t1", name="a", quantity=1, unit="m")])[0]["flags"] == ["incomplete"]


# --- 基準との照合 ---
def test_rules():
    rules = load_rules()
    assert {r["field"] for r in rules.values()} == set(FIELDS.values())
    assert all(r["limit"] in ("以上", "以下") and r["url"].startswith("https://") for r in rules.values())
    assert [judge(rules["B1"], v) for v in (D(60), D("59.9"), None)] == ["ok", "ng", "unknown"]
    assert [judge(rules["M2"], v) for v in (D(100), D(150), D(50))] == ["ok", "ng", "ok"]  # 1/nのn


def test_spec_rows_pair_by_place():
    design = Document(spec_values=[Spec(rule_id="M2", place="VP75", value=100), Spec(rule_id="M2", place="VP100", value=100), Spec(rule_id="??", value=1)])
    construction = Document(spec_values=[Spec(rule_id="M2", place="VP100", value=100), Spec(rule_id="M2", place="VP 75", value=150)])
    r = evaluate(Project(design=design, construction=construction), {})["spec"]
    assert [(x["place"], x["result"], x["different"]) for x in r["rows"]] == [("VP 75", "ng", True), ("VP100", "ok", False)]


# --- 実際の見積 ---
def test_load_actual_layouts():
    text = "工事内訳,,,,,\r\n,,,,,\r\n名　称,摘要,数　量,単位,単　価,金　額\r\n土工,,,,,\r\n掘削,土砂,\"1,000\",㎥,900,\"900,000\"\r\n値引き,,1,式,,▲5000\r\n小計（土工）,,,,,895000\r\n直接工事費,,,,,895000\r\n消費税,,,,,89500\r\n"
    assert load_actual(text.replace("㎥", "m3").encode("cp932")) == load_actual(text.encode("utf-8-sig"))
    rows = load_actual(text.encode())
    assert [(r.kind, r.name, r.category) for r in rows] == [("item", "掘削", "土工"), ("item", "値引き", "土工"), ("subtotal", "小計(土工)", "土工"), ("direct", "直接工事費", "土工"), ("tax", "消費税", "土工")]
    assert rows[0].quantity == 1000 and rows[0].unit == "m3" and rows[1].amount == -5000 and rows[1].unit_price == -5000
    for bad in (b"", b"a,b\n1,2", b"PK\x03\x04broken", b"\xd0\xcf\x11\xe0old", "名称,数量\n".encode()):
        with pytest.raises(ActualError):
            load_actual(bad)


def test_reconcile_links_and_gaps():
    actual = [ActualRow(id="a1", name="型枠工", unit="m", quantity=10, unit_price=200, amount=2000), ActualRow(id="a2", name="警備", unit="式", quantity=1, unit_price=5, amount=5)]
    project = Project(design=Document(items=[item("d1", name="型枠")]), actual=actual)
    r = evaluate(project, {})["actual"]
    assert r["assigned"] == ["a1"] and r["rows"][0]["diff"] == -1000 and r["apply"] == {"prices": {"0": 200}, "rates": {}}
    assert r["totals"][0]["actual"] == 2005 and r["totals"][1]["actual"] is None  # 合計行がなければ明細から組み立てる
    r = evaluate(project.model_copy(update={"links": {r["keys"][0]: ""}}), {})["actual"]
    assert r["assigned"] == [""] and r["unmatched"] == 1 and r["rows"][0]["diff"] is None


def test_similarity_respects_codes():
    assert similarity("鉄筋 D13 SD295", "異形鉄筋 D13") > similarity("鉄筋 D13 SD295", "異形鉄筋 D19")
    assert similarity("排水管 VP75", "排水管 VP75") > similarity("排水管 VP75", "排水管 VP100")


# --- Excel ---
@pytest.mark.parametrize("field", FIELDS)
def test_excel_matches_screen(client, field):
    _, body = open_sample(client, field)
    body["design"]["items"] += [{"name": "=1+1", "method": "count", "count": 1}, {"name": "gap", "method": "volume"}]
    calc = client.post("/api/evaluate", json=body).json()
    data = client.post("/api/excel", json=body).content
    values, formulas = (openpyxl.load_workbook(io.BytesIO(data), data_only=v) for v in (True, False))
    assert values.sheetnames == ["見積内訳書", "数量計算書（設計図）", "数量計算書（施工図）", "図面比較表", "仕様書チェック", "見積照査"]
    total = next(r for r in values["見積内訳書"].iter_rows() if r[4].value == "合計（税込）")
    assert total[7].value == int(calc["totals"]["total"])
    rate = next(r for r in values["見積内訳書"].iter_rows() if r[4].value == "消費税")[6]
    assert (rate.value, rate.number_format) == (0.1, "0.0%")  # 本物の百分率（どの表計算ソフトでも10.0%と出る）
    last = formulas["数量計算書（設計図）"].max_row
    take = formulas["数量計算書（設計図）"]
    assert take[f"C{last - 1}"].value == "=1+1" and take[f"C{last - 1}"].data_type == "s"  # 文字が数式として動かない
    assert take[f"K{last}"].value == "未入力" and take["K5"].value.startswith("=ROUND(")
    assert sum(r[0].value == "基準外" for r in values["仕様書チェック"].iter_rows()) == calc["spec"]["ng"]
    assert sum(r[0].value == "一致" for r in values["図面比較表"].iter_rows()) == sum(x["flags"] == ["same"] for x in calc["compare"]["rows"])


def test_excel_with_one_drawing_or_none():
    for project, sheets in ((Project(), 1), (Project(construction=Document(items=[item("c1")])), 2)):
        assert len(openpyxl.load_workbook(io.BytesIO(excel.build(project, {}))).sheetnames) == sheets


# --- AI呼び出し（模擬応答） ---
class FakeClient:
    def __init__(self, text="", stop="end_turn", error=None):
        self.calls, self.error = [], error
        self.message = NS(stop_reason=stop, content=[NS(type="thinking"), NS(type="text", text=text)], model="claude-opus-5-6",
                          usage=NS(input_tokens=10000, output_tokens=5000))
        self.beta = NS(messages=NS(stream=self.stream))

    def stream(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        outer = self

        class S:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def get_final_message(self): return outer.message
        return S()


def test_extract_with_fake_reply():
    pages = load_pdf(PDF)
    fake = FakeClient(json.dumps(SAMPLE))
    result, usage = extract(pages, load_prices(), load_rules(), instructions="基礎だけ", field="civil", client=fake)
    assert len(result.items) == 28 and usage["usd"] == 0.14
    assert all(0 <= v <= 1 for i in result.items for v in i.bbox)
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-6" and kw["output_config"]["format"]["type"] == "json_schema"
    sent = json.dumps(kw["messages"], ensure_ascii=False)
    assert "基礎だけ" in sent and "「土木」" in sent and "【設計図の項目一覧】" not in sent
    assert "建築基準法施行令" not in sent  # 基準値は渡さず、読み取りが引きずられないようにする


@pytest.mark.parametrize("stop,text", [("max_tokens", "{"), ("refusal", ""), ("schema_enforcement_failed", ""), ("end_turn", "{")])
def test_extract_rejects_bad_reply(stop, text):
    with pytest.raises(ExtractionError):
        extract(load_pdf(PDF), {}, {}, client=FakeClient(text, stop))


def test_large_drawing_gets_tiles():
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(2384, 1684))  # A1
    c.drawString(100, 100, "A1"); c.save()
    page = load_pdf(buf.getvalue())[0]
    assert len(page.tiles) == 4
    assert sum(b["type"] == "image" for b in build_content([page], {}, {})) == 5


# --- Web ---
def wait(client, job):
    for _ in range(100):
        data = client.get(f"/api/jobs/{job}").json()
        if data["status"] != "running":
            return data
        time.sleep(0.05)


def test_sample_files_and_pages(client):
    assert [s["id"] for s in client.get("/api/samples").json()] == list(FIELDS)
    job, _ = open_sample(client, "railway")
    assert client.get(f"/api/jobs/{job}/construction/2.png").content.startswith(b"\x89PNG")
    assert client.get(f"/api/jobs/{job}/construction/9.png").status_code == 404
    assert client.get("/api/samples/civil/design.pdf").content.startswith(b"%PDF")
    assert client.get("/api/samples/civil/preview.png").content.startswith(b"\x89PNG") and client.get("/api/samples/x/preview.png").status_code == 404
    assert client.get("/api/samples/civil/design.json").status_code == 404 and client.post("/api/samples/x").status_code == 404
    xlsx = client.get("/api/samples/civil/actual.xlsx").content
    assert len(client.post("/api/actual", files={"file": ("a.xlsx", xlsx)}).json()) == 20
    assert client.post("/api/actual", files={"file": ("a.txt", b"x")}).status_code == 400


def test_two_drawings_flow(client, monkeypatch):
    """設計図→施工図の順に読み、施工図には設計図の項目名だけを渡す。"""
    replies = [json.loads((SAMPLES / "civil" / f"{d}.json").read_text(encoding="utf-8")) for d in ("design", "construction")]
    replies[1]["items"][0]["design_no"] = 999  # ありえない番号は、対応なしとして扱う
    fakes = [FakeClient(json.dumps(r)) for r in replies]
    queue = iter(fakes)
    monkeypatch.setattr(main, "has_credentials", lambda: True)
    monkeypatch.setattr("app.extract.make_client", lambda: next(queue))
    files = {d: ("a.pdf", (SAMPLES / "civil" / f"{d}.pdf").read_bytes()) for d in ("design", "construction")}
    data = wait(client, client.post("/api/analyze", files=files, data={"field": "civil"}).json()["job_id"])
    assert data["status"] == "done" and data["demo"] is False and data["result"]["usage"]["usd"] == 0.28
    assert data["steps"] == ["PDFを画像に変換する", "AIが設計図を読み取る", "AIが施工図を読み取る"] and data["step"] == 2
    sent = fakes[1].calls[0]["messages"][0]["content"]
    listing = next(c["text"] for c in sent if "【設計図の項目一覧】" in c.get("text", ""))
    assert "掘削 No.0〜No.1" in listing and "148" not in listing and "3.2" not in listing
    links = [i["link"] for i in data["result"]["docs"]["construction"]["items"]]
    assert links[0] == "" and links[1] == "d2"
    r = client.post("/api/evaluate", json=data["result"]["docs"]).json()
    assert "added" in r["compare"]["rows"][-1]["flags"]


def test_screen_files_agree():
    """画面のスクリプトが使うidと計算方法が、HTMLとサーバー側にそろっている。"""
    html, js = ((main.STATIC / n).read_text(encoding="utf-8") for n in ("index.html", "app.js"))
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) == len(set(ids)) and not set(re.findall(r'\$\("([^"]+)"\)', js)) - set(ids)
    methods = js[js.index("const METHODS"):js.index("const FIELDS")]
    for method, fields in REQUIRED.items():
        shown = re.search(rf"\n  {method.value}: (.*)", methods)[1]
        assert set(re.findall(r'"([a-z]+[0-9]?_[a-z0-9_]+|count)"', shown)) - {"area2_m2"} == set(fields), method


def test_single_drawing_and_failure(client, monkeypatch):
    monkeypatch.setattr(main, "has_credentials", lambda: True)
    monkeypatch.setattr("app.extract.make_client", lambda: FakeClient(json.dumps(SAMPLE)))
    data = wait(client, client.post("/api/analyze", files={"construction": ("a.pdf", PDF)}).json()["job_id"])
    r = client.post("/api/evaluate", json=data["result"]["docs"]).json()
    assert r["basis"] == "construction" and r["compare"] is None and float(r["totals"]["total"]) > 0
    monkeypatch.setattr("app.extract.make_client", lambda: FakeClient("", "refusal"))
    data = wait(client, client.post("/api/analyze", files={"design": ("a.pdf", PDF)}).json()["job_id"])
    assert data["status"] == "error" and data["error"].startswith("設計図：")


def test_upload_errors(client, monkeypatch):
    assert client.post("/api/analyze").status_code == 400
    assert client.post("/api/analyze", files={"design": ("a.pdf", b"hello")}).status_code == 400
    assert client.post("/api/analyze", files={"design": ("a.pdf", PDF)}, data={"field": "x"}).status_code == 400
    monkeypatch.setattr(main, "has_credentials", lambda: False)
    assert client.post("/api/analyze", files={"design": ("a.pdf", PDF)}).status_code == 503


def test_password(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "ひみつ")
    assert client.get("/").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Basic !!!"}).status_code == 401
    import base64
    ok = base64.b64encode("x:ひみつ".encode()).decode()
    assert client.get("/", headers={"Authorization": f"Basic {ok}"}).status_code == 200


# --- 起動とWindows対応 ---
def test_price_file_saved_by_japanese_excel(tmp_path):
    path = tmp_path / "p.csv"
    path.write_bytes("コード,名称,規格,単位,単価,備考\r\nA1,型枠,普通合板,㎡,\"5,500\",仮\r\n,,,,,\r\n".encode("cp932"))
    prices = load_prices(path)
    assert list(prices) == ["A1"] and prices["A1"]["price"] == 5500 and prices["A1"]["unit"] == "m2"


def test_load_env(tmp_path, monkeypatch):
    import run
    for key in ("ANTHROPIC_API_KEY", "APP_PASSWORD", "PORT"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("HOST", "keep")
    text = "# 注釈\r\nANTHROPIC_API_KEY = \"abc=1\"\r\nAPP_PASSWORD=\r\nHOST=x\r\n"
    (tmp_path / ".env.txt").write_text(text, encoding="utf-8-sig", newline="")
    run.load_env(tmp_path)
    import os
    assert (os.environ["ANTHROPIC_API_KEY"], os.environ["APP_PASSWORD"], os.environ["HOST"]) == ("abc=1", "", "keep")


def test_port_moves_when_busy(monkeypatch):
    import socket

    import run
    monkeypatch.delenv("PORT", raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        monkeypatch.setattr(run, "DEFAULT_PORT", busy)
        assert run.choose_port("127.0.0.1") > busy
        monkeypatch.setenv("PORT", str(busy))
        with pytest.raises(SystemExit):
            run.choose_port("127.0.0.1")


def test_static_types(client):
    assert client.get("/style.css").headers["content-type"].startswith("text/css")
    assert client.get("/app.js").headers["content-type"].startswith("text/javascript")


def test_screen_is_never_older_than_program(client, monkeypatch):
    """更新のあとに、古い部品や古いプログラムのまま使い続けることを防ぐ。"""
    page = client.get("/")
    assert "{{v}}" not in page.text and re.search(r"style\.css\?v=\w{12}", page.text) and re.search(r"app\.js\?v=\w{12}", page.text)
    for path in ("/", "/app.js", "/style.css", "/api/status"):
        assert client.get(path).headers["cache-control"] == "no-cache"
    status = client.get("/api/status").json()
    assert status["build"] and status["stale"] is False
    monkeypatch.setattr(main, "BUILD", "起動した時点の版")
    assert client.get("/api/status").json()["stale"] is True


def test_scene_for_every_field(client):
    for field in FIELDS:
        r = client.get(f"/scenes/{field}.svg")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and "prefers-reduced-motion" in r.text


def test_absurd_numbers_do_not_stop_the_calculation(client):
    line = dict(id="a", name="a", method="volume", length_m=1e9, width_m=1e9, height_m=1e9, count=1e9, unit_price=1e9)
    send = lambda **kw: client.post("/api/evaluate", json={"design": {"items": [{**line, **kw}]}})
    assert send().status_code == 200 and client.post("/api/excel", json={"design": {"items": [line]}}).status_code == 200
    assert send(length_m=1e10).status_code == send(unit_price=-1).status_code == 422
    # AIがけた外れの値を返したときは、未入力として確認に回す
    read = to_item(extracted(method="volume", length_m=1e12, width_m=1, height_m=1, count=1), {})
    assert read.length_m is None and read.confidence == "low"


def test_breakdown_keeps_each_category_together():
    items = [Item(id=str(i), category=c, name=n, method="count", count=1, unit_price=100) for i, (c, n) in enumerate([("電灯", "a"), ("配線", "b"), ("電灯", "c"), ("電灯", "a")])]
    r = calculate(items, Rates())
    assert [(g["no"], g["category"], g["name"], g["items"]) for g in r["breakdown"]] == [(1, "電灯", "a", [0, 3]), (2, "電灯", "c", [2]), (3, "配線", "b", [1])]
    assert [x["group"] for x in r["lines"]] == [1, 3, 2, 1]


def test_batch_file_is_ascii_with_crlf():
    data = (main.ROOT / "start.bat").read_bytes()
    assert data.isascii() and data.count(b"\n") == data.count(b"\r\n")
