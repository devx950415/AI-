"""起動用プログラム（Windows・Mac共通）。設定を読み、サーバーを立ててブラウザーを開く。"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 8765


def load_env(root: Path = ROOT) -> None:
    """.env を読む。メモ帳が付ける「.txt」とBOMも受け付ける。既にある環境変数が優先。"""
    for name in (".env", ".env.txt"):
        path = root / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if not sep or key.startswith("#"):
                continue
            value = value.strip().strip("\"'")
            if value and not os.environ.get(key.strip()):
                os.environ[key.strip()] = value
        return


def port_is_free(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            return False
    with socket.socket() as s:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))  # Windowsが予約しているポートはここで失敗する
        except OSError:
            return False
    return True


def choose_port(host: str) -> int:
    fixed = os.environ.get("PORT")
    if fixed:
        if not port_is_free(host, int(fixed)):
            sys.exit(f"ポート {fixed} は使用中です。.env の PORT を別の番号に変えてください。")
        return int(fixed)
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 50):
        if port_is_free(host, port):
            if port != DEFAULT_PORT:
                print(f"\n  ポート {DEFAULT_PORT} は使用中のため、{port} で起動します。\n  前に開いたAI積算の黒い画面が残っていれば、閉じてください。", flush=True)
            return port
    sys.exit("空いているポートが見つかりません。.env の PORT で番号を指定してください。")


def open_browser(url: str, port: int) -> None:
    for _ in range(100):
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(url)
                return
        time.sleep(0.2)


def main() -> None:
    os.chdir(ROOT)
    load_env()
    host = os.environ.get("HOST") or "127.0.0.1"
    port = choose_port(host)

    import uvicorn

    from app.main import app  # 設定を読み終えてから読み込む

    url = f"http://127.0.0.1:{port}"
    print(f"\n  AI積算 テスト版： {url}\n  終了するには、この画面を閉じるか Ctrl+C を押してください。\n", flush=True)
    if os.environ.get("OPEN_BROWSER", "1") != "0":
        threading.Thread(target=open_browser, args=(url, port), daemon=True).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
