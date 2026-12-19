# -*- coding: utf-8 -*-
"""관리 PIN 을 잊어버렸을 때 처음 PIN(123456)으로 돌립니다. 서버 PC에서만 쓰세요.

    python "web/관리PIN초기화.py"              (아이디를 물어봅니다)
    python "web/관리PIN초기화.py" 아이디

돌린 뒤에는 서버 PC의 브라우저(http://127.0.0.1:5000)에서 비밀번호와 처음
PIN(123456)으로 로그인하고, '계정 설정 → 관리 PIN' 에서 새 PIN 을 정하세요.
처음 PIN 인 동안에는 폰 등 다른 기기에서 그 계정으로 로그인할 수 없습니다.

이 파일을 실행할 수 있다는 것은 서버 PC 앞에 있다는 뜻이라 따로 확인하지
않습니다. 비밀번호는 건드리지 않습니다.
"""

import os
import sys

# 윈도우 명령창에서 한글이 깨지지 않게
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
except (AttributeError, OSError):
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aistudy.config import DEFAULT_PIN, SERVER_OWNERS  # noqa: E402
from aistudy.data.accounts import Users  # noqa: E402
from aistudy.storage import SaveError  # noqa: E402


def main():
    users = Users()
    username = (sys.argv[1] if len(sys.argv) > 1
                else input("PIN을 돌릴 아이디: ")).strip()

    row = users.get(username)
    if not row:
        print(f"'{username}' 아이디가 없습니다.")
        return 1
    if not (row.get("admin") or username in SERVER_OWNERS):
        print(f"'{username}' 은(는) 관리자·서버장이 아니라 관리 PIN이 없습니다.")
        return 1

    try:
        changed = users.reset_pin(username)
    except SaveError:
        print("저장하지 못했습니다. 서버를 끄고 다시 해 보세요.")
        return 1

    if changed:
        print(f"'{username}' 의 관리 PIN을 처음 PIN({DEFAULT_PIN})으로 돌렸습니다.")
    else:
        print(f"'{username}' 은(는) 이미 처음 PIN({DEFAULT_PIN})입니다.")
    port = os.environ.get("AISTUDY_PORT", "5000")
    print(f"서버 PC의 브라우저에서 http://127.0.0.1:{port} 으로 들어가 비밀번호와")
    print(f"PIN {DEFAULT_PIN} 으로 로그인한 뒤, '계정 설정 → 관리 PIN' 에서 새 PIN을 정하세요.")
    return 0


if __name__ == "__main__":
    code = main()
    if len(sys.argv) <= 1:          # 더블클릭으로 켰으면 창이 바로 닫히지 않게
        input("\nEnter 를 누르면 닫힙니다.")
    sys.exit(code)
