"""土木：道路改良（土工・舗装・側溝・重力式擁壁）。"""
from .sheet import Reading, Sheet, quantity_table

PROJECT = "市道サンプル線 道路改良工事（架空）"
VARIANTS = {
    "design": dict(cut=(3.2, 4.0, 3.6), fill=(1.2, 1.6, 1.0), base=200, ditch=40.0, weep=20, pitch=2, wc=60),
    # 施工図での違い：No.1の掘削断面、下層路盤の厚さ（1層で施工）、側溝の延長、水抜きパイプの間隔、水セメント比
    "construction": dict(cut=(3.2, 4.4, 3.6), fill=(1.2, 1.6, 1.0), base=250, ditch=37.5, weep=14, pitch=3, wc=58),
}
WRONG = {("掘削", "バックホウ 土砂"): 160.0}  # 平均断面法でなく、No.1の断面×40mで計算した想定
ACTUAL = [
    ("土工", "掘削工", "バックホウ 土砂", 148.0, "m3", 1050), ("土工", "路体盛土工", "", 54.0, "m3", 1240),
    ("舗装工", "下層路盤工", "RC-40 t=200", 252.0, "m2", 1650), ("舗装工", "上層路盤工", "M-30 t=150", 244.0, "m2", 1720),
    ("舗装工", "表層工", "密粒度アスファルト混合物(20) t=50", 240.0, "m2", 2580), ("排水工", "U型側溝据付", "300×300", 40.0, "m", 13800),
    ("排水工", "集水桝設置", "500×500×800", 2, "基", 74000), ("擁壁工", "重力式擁壁コンクリート", "18-8-40", 42.0, "m3", 28900),
    ("擁壁工", "擁壁型枠", "", 126.7, "m2", 8900), ("擁壁工", "基礎砕石", "RC-40 t=150", 7.2, "m3", 8100),
    ("擁壁工", "水抜きパイプ設置", "VP50", 20, "本", 1150), ("区画線工", "外側線", "実線 W=150", 80.0, "m", 460),
    ("仮設工", "交通誘導警備員", "", 1, "式", 360000),
]


