"""建築：平屋倉庫の基礎・鉄骨・外装。"""
from .sheet import Reading, Sheet, quantity_table

PROJECT = "サンプル倉庫 新築工事（架空）"
VARIANTS = {
    "design": dict(f2=1800, bed2=2000, bar2=1660, cover=70, windows=4, hoops=6, paint=True),
    # 施工図での違い：F2の寸法、かぶり厚さ、帯筋の本数、窓の数、防塵塗装の記載なし
    "construction": dict(f2=1900, bed2=2100, bar2=1760, cover=50, windows=3, hoops=7, paint=False),
}
WRONG = {("型枠", "普通合板"): 16.1}  # 数量表が柱型の型枠を拾い忘れた想定
ACTUAL = [
    ("土工", "根切り", "バックホウ", 23.0, "m3", 2700), ("地業", "砕石地業", "RC-40", 2.0, "m3", 8200),
    ("コンクリート", "均しコンクリート", "Fc18", 1.0, "m3", 27500), ("コンクリート", "構造体コンクリート", "Fc24", 7.6, "m3", 31200),
    ("型枠", "普通合板型枠", "基礎・柱型", 24.5, "m2", 6100), ("鉄筋", "異形鉄筋 加工組立", "D10 SD295", 0.04, "t", 215000),
    ("鉄筋", "異形鉄筋 加工組立", "D13 SD295", 0.15, "t", 208000), ("鉄筋", "異形鉄筋 加工組立", "D19 SD345", 0.15, "t", 206000),
    ("鉄骨", "鉄骨 加工建方", "SS400", 2.5, "t", 465000), ("屋根", "ガルバリウム鋼板折板葺き", "H88", 78.0, "m2", 7400),
    ("外壁", "ガルバリウム鋼板角波張り", "t=0.5", 109.0, "m2", 5900), ("建具", "鋼製片開きドア", "900×2100", 1, "箇所", 135000),
    ("建具", "軽量シャッター", "3000×3000", 1, "箇所", 298000), ("建具", "アルミ引違い窓", "1600×900", 4, "箇所", 57000),
    ("内装", "床 防塵塗装", "", 60.0, "m2", 1500), ("雑工事", "墨出し・清掃", "", 1, "式", 85000),
]


