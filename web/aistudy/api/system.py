# -*- coding: utf-8 -*-
"""살아있음 알리기·서버 끄기·자동 종료·내부 IP"""

import os
import subprocess
import sys
import threading
import time

from flask import jsonify

from aistudy.config import AUTO_STOP_SECONDS, BASE_DIR
from aistudy.server import app, owner_required


# --- 아무도 안 보고 있으면 서버를 끈다 ---------------------------------------
#
# 브라우저가 열려 있는 동안 5초마다 /api/ping 을 보냅니다. 창을 닫으면 ping 이
# 끊기고, AUTO_STOP_SECONDS 만큼 지나면 서버가 스스로 종료됩니다(= 검은 창도
# 같이 닫힘). 새로고침 정도의 짧은 끊김은 넘어가고, 폰만 켜져 있어도 유지됩니다.

_last_seen = None  # 마지막으로 누군가 접속해 있던 시각 (None = 아직 아무도 안 옴)


@app.get("/api/ping")   # 로그인 전에도 보내야 하므로 열어 둔다
def get_ping():
    global _last_seen
    _last_seen = time.monotonic()
    return jsonify({"ok": True})


def exit_after_requests(code):
    """처리 중인 요청(여러 파일에 나눠 저장하는 중일 수 있다)이 끝난 뒤에 끈다."""
    from aistudy.server import _one_at_a_time
    _one_at_a_time.acquire()
    os._exit(code)


@app.post("/api/shutdown")
@owner_required
def post_shutdown(user):
    """'서버 끄기' 버튼 (서버장만). 답을 먼저 보낸 뒤 잠시 있다가 서버를 끈다."""
    print(f"\n  Server stopped by {user}.", flush=True)
    threading.Timer(0.5, exit_after_requests, [0]).start()
    return jsonify({"ok": True})


# '웹앱 실행.bat' 에게 알리는 종료 번호 (bat 에도 같은 뜻으로 적혀 있다)
#   0 = 서버 끄기 버튼 → 꺼진 채로 둔다      3 = 서버 다시 켜기 → 곧바로 다시 켠다
#   4 = 이미 켜져 있음 → 멈춘다              그 밖 = 오류 → 5초 뒤 다시 켠다
RESTART_CODE = 3
PORT_BUSY_CODE = 4


def start_new_server():
    """새 검은 창에서 서버를 하나 더 켠다.

    새 서버는 AISTUDY_START_WAIT 초만큼 기다렸다가 켜지므로, 그 사이에 지금
    서버가 꺼지면서 5000번 자리를 비워 준다. 브라우저는 새로 열지 않는다.
    """
    env = dict(os.environ, AISTUDY_NO_BROWSER="1", AISTUDY_START_WAIT="2")
    # 새 창으로 띄운다. 같은 창을 쓰면 지금 창이 닫힐 때 함께 꺼진다.
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([sys.executable, os.path.join(BASE_DIR, "app.py")],
                     cwd=os.path.dirname(BASE_DIR), env=env,
                     creationflags=flags)


@app.post("/api/restart")
@owner_required
def post_restart(user):
    """'서버 다시 켜기' 버튼 (서버장만).

    '웹앱 실행.bat' 으로 켰으면(AISTUDY_SUPERVISED) 종료 번호 3 으로 끝내고,
    bat 이 같은 창에서 곧바로 다시 켠다 — 그래야 다시 켠 뒤에도 '오류로
    꺼지면 저절로 다시 켜기'가 이어진다. 그렇지 않으면 새 창에 서버를 하나
    더 띄운 뒤 지금 서버를 끈다.

    서버가 완전히 꺼진 뒤에는 화면에서 켤 수 없다 (요청을 받을 서버가 없으니까).
    그때는 서버 PC에서 '웹앱 실행.bat' 을 실행해야 한다.
    """
    if os.environ.get("AISTUDY_SUPERVISED"):
        print(f"\n  Server restarting (by {user}).", flush=True)
        threading.Timer(0.5, exit_after_requests, [RESTART_CODE]).start()
        return jsonify({"ok": True})
    try:
        start_new_server()
    except OSError as err:
        return jsonify({"error": f"새 서버를 켜지 못했어요: {err}"}), 500
    print(f"\n  Server restarting (by {user}).", flush=True)
    threading.Timer(0.5, exit_after_requests, [0]).start()
    return jsonify({"ok": True})


