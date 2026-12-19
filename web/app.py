# -*- coding: utf-8 -*-
"""AI 스터디메이트 - 웹 서버

PC와 폰에서 같은 주소로 접속해 함께 사용합니다.
실행: python web/app.py

코드는 web/aistudy/ 안에 주제별로 나뉘어 있습니다.
  config.py   설정값          storage.py  파일 읽고 쓰기
  data/       기록 저장        api/        화면 요청 받기
  server.py   Flask 앱        backup.py   자동 백업
"""

import os
import sys
import threading

# web/ 폴더를 찾을 수 있게 (python web/app.py 처럼 다른 곳에서 켜도 되도록)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 나뉜 파일들을 모두 불러온다. 불러오는 것만으로 화면 요청(API)이 등록되고,
# 예전처럼 app.users · app.PLANS 처럼 써도 되게 이름을 다시 내보낸다.
from aistudy.config import *  # noqa: F401,F403
from aistudy.storage import *  # noqa: F401,F403
from aistudy.data.accounts import *  # noqa: F401,F403
from aistudy.data.usage import *  # noqa: F401,F403
from aistudy.data.stats import *  # noqa: F401,F403
from aistudy.data.subjects import *  # noqa: F401,F403
from aistudy.data.asks import *  # noqa: F401,F403
from aistudy.data.payments import *  # noqa: F401,F403
from aistudy.data.quiz import *  # noqa: F401,F403
from aistudy.data.plans import *  # noqa: F401,F403
from aistudy.server import *  # noqa: F401,F403
from aistudy.stores import *  # noqa: F401,F403
from aistudy.api.account import *  # noqa: F401,F403
from aistudy.api.billing import *  # noqa: F401,F403
from aistudy.api.admin import *  # noqa: F401,F403
from aistudy.api.owner import *  # noqa: F401,F403
from aistudy.api.subjects import *  # noqa: F401,F403
from aistudy.limits import *  # noqa: F401,F403
from aistudy.api.usage import *  # noqa: F401,F403
from aistudy.api.asks import *  # noqa: F401,F403
from aistudy.api.quiz import *  # noqa: F401,F403
from aistudy.api.books import *  # noqa: F401,F403
from aistudy.api.stats import *  # noqa: F401,F403
from aistudy.api.plans import *  # noqa: F401,F403
from aistudy.api.planner import *  # noqa: F401,F403
from aistudy.backup import *  # noqa: F401,F403
from aistudy.api.system import *  # noqa: F401,F403

if __name__ == "__main__":
    # '서버 다시 켜기'로 켜졌으면, 예전 서버가 5000번 자리를 비울 때까지 기다린다
    import time
    time.sleep(float(os.environ.get("AISTUDY_START_WAIT") or 0))

    # 5000번이 이미 쓰이고 있으면 AISTUDY_PORT 로 바꿀 수 있습니다.
    port = int(os.environ.get("AISTUDY_PORT", 5000))

    # 이미 서버가 켜져 있으면(같은 자리를 쓰고 있으면) 하나 더 켜지 않는다.
    # '웹앱 실행.bat' 은 이 번호(4)를 보고 다시 켜기를 그만둔다.
    # 다시 켤 때는 예전 서버가 자리를 비우는 데 몇 초 걸릴 수 있으므로, 바로
    # 포기하지 않고 10초까지 기다려 본다. (예전에는 바로 '이미 켜져 있음'으로
    # 멈춰서, 코드가 바뀌어 저절로 다시 켤 때 서버가 꺼진 채로 남았다.)
    import socket
    for tries in range(10):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind(("0.0.0.0", port))
            break
        except OSError:
            time.sleep(1)
        finally:
            probe.close()
    else:
        print(f"\n  [!] Port {port} is already in use - "
              f"the server seems to be running already.")
        sys.exit(PORT_BUSY_CODE)

    ip = lan_ip()

    # 콘솔은 인코딩 문제가 잦아 영문으로 안내한다 (앱 화면은 한글)
    print()
    print(f"  AI Study Mate {VERSION}")
    print(f"  PC    : http://127.0.0.1:{port}")
    if ip:
        print(f"  Phone : http://{ip}:{port}   (same Wi-Fi as this PC)")
    print()
    if AUTO_STOP_SECONDS:
        print(f"  Note  : closes by itself ~{AUTO_STOP_SECONDS}s "
              f"after the last browser is closed")
    print("  Stop  : Ctrl+C in this window")
    made = backup_today()
    if made:
        print(f"  Backup: {made}")
    print()
    threading.Thread(target=backup_daily, daemon=True).start()

    # 서버가 뜬 뒤에 브라우저를 연다 (먼저 열면 오류 페이지가 뜬다).
    # AISTUDY_NO_BROWSER=1 이면 열지 않습니다.
    if not os.environ.get("AISTUDY_NO_BROWSER"):
        import webbrowser
        threading.Timer(1.5, webbrowser.open,
                        [f"http://127.0.0.1:{port}"]).start()

    if AUTO_STOP_SECONDS:
        threading.Thread(target=watch_idle, daemon=True).start()

    # '웹앱 실행.bat' 으로 켰으면, 코드가 바뀔 때 저절로 다시 켠다.
    # 끄고 싶으면 AISTUDY_NO_RELOAD=1
    if os.environ.get("AISTUDY_SUPERVISED") and not os.environ.get("AISTUDY_NO_RELOAD"):
        threading.Thread(target=watch_code, daemon=True).start()
        print("  Auto  : restarts by itself when the code changes")

    # host="0.0.0.0" 이어야 같은 와이파이의 폰에서도 접속됩니다.
    app.run(host="0.0.0.0", port=port, debug=False)
