# -*- coding: utf-8 -*-
"""관리 PIN 을 잊어버렸을 때 지웁니다. 서버를 켠 PC에서만 쓸 수 있습니다.

    python "web/관리PIN초기화.py"              (아이디를 물어봅니다)
    python "web/관리PIN초기화.py" 아이디

지운 뒤에는 서버 PC의 브라우저(http://127.0.0.1:5000)에서 비밀번호만으로
로그인하고, '계정 설정 → 관리 PIN' 에서 새 PIN 을 정하세요.
PIN 을 다시 정하기 전에는 폰 등 다른 기기에서 그 계정으로 로그인할 수 없습니다.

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

from aistudy.config import SERVER_OWNERS  # noqa: E402
from aistudy.data.accounts import Users  # noqa: E402
from aistudy.storage import SaveError  # noqa: E402


def main():
    users = Users()
    username = (sys.argv[1] if len(sys.argv) > 1
                else input("PIN을 지울 아이디: ")).strip()

    row = users.get(username)
    if not row:
        print(f"'{username}' 아이디가 없습니다.")
        return 1
    if not (row.get("admin") or username in SERVER_OWNERS):
        print(f"'{username}' 은(는) 관리자·서버장이 아니라 관리 PIN이 없습니다.")
        return 1
    if not row.get("pin"):
        print(f"'{username}' 은(는) 정해 둔 관리 PIN이 없습니다.")
        print("서버 PC에서 비밀번호만으로 로그인한 뒤 계정 설정에서 정하세요.")
        return 0

    try:
        users.clear_pin(username)
    except SaveError:
        print("저장하지 못했습니다. 서버를 끄고 다시 해 보세요.")
        return 1

    print(f"'{username}' 의 관리 PIN을 지웠습니다.")
    print("서버 PC의 브라우저에서 http://127.0.0.1:5000 으로 들어가 비밀번호만으로")
    print("로그인한 뒤, '계정 설정 → 관리 PIN' 에서 새 PIN을 정하세요.")
    return 0


if __name__ == "__main__":
    code = main()
    if len(sys.argv) <= 1:          # 더블클릭으로 켰으면 창이 바로 닫히지 않게
        input("\nEnter 를 누르면 닫힙니다.")
    sys.exit(code)