# --- 코드가 바뀌면 저절로 다시 켜기 ----------------------------------------
#
# 서버는 켤 때 읽은 코드로 계속 돈다. 그래서 코드를 고치거나 GitHub에서 새
# 코드를 받으면 다시 켜야 하는데, 이것을 사람이 매번 하지 않아도 되게 한다.
# '웹앱 실행.bat' 으로 켰을 때만 쓴다 (bat 이 종료 번호 3 을 보고 곧바로 다시
# 켜 준다). 여러 파일을 고치는 중일 수 있으므로 조용해질 때까지 기다리고,
# 새 코드에 문법 오류가 있으면 다시 켜지 않고 지금 서버를 그대로 둔다.

CODE_CHECK_SECONDS = 2      # 몇 초마다 살펴볼지
CODE_QUIET_SECONDS = 4      # 마지막으로 바뀐 뒤 이만큼 조용하면 다시 켠다


def code_files():
    """살펴볼 파이썬 파일들 (app.py 와 aistudy/ 아래, 자동 시험은 빼고)."""
    found = [os.path.join(BASE_DIR, "app.py")]
    for root, dirs, files in os.walk(os.path.join(BASE_DIR, "aistudy")):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [os.path.join(root, f) for f in files if f.endswith(".py")]
    return found


def code_stamp():
    """파일마다 마지막으로 고친 시각. 파일이 새로 생기거나 없어져도 달라진다."""
    stamp = {}
    for path in code_files():
        try:
            stamp[path] = os.path.getmtime(path)
        except OSError:
            pass
    return stamp


def code_compiles(paths):
    """바뀐 파일들에 문법 오류가 없는지. 오류면 (False, 까닭)."""
    import py_compile
    for path in paths:
        try:
            py_compile.compile(path, doraise=True)
        except py_compile.PyCompileError as err:
            return False, f"{os.path.basename(path)}: {err.msg.strip()[-200:]}"
        except OSError:
            pass                     # 지워진 파일
    return True, None


def watch_code():
    """코드가 바뀌면, 조용해진 뒤 문법을 확인하고 서버를 다시 켠다."""
    from aistudy.server import _one_at_a_time
    seen = code_stamp()
    changed_at = None
    while True:
        time.sleep(CODE_CHECK_SECONDS)
        now = code_stamp()
        if now != seen:
            changed = [p for p in set(now) | set(seen) if now.get(p) != seen.get(p)]
            seen = now
            changed_at = time.monotonic()
            pending = getattr(watch_code, "pending", set()) | set(changed)
            watch_code.pending = pending
            continue
        if changed_at is None or time.monotonic() - changed_at < CODE_QUIET_SECONDS:
            continue
        pending = sorted(getattr(watch_code, "pending", set()))
        ok, why = code_compiles([p for p in pending if os.path.exists(p)])
        changed_at = None
        if not ok:
            print(f"\n  [!] New code has an error, so the server keeps running the "
                  f"old code. Fix it and save again.\n      {why}",
                  file=sys.stderr, flush=True)
            continue
        watch_code.pending = set()
        names = ", ".join(os.path.basename(p) for p in pending[:5])
        print(f"\n  Code changed ({names}) - restarting with the new code...",
              flush=True)
        _one_at_a_time.acquire()     # 저장 중인 요청이 끝난 뒤에 끈다
        os._exit(RESTART_CODE)


def watch_idle():
    while True:
        time.sleep(3)
        if _last_seen is None:
            continue  # 브라우저가 한 번도 안 붙었으면 기다린다
        if time.monotonic() - _last_seen > AUTO_STOP_SECONDS:
            print("\n  All windows are closed - stopping the server.")
            os._exit(0)


def lan_ip():
    """같은 와이파이의 폰이 접속할 주소를 찾는다."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # 실제로 보내지는 않고 경로만 확인
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