def foundation(s: Sheet, p: dict):
    s.new_page("基礎伏図・基礎リスト", "1/100, 1/20", "S-01", [
        "コンクリート：基礎・柱型 Fc24、均しコンクリート Fc18。", "鉄筋：D16以下 SD295、D19以上 SD345。",
        f"鉄筋のかぶり厚さ（基礎）：{p['cover']}mm。", "均しコンクリート t=50、砕石地業 RC-40 t=100。",
        "鉄筋の長さLは、定着・フックを含む1本あたりの切断長さとする。",
    ], (240, 148))
    ox, oy = 50, 185
    xs, ys = [ox, ox + 60, ox + 120], [oy, oy + 50]
    s.text(28, 271, "基礎伏図  S=1/100", 12)
    s.axis(xs, ys)
    for i, x in enumerate(xs):
        for y in ys:
            mark, w = ("F2", p["f2"] / 100) if i == 1 else ("F1", 15)
            s.rect(x - w / 2, y - w / 2, w, w, 0.7)
            s.rect(x - 2.5, y - 2.5, 5, 5, 0.6, fill=0.75)
            s.text(x + w / 2 + 1.5, y + 3, mark, 10)
    s.dim_h(xs[0], xs[1], oy - 14, "6,000")
    s.dim_h(xs[1], xs[2], oy - 14, "6,000")
    s.dim_v(ox + 140, ys[0], ys[1], "5,000")

    k = 1 / 20
    s.text(225, 262, "基礎断面図 F1  S=1/20", 12)
    cx, gl = 300, 240
    base = gl - 1000 * k
    s.rect(cx - 42.5, base - 7.5, 85, 5, 0.5, fill=0.9)
    s.rect(cx - 42.5, base - 2.5, 85, 2.5, 0.5, fill=0.8)
    s.rect(cx - 37.5, base, 75, 20, 0.8)
    s.rect(cx - 12.5, base + 20, 25, 35, 0.8)
    s.line(cx - 65, gl, cx - 12.5, gl, 0.5)
    s.line(cx + 12.5, gl, cx + 65, gl, 0.5)
    s.text(cx - 65, gl + 1.5, "GL±0")
    y = base + p["cover"] * k
    s.line(cx - 34, y, cx + 34, y, 1.0)
    for i in range(8):
        s.circle(cx - 32 + i * 64 / 7, y + 1.2, 0.6, fill=1)
    for dx in (-9, 9):
        s.line(cx + dx, y + 2, cx + dx, base + 52.5, 1.0)
    for i in range(p["hoops"]):
        yy = base + 22.5 + i * 27.5 / (p["hoops"] - 1)
        s.line(cx - 9.8, yy, cx + 9.8, yy, 0.5)
    s.dim_h(cx - 12.5, cx + 12.5, base + 59, "500")
    s.dim_h(cx - 37.5, cx + 37.5, base - 14, "1,500")
    s.dim_h(cx - 42.5, cx + 42.5, base - 21, "1,700")
    s.dim_v(cx - 50, base, base + 20, "400")
    s.dim_v(cx - 50, base + 20, base + 55, "700")
    s.dim_v(cx - 58, base, gl, "1,000")
    s.dim_v(cx + 58, base - 7.5, gl, "1,150")
    s.leader(cx + 38, base - 1.2, cx + 62, base - 3, "均しコンクリート t=50")
    s.leader(cx + 38, base - 5, cx + 62, base - 10, "砕石 RC-40 t=100")

    f2, bed = f"{p['f2']:,}", f"{p['bed2']:,}"
    s.table("f", 20, 143, (16, 24, 24, 16, 34, 34, 52), [
        ("符号", "A", "B", "D", "根切り底", "地業幅", "ベース筋（縦横とも）"),
        ("F1", "1,500", "1,500", "400", "GL-1,150", "1,700×1,700", "各8-D13 L=1,360"),
        ("F2", f2, f2, "450", "GL-1,200", f"{bed}×{bed}", f"各10-D13 L={p['bar2']:,}"),
    ], 8, 8.5, "基礎リスト")
    s.table("c", 20, 103, (30, 30, 44, 56), [
        ("断面", "高さ", "主筋", "帯筋"), ("500×500", "700", "8-D19 L=1,350", f"{p['hoops']}-D10 L=1,720"),
    ], 8, 8.5, "柱型リスト（全6箇所共通）")


def envelope(s: Sheet, p: dict):
    s.new_page("平面図・部材表・建具表", "1/100", "A-01", [
        "鉄骨：SS400。", "外壁の面積は建具の開口を控除する。",
    ], (270, 82))
    ox, oy = 50, 195
    s.text(28, 279, "平面図  S=1/100", 12)
    s.axis([ox, ox + 60, ox + 120], [oy, oy + 50])
    s.rect(ox - 1, oy - 1, 122, 52, 1.2)
    for x in (ox, ox + 60, ox + 120):
        for y in (oy, oy + 50):
            s.rect(x - 1, y - 1, 2, 2, 0.8, fill=0)
            s.text(x + 2, y - 5 if y > oy else y + 2.5, "C1", 7)
    s.dim_h(ox, ox + 60, oy - 14, "6,000")
    s.dim_h(ox + 60, ox + 120, oy - 14, "6,000")
    s.dim_v(ox + 140, oy, oy + 50, "5,000")
    s.text(ox + 60, oy + 24, "倉庫", 12, "c")
    openings = [("SS-1", 15, 30, 0), ("SD-1", 100, 9, 0)] + [("AW-1", x, 16, 50) for x in (10, 38, 68, 96)[:p["windows"]]]
    for mark, x, w, y in openings:
        s.rect(ox + x, oy + y - 1.2, w, 2.4, 0.8, fill=1)
        s.text(ox + x + w / 2, oy + y + (3 if y else -6), mark, 8, "c")

    s.table("steel", 20, 165, (18, 50, 26, 20, 28), [
        ("符号", "断面", "1本の長さ", "本数", "単位質量"),
        ("C1", "H-200×200×8×12", "3,500", "6", "49.9 kg/m"),
        ("G1", "H-300×150×6.5×9", "6,000", "4", "36.7 kg/m"),
        ("G2", "H-300×150×6.5×9", "5,000", "3", "36.7 kg/m"),
    ], 7, 8, "鉄骨部材表")
    finish = [("部位", "仕様", "寸法"), ("屋根", "ガルバリウム鋼板 折板 H88", "13,000×6,000"),
              ("外壁", "ガルバリウム鋼板 角波 t=0.5", "平面 12,200×5,200、高さ 3,600")]
    if p["paint"]:
        finish.append(("床", "防塵塗装", "12,000×5,000"))
    s.table("finish", 20, 125, (20, 66, 74), finish, 7, 8, "仕上表")
    s.table("door", 20, 83, (22, 50, 36, 22), [
        ("符号", "種類", "寸法", "箇所数"), ("SD-1", "鋼製片開きドア", "900×2,100", "1"),
        ("SS-1", "軽量シャッター", "3,000×3,000", "1"), ("AW-1", "アルミ引違い窓", "1,600×900", str(p["windows"])),
    ], 7, 8, "建具表")


