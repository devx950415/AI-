"""データの形。AIが返す項目（Extraction以下）と、画面で編集する項目（Project以下）。"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

FIELDS = {"building": "建築", "civil": "土木", "railway": "鉄道", "electrical": "電気設備", "mechanical": "機械設備"}
FieldName = Literal["building", "civil", "railway", "electrical", "mechanical"]
DOCS = {"design": "設計図", "construction": "施工図"}
DocName = Literal["design", "construction"]


class Method(str, Enum):
    """数量の計算方法。計算自体は estimate.py が行い、AIには計算させない。"""

    volume = "volume"  # 長さ×幅×高さ×箇所
    area = "area"  # 長さ×幅×箇所
    side_area = "side_area"  # 2×(長さ+幅)×高さ×箇所（型枠、角ダクトなど）
    section = "section"  # 断面積×長さ×箇所。断面積が2つあれば平均（平均断面法）
    length = "length"  # 長さ×箇所
    count = "count"  # 箇所
    mass = "mass"  # 長さ×箇所×単位質量
    stated = "stated"  # 図面に書かれた数量をそのまま使う


Confidence = Literal["high", "medium", "low"]


# --- AIが返す形。null可の項目は、出力形式の上限（16個）に余裕を残して最小限にする ---
class TableRow(BaseModel):
    no: int = Field(description="行番号。1から順に付ける")
    name: str = Field(description="名称")
    spec: str = Field(description="規格・仕様。なければ空文字")
    quantity: float = Field(description="数量表に書かれた数量")
    unit: str = Field(description="単位")
    page: int
    bbox: list[float] = Field(description="行の位置 [左, 上, 右, 下]。全体画像のピクセル座標。不明なら空配列")


class ExtractedItem(BaseModel):
    category: str = Field(description="工種。例: 土工、コンクリート、舗装、軌道、照明器具、配管")
    name: str = Field(description="名称。部材記号や測点があれば含める。例: 基礎コンクリート F1、掘削 No.0〜No.1")
    spec: str = Field(description="規格・仕様。図面に記載がなければ空文字")
    method: Method
    length_m: Optional[float] = Field(description="長さ(m)")
    width_m: Optional[float] = Field(description="幅(m)")
    height_m: Optional[float] = Field(description="高さ・厚さ・深さ(m)")
    area1_m2: Optional[float] = Field(description="method=sectionの断面積(m2)。平均断面法では始点側")
    area2_m2: Optional[float] = Field(description="平均断面法の終点側の断面積(m2)。断面が一定ならnull")
    count: Optional[float] = Field(description="箇所数・本数・台数。開口などの控除は負の数")
    unit_mass_kg_m: Optional[float] = Field(
        description="単位質量(kg/m)。鋼材で図面に記載がある場合のみ。異形鉄筋はnull"
    )
    stated_quantity: Optional[float] = Field(description="method=statedのときの記載数量")
    unit: str = Field(description="method=count・statedのときの単位。例: 本、台、組、面、箇所。それ以外は空文字")
    price_code: str = Field(description="単価表のコード。該当がなければ空文字")
    table_no: int = Field(description="この項目が含まれる数量表の行番号。なければ0")
    design_no: int = Field(description="対応する設計図の項目番号。設計図の一覧が渡されていない、または対応がなければ0")
    page: int = Field(description="根拠があるページ番号（1始まり）")
    evidence: str = Field(description="根拠とした図面上の記載。図面の文字をそのまま引用")
    bbox: list[float] = Field(description="根拠の位置 [左, 上, 右, 下]。全体画像のピクセル座標。不明なら空配列")
    confidence: Confidence
    note: str = Field(description="確認が必要な理由や読み取れなかった点。なければ空文字")


class SpecValue(BaseModel):
    rule_id: str = Field(description="確認項目の一覧にあるID")
    place: str = Field(description="部位・場所。例: 基礎 F1、下層路盤、VP75")
    value: Optional[float] = Field(description="図面に書かれた値を、確認項目の単位に換算した数値。記載がなければnull")
    page: int
    evidence: str = Field(description="根拠とした図面の文字をそのまま引用。なければ空文字")
    bbox: list[float] = Field(description="根拠の位置 [左, 上, 右, 下]。全体画像のピクセル座標。不明なら空配列")
    note: str = Field(description="確認が必要な点。なければ空文字")


class Extraction(BaseModel):
    field: FieldName = Field(description="図面の主な分野。building=建築、civil=土木、railway=鉄道、electrical=電気設備、mechanical=機械設備")
    drawing_title: str = Field(description="図面名称。なければ空文字")
    scale: str = Field(description="縮尺。なければ空文字")
    summary: str = Field(description="何の図面かを1〜2文で")
    quantity_table: list[TableRow] = Field(description="図面に数量表がある場合の全行。なければ空配列")
    items: list[ExtractedItem]
    spec_values: list[SpecValue] = Field(description="確認項目のうち、この図面の工事に当てはまるもの")
    warnings: list[str] = Field(description="図面全体についての注意点・不足情報")


# --- 画面で編集する形。未入力の数値はNone ---
LIMIT = 10**9  # 入力できる数の上限（画面の app.js と同じ）
Number = Annotated[Decimal, Field(ge=-LIMIT, le=LIMIT)]


class Item(BaseModel):
    id: str = ""
    link: str = ""  # 設計図の行は数量表の行のid、施工図の行は対応する設計図の行のid
    category: str = ""
    name: str = ""
    spec: str = ""
    method: Method = Method.volume
    length_m: Optional[Number] = None
    width_m: Optional[Number] = None
    height_m: Optional[Number] = None
    area1_m2: Optional[Number] = None
    area2_m2: Optional[Number] = None
    count: Optional[Number] = None
    unit_mass_kg_m: Optional[Number] = None
    stated_quantity: Optional[Number] = None
    unit: str = ""
    price_code: str = ""
    unit_price: Optional[Decimal] = Field(default=None, ge=0, le=LIMIT)
    page: Optional[int] = None
    evidence: str = ""
    bbox: Optional[list[float]] = None  # ページに対する割合(0〜1)
    confidence: Confidence = "high"
    note: str = ""
    checked: bool = False


class Table(BaseModel):
    id: str
    name: str = ""
    spec: str = ""
    quantity: Number
    unit: str = ""
    page: Optional[int] = None
    bbox: Optional[list[float]] = None


class Spec(BaseModel):
    rule_id: str
    place: str = ""
    value: Optional[Number] = None
    page: Optional[int] = None
    evidence: str = ""
    bbox: Optional[list[float]] = None
    note: str = ""


class Document(BaseModel):
    title: str = ""
    items: list[Item] = Field(default=[], max_length=2000)
    table: list[Table] = Field(default=[], max_length=1000)
    spec_values: list[Spec] = Field(default=[], max_length=500)


class Rates(BaseModel):
    """諸経費率(%)。初期値はすべて仮の値。"""

    temporary: Decimal = Field(default=Decimal("5"), ge=0, le=100)  # 共通仮設費率
    site: Decimal = Field(default=Decimal("10"), ge=0, le=100)  # 現場管理費率
    general: Decimal = Field(default=Decimal("10"), ge=0, le=100)  # 一般管理費等率
    tax: Decimal = Field(default=Decimal("10"), ge=0, le=100)  # 消費税率


ActualKind = Literal["item", "direct", "temporary", "site", "general", "price", "tax", "total", "subtotal"]


class ActualRow(BaseModel):
    """実際の見積書の1行。kindがitem以外は、経費や合計の行。"""

    id: str
    kind: ActualKind = "item"
    category: str = ""
    name: str = ""
    spec: str = ""
    quantity: Optional[Decimal] = None
    unit: str = ""
    unit_price: Optional[Decimal] = None
    amount: Optional[Decimal] = None


class Project(BaseModel):
    title: str = ""
    design: Optional[Document] = None
    construction: Optional[Document] = None
    basis: DocName = "design"  # 見積もりに使う数量
    rates: Rates = Rates()
    actual: list[ActualRow] = Field(default=[], max_length=2000)
    links: dict[str, str] = {}  # 人が直した対応づけ：内訳のキー → 実際の見積の行id（空文字は対応なし）