def plan(s: Sheet, p: dict):
    s.new_page("平面図・標準横断図", "1/250, 1/50", "C-01", [
        "擁壁コンクリート：18-8-40（無筋）。", f"擁壁コンクリートの水セメント比：{p['wc']}%以下。",
        f"下層路盤は RC-40 t={p['base']} を1層で仕上げる。", "上層路盤は M-30 t=150 を1層で仕上げる。",
        "表層は 密粒度アスファルト混合物(20) t=50 を1層で仕上げる。", f"水抜きパイプ VP50 を{p['pitch']}m間隔で設置する。",
    ], (20, 100))
    s.text(20, 271, "平面図  S=1/250", 12)
    x0, y0 = 30, 200
    s.rect(x0, y0, 160, 24, 0.9)
    s.line(x0, y0 + 12, x0 + 160, y0 + 12, 0.2, ([8, 2, 2, 2],))
    for y in (y0 + 1.4, y0 + 22.6):
        s.line(x0, y, x0 + 160, y, 0.7)
    end = x0 + p["ditch"] * 4
    s.rect(x0, y0 - 2.4, p["ditch"] * 4, 2.4, 0.5, fill=0.85)
    if p["ditch"] < 40:
        s.text(end + 1, y0 - 7, "乗入れ部 側溝なし", 6)
    for x in (x0 + 4, x0 + 120):
        s.rect(x, y0 - 3.4, 4, 4, 0.8, fill=1)
        s.text(x + 2, y0 - 8, "集水桝", 7, "c")
    s.rect(x0, y0 + 26, 160, 4, 0.7, fill=0.8)
    s.text(x0 + 80, y0 + 32, "重力式擁壁 L=40.000m", 8, "c")
    s.text(x0 + 60, y0 - 13, f"U型側溝 300×300 L={p['ditch']:.3f}m", 8, "c")
    for i in range(3):
        x = x0 + i * 80
        s.line(x, y0 - 4, x, y0 + 40, 0.2, ([4, 2],))
        s.text(x, y0 + 41, f"No.{i}", 9, "c")
    s.dim_h(x0, x0 + 80, y0 + 48, "20,000")
    s.dim_h(x0 + 80, x0 + 160, y0 + 48, "20,000")
    s.text(x0 + 60, y0 + 5, "外側線 実線 W=150（両側）L=40.000m×2", 7, "c")
    s.box("ditch", x0, y0 - 16, x0 + 160, y0 + 1)

    s.text(225, 262, "標準横断図  S=1/50", 12)
    k, cx, top = 1 / 50, 305, 215
    base = p["base"]
    for width, y, h, shade in ((6000, top - 1, 1, 0.5), (6100, top - 4, 3, 0.8), (6300, top - 4 - base * k, base * k, 0.92)):
        s.rect(cx - width * k / 2, y, width * k, h, 0.5, fill=shade)
    s.rect(cx - 70, top - 8, 8, 8, 0.8)
    s.rect(cx - 69, top - 6.5, 6, 6.5, 0.5)
    s.poly([(cx + 66, top - 6), (cx + 86, top - 6), (cx + 86, top + 24), (cx + 78, top + 24)], 0.8, 0.88)
    s.rect(cx + 64, top - 9, 24, 3, 0.5, fill=0.95)
    for width, y, label in ((6000, top + 6, "6,000（表層）"), (6100, top - 24, "6,100（上層路盤）"), (6300, top - 33, "6,300（下層路盤）")):
        s.dim_h(cx - width * k / 2, cx + width * k / 2, y, label)
    s.leader(cx - 20, top - 0.5, cx + 5, top + 20, "表層 密粒度As(20) t=50")
    s.leader(cx - 25, top - 2.5, cx + 5, top + 27, "上層路盤 M-30 t=150")
    s.leader(cx - 30, top - 5, cx + 5, top + 34, f"下層路盤 RC-40 t={base}")
    s.text(cx - 66, top + 3, "U型側溝", 7, "c")
    s.text(cx + 76, top + 27, "重力式擁壁", 7, "c")
    s.box("pave", cx - 65, top - 36, cx + 65, top + 38)

    s.text(200, 158, "重力式擁壁 断面図  S=1/30", 12)
    k, x, y = 1 / 30, 225, 95
    s.rect(x - 100 * k, y - 150 * k, 1200 * k, 150 * k, 0.5, fill=0.95)
    s.poly([(x, y), (x + 1000 * k, y), (x + 1000 * k, y + 1500 * k), (x + 600 * k, y + 1500 * k)], 0.9, 0.9)
    s.dim_h(x + 600 * k, x + 1000 * k, y + 54, "400")
    s.dim_h(x, x + 1000 * k, y - 12, "1,000")
    s.dim_h(x - 100 * k, x + 1100 * k, y - 19, "1,200")
    s.dim_v(x + 1000 * k + 9, y, y + 1500 * k, "1,500")
    s.text(x + 60, y + 38, "前面：鉛直 H=1,500", 8)
    s.text(x + 60, y + 31, "背面：斜長 1,616", 8)
    s.text(x + 60, y + 24, "断面積 A=1.050 m²", 8)
    s.text(x + 60, y + 17, f"水抜きパイプ VP50 @{p['pitch']}.0m 計{p['weep']}本", 8)
    s.text(x + 60, y + 10, "基礎砕石 RC-40 t=150 幅1,200", 8)
    s.box("wallsec", x - 6, y - 22, x + 130, y + 58)


def tables(s: Sheet, p: dict):
    s.new_page("土量計算表・数量表", "―", "C-02", ["土量は平均断面法による。", "土量変化率、残土の処分先は別途協議とする。"], (20, 150))
    c, f = p["cut"], p["fill"]
    s.table("earth", 20, 255, (30, 30, 44, 44), [("測点", "距離(m)", "掘削 断面積(m²)", "路体盛土 断面積(m²)")] + [
        (f"No.{i}", "―" if i == 0 else "20.000", f"{c[i]:.2f}", f"{f[i]:.2f}") for i in range(3)], 8, 8.5, "土量計算表")
    s.table("minor", 20, 205, (44, 54, 50), [("名称", "規格", "記載"), ("集水桝", "500×500×800", "2基"),
                                          ("外側線", "実線 W=150", "40.000m×2本")], 8, 8.5, "付属施設表")


