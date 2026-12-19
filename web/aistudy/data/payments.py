# -*- coding: utf-8 -*-
"""결제 주문 기록"""

import datetime
import uuid

from aistudy.config import PAYMENTS_PATH, PAYMENT_PROVIDER
from aistudy.storage import find_by_id, load_json, save_json


# --- 결제 (모든 사람의 주문을 한 파일에) ----------------------------------------------------------

class Payments:
    """결제 주문을 남긴다. 한 건은 이런 꼴입니다.

        {id, user, plan, days, price, status, provider, provider_key,
         created_at, paid_at, applied, auto}

    status 는 pending(기다리는 중) → paid(냈음) / canceled(그만둠) 로 갑니다.
    applied 는 회원 기간에 이미 반영했는지 — 두 번 반영되지 않게 막습니다.
    """

    # 끝난 주문(낸 것·그만둔 것)은 한 사람당 이만큼만 남긴다. 기다리는 주문은
    # 절대 지우지 않는다. 예전에는 서버 전체에서 200건만 남겨서, 누군가 주문을
    # 200번 넣으면 다른 사람의 기다리는 주문과 결제 기록이 지워졌다.
    KEEP_PER_USER = 50
    PENDING_MAX = 5     # 한 사람이 동시에 걸어 둘 수 있는 기다리는 주문 수

    def __init__(self, path=PAYMENTS_PATH):
        self.path = path

    def all(self, user=None):
        rows = load_json(self.path, {}).get("items")
        rows = rows if isinstance(rows, list) else []
        return [r for r in rows if r.get("user") == user] if user else rows

    def _save(self, rows):
        kept, finished = [], {}
        for row in rows:                        # 새것부터 들어 있다
            if row.get("status") != "pending":
                who = row.get("user")
                finished[who] = finished.get(who, 0) + 1
                if finished[who] > self.KEEP_PER_USER:
                    continue
            kept.append(row)
        save_json(self.path, {"items": kept})

    def find(self, order_id):
        return find_by_id(self.all(), order_id)

    def add(self, user, plan, auto=False, for_until=None):
        if len(self.pending(user)) >= self.PENDING_MAX:
            raise ValueError("기다리는 주문이 너무 많아요. 지난 주문을 먼저 "
                             "그만두거나 입금을 마쳐 주세요")
        order_id = "od" + uuid.uuid4().hex[:10]
        row = {
            "id": order_id,
            # 입금할 때 입금자명에 적는 짧은 주문번호 (관리자가 통장에서 찾기 쉽게)
            "code": order_id[-6:].upper(),
            "user": user,
            "plan": plan["key"],
            "name": plan["name"],
            "days": plan["days"],
            "price": plan["price"],
            "status": "pending",
            "provider": PAYMENT_PROVIDER,
            "provider_key": None,   # 결제사가 주는 번호 (결제사를 붙이면 채워짐)
            "auto": bool(auto),     # 자동 갱신으로 만들어진 주문인지
            "for_until": for_until,  # 자동 갱신: 어느 기간 끝을 이으려고 만들었는지
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "paid_at": None,
            "applied": False,
        }
        rows = self.all()
        rows.insert(0, row)
        self._save(rows)
        return row

    def update(self, order_id, **fields):
        rows = self.all()
        row = find_by_id(rows, order_id)
        if row is not None:
            row.update(fields)
            self._save(rows)
        return row

    def pending(self, user=None):
        return [r for r in self.all(user) if r.get("status") == "pending"]
