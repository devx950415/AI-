"""Windowsに渡すZIPを dist/ に作る。.env や仮想環境は入れない。

    .venv/bin/python scripts/make_windows_zip.py
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ["start.bat", "run.py", "requirements.txt", "README.md", ".env.example",
           "requirements-dev.txt", "conftest.py", "app", "data", "samples", "scripts", "tests", "windows"]

out = ROOT / "dist" / "ai-sekisan-windows.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for name in INCLUDE:
        path = ROOT / name
        files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for f in files:
            if "__pycache__" not in f.parts and f.name != ".DS_Store":
                z.write(f, Path("ai-sekisan") / f.relative_to(ROOT))
print(out)
