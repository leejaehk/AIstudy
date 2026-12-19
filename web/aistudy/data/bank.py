# -*- coding: utf-8 -*-
"""입금 계좌 — 학생이 회원비를 보낼 서버장의 계좌

결제사를 붙이기 전(수동 방식)에는 학생이 이 계좌로 입금하고, 관리자가 통장을
보고 '입금 확인'을 누릅니다. 서버장만, 서버 PC에서만 바꿀 수 있습니다 (다른
사람이 바꾸면 돈이 엉뚱한 곳으로 가니까). bank.json 은 GitHub에 올리지 않습니다.

    {"bank": "OO은행", "number": "123-456-789012", "holder": "홍길동",
     "changed_at": "..."}
"""

import datetime
import re

from aistudy.config import BANK_PATH
from aistudy.storage import load_json, save_json

NUMBER_RE = re.compile(r"^[0-9][0-9-]{4,28}[0-9]$")   # 숫자와 - 만, 6~30자


def load_bank():
    """정해 둔 계좌. 다 정해지지 않았으면 None."""
    row = load_json(BANK_PATH, {})
    if row.get("bank") and row.get("number") and row.get("holder"):
        return {"bank": row["bank"], "number": row["number"], "holder": row["holder"]}
    return None


def save_bank(bank, number, holder):
    """계좌를 검사해서 저장한다. 문제가 있으면 ValueError."""
    def text(value, limit):
        return value.strip()[:limit] if isinstance(value, str) else ""
    bank, holder = text(bank, 20), text(holder, 20)
    number = text(number, 40).replace(" ", "")
    if not bank:
        raise ValueError("은행 이름을 적어 주세요")
    if not NUMBER_RE.match(number):
        raise ValueError("계좌번호는 숫자와 - 만 써서 적어 주세요")
    if not holder:
        raise ValueError("예금주(받는 사람 이름)를 적어 주세요")
    save_json(BANK_PATH, {"bank": bank, "number": number, "holder": holder,
                          "changed_at": datetime.datetime.now().isoformat(timespec="seconds")})
    return load_bank()
