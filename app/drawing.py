"""PDF図面を、画面表示とAI解析に使う画像と文字情報に変換する。"""
from __future__ import annotations

import io
import math
import threading
from dataclasses import dataclass, field

import pypdfium2 as pdfium
from PIL import Image

MAX_PAGES = 10
# Claudeが画像を縮小せずに読める上限（Claude 4.7以降）。超えると座標がずれる。
MAX_EDGE = 2576
MAX_VISUAL_TOKENS = 4784
A3_LONG_SIDE_PT = 420 / 25.4 * 72

_pdfium_lock = threading.Lock()  # PDFiumはスレッドセーフではない


class DrawingError(ValueError):
    """利用者にそのまま見せるエラー。"""


@dataclass
class Page:
    number: int
    image: bytes  # 全体画像(PNG)
    width: int
    height: int
    tiles: list[bytes] = field(default_factory=list)  # 大判図面の拡大画像
    text: str = ""


def _fits(w: int, h: int) -> bool:
    cols, rows = math.ceil(w / 28), math.ceil(h / 28)
    return cols * 28 <= MAX_EDGE and rows * 28 <= MAX_EDGE and cols * rows <= MAX_VISUAL_TOKENS


def fit_scale(w_pt: float, h_pt: float) -> float:
    lo, hi = 0.0, MAX_EDGE / max(w_pt, h_pt)
    for _ in range(40):
        mid = (lo + hi) / 2
        if _fits(math.ceil(w_pt * mid), math.ceil(h_pt * mid)):
            lo = mid
        else:
            hi = mid
    return lo


def _png(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _render(page: pdfium.PdfPage, scale: float, crop=(0, 0, 0, 0)) -> Image.Image:
    return page.render(scale=scale, crop=crop).to_pil()


def _tiles(page: pdfium.PdfPage) -> list[bytes]:
    """A3より大きい図面は2×2に分割し、重なりを付けて拡大する。"""
    w, h = page.get_size()
    tw, th = w * 0.55, h * 0.55
    scale = fit_scale(tw, th)
    out = []
    for top in (True, False):
        for left in (True, False):
            crop = (
                0 if left else w - tw, h - th if top else 0,
                w - tw if left else 0, 0 if top else h - th,
            )
            out.append(_png(_render(page, scale, crop)))
    return out


def load_pdf(data: bytes) -> list[Page]:
    with _pdfium_lock:
        try:
            doc = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as e:
            raise DrawingError("PDFを開けませんでした。破損しているか、パスワードで保護されています。") from e
        try:
            if len(doc) > MAX_PAGES:
                raise DrawingError(f"テスト版で扱えるのは{MAX_PAGES}ページまでです（このPDFは{len(doc)}ページ）。必要なページだけに分けてください。")
            pages = []
            for number, page in enumerate(doc, 1):
                w, h = page.get_size()
                image = _render(page, fit_scale(w, h))
                pages.append(Page(
                    number=number, image=_png(image), width=image.width, height=image.height,
                    tiles=_tiles(page) if max(w, h) > A3_LONG_SIDE_PT * 1.05 else [],
                    text=page.get_textpage().get_text_bounded().strip(),
                ))
            return pages
        finally:
            doc.close()
