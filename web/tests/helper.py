# -*- coding: utf-8 -*-
"""자동 시험 공통 준비 — 앱을 '빈 임시 폴더'로 켜고, 시험용 도우미를 준다.

실제 계정·기록(web/accounts.json 등)은 절대 건드리지 않습니다.
AISTUDY_DATA_DIR 를 임시 폴더로 정한 뒤에 앱을 불러오고, 혹시라도 다른
폴더를 쓰고 있으면 바로 멈춥니다. 시험이 끝나면 임시 폴더는 지웁니다.
"""

import atexit
import itertools
import os
import shutil
import sys
import tempfile

WEB_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if "app" in sys.modules or "aistudy.config" in sys.modules:
    # 이미 다른 자료 폴더로 앱을 불러왔다면 그 폴더에 쓰게 된다 — 위험하다
    raise RuntimeError("helper 를 앱보다 먼저 불러와야 합니다")

DATA_DIR = tempfile.mkdtemp(prefix="aistudy-test-")
os.environ["AISTUDY_DATA_DIR"] = DATA_DIR
os.environ["AISTUDY_NO_BROWSER"] = "1"
atexit.register(shutil.rmtree, DATA_DIR, ignore_errors=True)
sys.path.insert(0, WEB_DIR)

import app  # noqa: E402
from aistudy import config  # noqa: E402

if os.path.abspath(config.DATA_DIR) != os.path.abspath(DATA_DIR):
    raise RuntimeError(f"시험이 실제 자료 폴더({config.DATA_DIR})를 쓰려고 해서 멈췄습니다")

flask_app = app.app

# 결제 시험을 위해 가짜 입금 계좌를 정해 둔다 (임시 폴더에만 저장된다)
from aistudy.data.bank import save_bank  # noqa: E402
save_bank("시험은행", "000-0000-0000", "시험")

PC = {"REMOTE_ADDR": "127.0.0.1"}          # 서버 PC 에서 온 요청
PHONE = {"REMOTE_ADDR": "192.168.0.10"}    # 같은 와이파이의 폰
PASSWORD = "abcd1234"
OWNER = next(iter(config.SERVER_OWNERS))   # 서버장 아이디 (config.py)

_numbers = itertools.count(1)


def new_name(prefix="user"):
    """시험마다 겹치지 않는 아이디."""
    return f"{prefix}{next(_numbers)}"


def client():
    return flask_app.test_client()


def signup(username=None, ip=PHONE, level="middle", birth="2010-05-06"):
    """새 계정을 만들고 로그인된 (클라이언트, 아이디, 응답) 을 돌려준다."""
    username = username or new_name()
    c = client()
    r = c.post("/api/signup", environ_base=ip, json={
        "username": username, "password": PASSWORD, "password2": PASSWORD,
        "name": username, "birth": birth, "level": level,
        "grade": 1})
    return c, username, r


def login(username, password=PASSWORD, ip=PHONE, pin=None):
    c = client()
    body = {"username": username, "password": password}
    if pin is not None:
        body["pin"] = pin
    return c, c.post("/api/login", environ_base=ip, json=body)


OWNER_PIN = "908172"


def owner_client():
    """서버 PC 에서 로그인한 서버장. 처음 부르면 계정을 만들고 PIN 을 바꿔 둔다."""
    from aistudy.stores import users
    if not users.exists(OWNER):
        c, _, _ = signup(OWNER, ip=PC, level="high")
        c.put("/api/pin", environ_base=PC, json={
            "current_pin": "123456", "pin": OWNER_PIN, "pin2": OWNER_PIN})
    c, r = login(OWNER, ip=PC, pin=OWNER_PIN)
    assert r.status_code == 200, r.get_json()
    return c
