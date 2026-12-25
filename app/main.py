"""AI積算テスト版のWebサーバー。"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import mimetypes
import os
import secrets
import threading
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

from . import excel
from .actual import ActualError, load_actual
from .drawing import DrawingError, Page, load_pdf
from .estimate import load_prices, to_decimals, to_item
from .extract import ExtractionError, extract, has_credentials, normalize_boxes
from .models import DOCS, FIELDS, LIMIT, Extraction, Project
from .review import evaluate, load_rules

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
SAMPLES = ROOT / "samples"
SAMPLE_FILES = ("design.pdf", "construction.pdf", "actual.xlsx")
MAX_BYTES = 30 * 1024 * 1024
MAX_JOBS = 20
MAX_RUNNING = 3

# Windowsではレジストリの設定次第で種類の判定が変わり、画面が崩れることがある
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")

log = logging.getLogger("sekisan")


def _fingerprint(folder: Path, pattern: str) -> str:
    """ファイルの更新を見分ける短い値。"""
    files = [(p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(folder.glob(pattern))]
    return hashlib.sha256(repr(files).encode()).hexdigest()[:12]


BUILD = _fingerprint(Path(__file__).parent, "*.py")  # 起動した時点のプログラムの版
app = FastAPI(title="AI積算 テスト版", docs_url=None, redoc_url=None, openapi_url=None)

# 図面はメモリ上だけに置く。サーバーを止めると消える。
jobs: OrderedDict[str, dict] = OrderedDict()
jobs_lock = threading.Lock()


@app.middleware("http")
async def require_password(request: Request, call_next):
    """APP_PASSWORDを設定すると、全ページでパスワードを求める（ユーザー名は任意）。"""
    password = os.environ.get("APP_PASSWORD")
    if password:
        given = ""
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "basic":
            try:
                given = base64.b64decode(token).decode().partition(":")[2]
            except ValueError:
                pass
        if not secrets.compare_digest(given.encode(), password.encode()):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="sekisan", charset="UTF-8"'})
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-cache")  # 更新後に、古い画面の部品が使われないようにする
    return response


def _add_job(job: dict) -> str:
    job_id = secrets.token_urlsafe(12)
    with jobs_lock:
        if sum(j["status"] == "running" for j in jobs.values()) >= MAX_RUNNING:
            raise HTTPException(429, "ほかの図面を解析中です。終わってから再実行してください。")
        for old in [k for k, j in jobs.items() if j["status"] != "running"][: max(0, len(jobs) - MAX_JOBS + 1)]:
            del jobs[old]
        jobs[job_id] = job
    return job_id


def _document(doc: str, x: Extraction, design: Extraction | None) -> dict:
    """AIの結果を画面用にする。番号での対応づけを、行を消しても崩れないidに置き換える。"""
    prices, prefix = load_prices(), doc[0]
    tables = {t.no: f"t{n}" for n, t in enumerate(x.quantity_table, 1)}
    known = len(design.items) if design else 0
    items = []
    for n, i in enumerate(x.items, 1):
        link = tables.get(i.table_no, "") if doc == "design" else f"d{i.design_no}" if 1 <= i.design_no <= known else ""
        items.append(to_item(i, prices, f"{prefix}{n}", link))
    return {
        "title": x.drawing_title, "scale": x.scale, "summary": x.summary, "warnings": x.warnings,
        "items": [i.model_dump(mode="json") for i in items],
        "table": [{**to_decimals(t.model_dump(exclude={"no"})), "id": f"t{n}"} for n, t in enumerate(x.quantity_table, 1) if abs(t.quantity) <= LIMIT],
        "spec_values": [to_decimals(v.model_dump()) for v in x.spec_values],
    }


def _result(found: dict[str, Extraction], usages: list[dict], actual: list | None = None) -> dict:
    usd = [u["usd"] for u in usages]
    return {
        "field": FIELDS[next(iter(found.values())).field],
        "docs": {doc: _document(doc, x, found.get("design")) for doc, x in found.items()},
        "actual": [a.model_dump(mode="json") for a in actual or []],
        "usage": None if not usages else {"calls": usages, "usd": None if None in usd else round(sum(usd), 3)},
    }


def _run(job: dict, files: dict[str, bytes], field: str, instructions: str) -> None:
    try:
        for doc, data in files.items():
            job["pages"][doc] = load_pdf(data)
        found, usages = {}, []
        for step, doc in enumerate(files, 1):
            job["step"] = step
            design = found.get("design")
            found[doc], usage = extract(
                job["pages"][doc], load_prices(), load_rules(), doc=doc, field=field, instructions=instructions,
                design_items=design.items if design else None)
            usages.append(usage)
        job["result"] = _result(found, usages)
        job["status"] = "done"
    except (DrawingError, ExtractionError) as e:
        name = DOCS.get(doc, "")
        job.update(status="error", error=f"{name}：{e}")
    except Exception:
        log.exception("解析に失敗しました")
        job.update(status="error", error="予期しないエラーが発生しました。サーバーのログを確認してください。")
    finally:
        job["seconds"] = round(time.time() - job["started"])


@app.get("/api/status")
def status():
    # stale：動いている間にプログラムが更新された。画面と食い違うので、起動し直しを案内する
    return {"ai": has_credentials(), "fields": FIELDS, "build": BUILD, "stale": _fingerprint(Path(__file__).parent, "*.py") != BUILD}


def _read(file: UploadFile, label: str, limit: int = MAX_BYTES) -> bytes:
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"{label}のファイルが大きすぎます（{limit // 1024 // 1024}MBまで）。")
    return data


@app.post("/api/analyze")
def analyze(design: UploadFile | None = File(None), construction: UploadFile | None = File(None),
            field: str = Form(""), instructions: str = Form("", max_length=4000)):
    files = {doc: _read(f, DOCS[doc]) for doc, f in (("design", design), ("construction", construction)) if f is not None}
    if not files:
        raise HTTPException(400, "設計図か施工図のPDFを選んでください。")
    for doc, data in files.items():
        if b"%PDF-" not in data[:1024]:
            raise HTTPException(400, f"{DOCS[doc]}はPDFファイルを選んでください。CADデータは、PDFに書き出すと使えます。")
    if field and field not in FIELDS:
        raise HTTPException(400, "分野の指定が正しくありません。")
    if not has_credentials():
        raise HTTPException(503, "AIの接続設定がまだ済んでいません。いまはテスト図面をご利用ください。")
    steps = ["PDFを画像に変換する", *(f"AIが{DOCS[doc]}を読み取る" for doc in files)]
    job = {"status": "running", "steps": steps, "step": 0, "pages": {}, "started": time.time(), "demo": False}
    job_id = _add_job(job)
    threading.Thread(target=_run, args=(job, files, field, instructions), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/samples")
def samples():
    out = []
    for key, label in FIELDS.items():
        info = json.loads((SAMPLES / key / "design.json").read_text(encoding="utf-8"))
        out.append({"id": key, "field": label, "title": info["drawing_title"], "summary": info["summary"]})
    return out


@app.post("/api/samples/{field}")
def sample(field: str):
    """用意済みの読み取り結果を使う。AIは呼ばない。"""
    if field not in FIELDS:
        raise HTTPException(404, "テスト図面が見つかりません。")
    pages, found = {}, {}
    for doc in DOCS:
        pages[doc] = load_pdf((SAMPLES / field / f"{doc}.pdf").read_bytes())
        found[doc] = Extraction.model_validate_json((SAMPLES / field / f"{doc}.json").read_text(encoding="utf-8"))
        normalize_boxes(found[doc], pages[doc])
    actual = load_actual((SAMPLES / field / "actual.xlsx").read_bytes())
    job = {"status": "done", "steps": [], "step": 0, "pages": pages, "started": time.time(), "seconds": 0,
           "demo": True, "result": _result(found, [], actual)}
    return {"job_id": _add_job(job)}


@lru_cache(maxsize=len(FIELDS))
def _preview(field: str) -> bytes:
    """開始画面に出す、設計図1ページ目の縮小画像。"""
    image = Image.open(io.BytesIO(load_pdf((SAMPLES / field / "design.pdf").read_bytes())[0].image))
    image.thumbnail((1600, 1600))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


@app.get("/api/samples/{field}/preview.png")
def sample_preview(field: str):
    if field not in FIELDS:
        raise HTTPException(404, "テスト図面が見つかりません。")
    return Response(_preview(field), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/samples/{field}/{name}")
def sample_file(field: str, name: str):
    if field not in FIELDS or name not in SAMPLE_FILES:
        raise HTTPException(404, "ファイルが見つかりません。")
    return FileResponse(SAMPLES / field / name, filename=f"{field}_{name}")


@app.post("/api/actual")
def actual_api(file: UploadFile = File(...)):
    try:
        return load_actual(_read(file, "見積書", 10 * 1024 * 1024))
    except ActualError as e:
        raise HTTPException(400, str(e)) from e


def _job(job_id: str) -> dict:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "この解析結果は残っていません。図面をもう一度読み込んでください。")
    return job


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = _job(job_id)
    pages: dict[str, list[Page]] = job["pages"]
    return {
        "status": job["status"], "steps": job["steps"], "step": job["step"], "error": job.get("error"), "demo": job["demo"],
        "seconds": job.get("seconds", round(time.time() - job["started"])),
        "pages": [{"doc": doc, "number": p.number, "width": p.width, "height": p.height} for doc, ps in list(pages.items()) for p in ps],
        "result": job.get("result"),
    }


@app.get("/api/jobs/{job_id}/{doc}/{number}.png")
def page_image(job_id: str, doc: str, number: int):
    for p in _job(job_id)["pages"].get(doc, []):
        if p.number == number:
            return Response(p.image, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
    raise HTTPException(404, "ページが見つかりません。")


@app.get("/api/prices")
def prices():
    return list(load_prices().values())


@app.post("/api/evaluate")
def evaluate_api(project: Project):
    return evaluate(project, load_prices())


@app.post("/api/excel")
def excel_api(project: Project):
    name = quote(f"概算見積_{time.strftime('%Y%m%d')}.xlsx")
    return Response(
        excel.build(project, load_prices()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=\"estimate.xlsx\"; filename*=UTF-8''{name}"},
    )


@app.get("/")
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("{{v}}", _fingerprint(STATIC, "*.*")))


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
