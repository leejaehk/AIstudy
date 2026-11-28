# -*- coding: utf-8 -*-
"""살아있음 알리기·서버 끄기·자동 종료·내부 IP"""

import os
import threading
import time

from flask import jsonify

from aistudy.config import AUTO_STOP_SECONDS
from aistudy.server import admin_required, app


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


@app.post("/api/shutdown")
@admin_required
def post_shutdown(user):
    """'서버 끄기' 버튼. 답을 먼저 보낸 뒤 잠시 있다가 서버를 끈다."""
    print("\n  서버 끄기 버튼으로 서버를 종료합니다.")
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return jsonify({"ok": True})


def watch_idle():
    while True:
        time.sleep(3)
        if _last_seen is None:
            continue  # 브라우저가 한 번도 안 붙었으면 기다린다
        if time.monotonic() - _last_seen > AUTO_STOP_SECONDS:
            print("\n  창이 모두 닫혀 서버를 종료합니다.")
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