def read(p: dict) -> Reading:
    r = Reading("civil", "平面図・標準横断図、土量計算表", "1/250, 1/50, 1/30", "延長40mの道路改良の図面です。土工、舗装、U型側溝、重力式擁壁があります。")
    for key, areas, name, spec, code in (("掘削", p["cut"], "掘削", "バックホウ 土砂", "EX11"), ("盛土", p["fill"], "路体盛土", "", "EX12")):
        for i in range(2):
            r.add(f"{key}{i}", "土工", f"{name} No.{i}〜No.{i + 1}", spec, "section", L=20.0, A1=areas[i], A2=areas[i + 1], code=code, table=(name, spec),
                  at=f"earth.{i + 2}", evidence=f"No.{i} {areas[i]:.2f} / No.{i + 1} {areas[i + 1]:.2f} 距離 20.000")
    for key, name, spec, w, code, at in (("下層", "下層路盤", f"RC-40 t={p['base']}", 6.3, "PV02", "pave"), ("上層", "上層路盤", "M-30 t=150", 6.1, "PV03", "pave"),
                                         ("表層", "表層", "密粒度アスファルト混合物(20) t=50", 6.0, "PV01", "pave")):
        r.add(key, "舗装工", name, spec, "area", L=40.0, W=w, code=code, table=(name, spec), at=at, evidence=f"{spec} / 幅 {w * 1000:,.0f}")
    r.add("側溝", "排水工", "U型側溝", "300×300", "length", L=p["ditch"], code="DR01", table=("U型側溝", "300×300"), at="ditch", evidence=f"U型側溝 300×300 L={p['ditch']:.3f}m")
    r.add("桝", "排水工", "集水桝", "500×500×800", "count", n=2, unit="基", code="DR02", table=("集水桝", "500×500×800"), at="minor.1", evidence="集水桝 500×500×800 2基")
    r.add("擁壁", "擁壁工", "重力式擁壁コンクリート", "18-8-40", "section", L=40.0, A1=1.05, code="RW01", table=("重力式擁壁コンクリート", "18-8-40"), at="wallsec", evidence="断面積 A=1.050 m² / L=40.000m")
    form = ("擁壁型枠", "")
    r.add("型枠前", "擁壁工", "擁壁型枠 前面", "", "area", L=40.0, W=1.5, code="FW02", table=form, at="wallsec", evidence="前面：鉛直 H=1,500")
    r.add("型枠背", "擁壁工", "擁壁型枠 背面", "", "area", L=40.0, W=1.616, code="FW02", table=form, at="wallsec", evidence="背面：斜長 1,616")
    r.add("型枠妻", "擁壁工", "擁壁型枠 妻面", "", "area", L=1.5, W=0.7, n=2, code="FW02", table=form, at="wallsec", evidence="400 / 1,000 / 1,500", conf="medium", note="平均幅：(0.4+1.0)÷2＝0.7。両端の2面です。")
    r.add("砕石", "擁壁工", "基礎砕石", "RC-40 t=150", "volume", L=40.0, W=1.2, H=0.15, code="GR01", table=("基礎砕石", "RC-40 t=150"), at="wallsec", evidence="基礎砕石 RC-40 t=150 幅1,200")
    r.add("水抜き", "擁壁工", "水抜きパイプ", "VP50", "count", n=p["weep"], unit="本", code="DP01", table=("水抜きパイプ", "VP50"), at="wallsec", evidence=f"水抜きパイプ VP50 @{p['pitch']}.0m 計{p['weep']}本")
    r.add("区画線", "区画線工", "外側線", "実線 W=150", "length", L=40.0, n=2, code="MK01", table=("外側線", "実線 W=150"), at="minor.2", evidence="外側線 実線 W=150 40.000m×2本")
    r.check("C2", "擁壁コンクリート", p["wc"], "note1.2", f"擁壁コンクリートの水セメント比：{p['wc']}%以下")
    r.check("C3", "下層路盤", p["base"], "note1.3", f"下層路盤は RC-40 t={p['base']} を1層で仕上げる")
    r.check("C4", "上層路盤", 150, "note1.4", "上層路盤は M-30 t=150 を1層で仕上げる")
    r.check("C5", "表層", 50, "note1.5", "表層は 密粒度アスファルト混合物(20) t=50 を1層で仕上げる")
    r.check("C7", "路体盛土", None, "earth.0", "", "路体盛土の一層の仕上り厚の記載がありません。")
    r.warnings = ["残土処分は、土量変化率と処分先の記載がないため、含めていません。", "擁壁の目地材と伸縮目地の間隔の記載がありません。"]
    return r


def draw(s: Sheet, p: dict, rows):
    plan(s, p)
    tables(s, p)
    if rows:
        quantity_table(s, 200, 255, rows, 6.4, 7.5, (60, 66, 24, 16))