def read(p: dict) -> Reading:
    r = Reading("building", "基礎伏図・基礎リスト、平面図・部材表・建具表", "1/100, 1/20", "平屋倉庫の独立基礎6基と、鉄骨・屋根・外壁・建具の図面です。")
    f2, bed, f2t, bedt = p["f2"] / 1000, p["bed2"] / 1000, f"{p['f2']:,}", f"{p['bed2']:,}"
    slope = "余掘り幅と法勾配の記載がありません。地業幅で垂直に掘る場合の数量です。"
    for mark, b, depth, n, at in (("F1", 1.7, 1.15, 4, "f.1"), ("F2", bed, 1.2, 2, "f.2")):
        r.add(f"床掘り{mark}", "土工", f"床掘り {mark}", "バックホウ", "volume", L=b, W=b, H=depth, n=n, code="EX01", table=("床掘り", "バックホウ"),
              at=at, evidence=f"{mark} 根切り底 GL-{depth * 1000:,.0f} / 地業幅 {b * 1000:,.0f}×{b * 1000:,.0f}", conf="low", note=slope)
    for mark, b, n, at in (("F1", 1.7, 4, "f.1"), ("F2", bed, 2, "f.2")):
        r.add(f"砕石{mark}", "地業", f"砕石地業 {mark}", "RC-40 t=100", "volume", L=b, W=b, H=0.1, n=n, code="GR01", table=("砕石地業", "RC-40 t=100"),
              at=at, evidence=f"砕石地業 RC-40 t=100 / 地業幅 {b * 1000:,.0f}×{b * 1000:,.0f}")
    for mark, b, n, at in (("F1", 1.7, 4, "f.1"), ("F2", bed, 2, "f.2")):
        r.add(f"均し{mark}", "コンクリート", f"均しコンクリート {mark}", "Fc18 t=50", "volume", L=b, W=b, H=0.05, n=n, code="CO01",
              table=("均しコンクリート", "Fc18 t=50"), at=at, evidence=f"均しコンクリート t=50 / 地業幅 {b * 1000:,.0f}×{b * 1000:,.0f}")
    body, form = ("基礎・柱型コンクリート", "Fc24"), ("型枠", "普通合板")
    sizes = (("基礎", "F1", 1.5, 0.4, 4, "f.1", "F1 1,500 1,500 400"), ("基礎", "F2", f2, 0.45, 2, "f.2", f"F2 {f2t} {f2t} 450"),
             ("柱型", "", 0.5, 0.7, 6, "c.1", "500×500 700 / 全6箇所共通"))
    for part, mark, b, h, n, at, ev in sizes:
        r.add(f"コンクリート{part}{mark}", "コンクリート", f"{part}コンクリート {mark}".strip(), "Fc24", "volume", L=b, W=b, H=h, n=n, code="CO02", table=body, at=at, evidence=ev)
    for part, mark, b, h, n, at, ev in sizes:
        r.add(f"型枠{part}{mark}", "型枠", f"{part}型枠 {mark}".strip(), "普通合板", "side_area", L=b, W=b, H=h, n=n, code="FW01", table=form, at=at, evidence=ev)
    d13 = ("鉄筋", "D13 SD295")
    r.add("ベース筋F1", "鉄筋", "ベース筋 F1", "D13 SD295", "mass", L=1.36, n=64, code="RB02", table=d13, at="f.1", evidence="各8-D13 L=1,360", conf="medium", note="本数：8本×2方向×4箇所＝64本")
    r.add("ベース筋F2", "鉄筋", "ベース筋 F2", "D13 SD295", "mass", L=p["bar2"] / 1000, n=40, code="RB02", table=d13, at="f.2", evidence=f"各10-D13 L={p['bar2']:,}", conf="medium", note="本数：10本×2方向×2箇所＝40本")
    r.add("柱型主筋", "鉄筋", "柱型主筋", "D19 SD345", "mass", L=1.35, n=48, code="RB04", table=("鉄筋", "D19 SD345"), at="c.1", evidence="8-D19 L=1,350", conf="medium", note="本数：8本×6箇所＝48本")
    r.add("柱型帯筋", "鉄筋", "柱型帯筋", "D10 SD295", "mass", L=1.72, n=p["hoops"] * 6, code="RB01", table=("鉄筋", "D10 SD295"), at="c.1", evidence=f"{p['hoops']}-D10 L=1,720", conf="medium", note=f"本数：{p['hoops']}本×6箇所＝{p['hoops'] * 6}本")
    for n, (mark, part, size, length, count, mass) in enumerate((
            ("C1", "柱", "H-200×200×8×12", 3.5, 6, 49.9), ("G1", "梁", "H-300×150×6.5×9", 6.0, 4, 36.7), ("G2", "梁", "H-300×150×6.5×9", 5.0, 3, 36.7)), 1):
        r.add(mark, "鉄骨", f"鉄骨{part} {mark}", f"{size} SS400", "mass", L=length, n=count, mass=mass, code="ST01", table=("鉄骨", "SS400"),
              at=f"steel.{n}", evidence=f"{mark} {size} {length * 1000:,.0f} {count} {mass} kg/m")
    r.add("屋根", "屋根", "折板屋根", "ガルバリウム鋼板 H88", "area", L=13.0, W=6.0, code="RF01", table=("折板屋根", "ガルバリウム鋼板 H88"), at="finish.1", evidence="屋根 ガルバリウム鋼板 折板 H88 13,000×6,000")
    wall = ("外壁 角波鋼板", "ガルバリウム鋼板 t=0.5")
    r.add("外壁", "外壁", "外壁 角波鋼板", wall[1], "side_area", L=12.2, W=5.2, H=3.6, code="WL01", table=wall, at="finish.2", evidence="外壁 平面 12,200×5,200、高さ 3,600")
    doors = (("SD-1", 0.9, 2.1, 1, "鋼製ドア", "900×2100", "DW01", "door.1"), ("SS-1", 3.0, 3.0, 1, "シャッター", "3000×3000", "DW02", "door.2"),
             ("AW-1", 1.6, 0.9, p["windows"], "アルミ窓", "1600×900", "DW03", "door.3"))
    for mark, w, h, n, *_, at in doors:
        r.add(f"控除{mark}", "外壁", f"外壁 開口控除 {mark}", wall[1], "area", L=w, W=h, n=-n, code="WL01", table=wall, at=at, evidence=f"{mark} {w * 1000:,.0f}×{h * 1000:,.0f} {n}", conf="medium", note="外壁の面積から差し引く開口部です。")
    for mark, w, h, n, name, spec, code, at in doors:
        r.add(mark, "建具", f"{name} {mark}", spec, "count", n=n, unit="箇所", code=code, table=(name, spec), at=at, evidence=f"{mark} {w * 1000:,.0f}×{h * 1000:,.0f} {n}")
    if p["paint"]:
        r.add("床塗装", "内装", "床 防塵塗装", "", "area", L=12.0, W=5.0, code="FL01", table=("床 防塵塗装", ""), at="finish.3", evidence="床 防塵塗装 12,000×5,000")
    r.check("B1", "基礎", p["cover"], "note1.3", f"鉄筋のかぶり厚さ（基礎）：{p['cover']}mm")
    r.warnings = ["埋戻しと残土処分は、余掘りの条件が決まるまで算出できないため、含めていません。",
                  "柱脚のアンカーボルトとベースプレートの記載がありません。別図があるか確認してください。"]
    return r


def draw(s: Sheet, p: dict, rows):
    foundation(s, p)
    envelope(s, p)
    if rows:
        quantity_table(s, 270, 262, rows)
