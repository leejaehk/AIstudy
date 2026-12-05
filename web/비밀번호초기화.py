# -*- coding: utf-8 -*-
"""비밀번호를 잊어버렸을 때 임시 비밀번호(123456)로 돌립니다. 서버 PC에서만 쓰세요.

    python "web/비밀번호초기화.py"              (아이디를 물어봅니다)
    python "web/비밀번호초기화.py" 아이디

서버장처럼 생년월일 확인(앱의 '비밀번호를 잊으셨나요?')을 쓰기 어려울 때
씁니다. 돌린 뒤 30분 안에 임시 비밀번호로 로그인해 새 비밀번호를 정하세요.
관리자·서버장은 관리 PIN 도 함께 넣어야 합니다 (PIN 은 그대로 둡니다).

이 파일을 실행할 수 있다는 것은 서버 PC 앞에 있다는 뜻이라 따로 확인하지
않습니다.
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

from aistudy.config import TEMP_PASSWORD, TEMP_PASSWORD_MINUTES  # noqa: E402
from aistudy.data.accounts import Users  # noqa: E402
from aistudy.storage import SaveError  # noqa: E402


def main():
    users = Users()
    username = (sys.argv[1] if len(sys.argv) > 1
                else input("비밀번호를 돌릴 아이디: ")).strip()

    if not users.get(username):
        print(f"'{username}' 아이디가 없습니다.")
        return 1
    try:
        users.set_temp_password(username)
    except SaveError:
        print("저장하지 못했습니다. 서버를 끄고 다시 해 보세요.")
        return 1

    print(f"'{username}' 의 비밀번호를 임시 비밀번호 {TEMP_PASSWORD} 로 돌렸습니다.")
    print(f"{TEMP_PASSWORD_MINUTES}분 안에 로그인해서 새 비밀번호를 정하세요.")
    if users.is_admin(username):
        print("관리자·서버장 계정이라 관리 PIN도 함께 넣어야 합니다 (PIN은 그대로입니다).")
    return 0


if __name__ == "__main__":
    code = main()
    if len(sys.argv) <= 1:          # 더블클릭으로 켰으면 창이 바로 닫히지 않게
        input("\nEnter 를 누르면 닫힙니다.")
    sys.exit(code)
