# -*- coding: utf-8 -*-
"""결제 주문 기록"""

import datetime
import uuid

from aistudy.config import PAYMENTS_PATH, PAYMENT_PROVIDER
from aistudy.storage import find_by_id, load_json, save_json


# --- 결제 (계정별) ----------------------------------------------------------

class Payments:
    """결제 주문을 남긴다. 한 건은 이런 꼴입니다.

        {id, user, plan, days, price, status, provider, provider_key,
         created_at, paid_at, applied, auto}

    status 는 pending(기다리는 중) → paid(냈음) / canceled(그만둠) 로 갑니다.
    applied 는 회원 기간에 이미 반영했는지 — 두 번 반영되지 않게 막습니다.
    """

    KEEP = 200

    def __init__(self, path=PAYMENTS_PATH):
        self.path = path

    def all(self, user=None):
        rows = load_json(self.path, {}).get("items")
        rows = rows if isinstance(rows, list) else []
        return [r for r in rows if r.get("user") == user] if user else rows

    def _save(self, rows):
        save_json(self.path, {"items": rows[:self.KEEP]})

    def find(self, order_id):
        return find_by_id(self.all(), order_id)

    def add(self, user, plan, auto=False):
        row = {
            "id": "od" + uuid.uuid4().hex[:10],
            "user": user,
            "plan": plan["key"],
            "name": plan["name"],
            "days": plan["days"],
            "price": plan["price"],
            "status": "pending",
            "provider": PAYMENT_PROVIDER,
            "provider_key": None,   # 결제사가 주는 번호 (결제사를 붙이면 채워짐)
            "auto": bool(auto),     # 자동 갱신으로 만들어진 주문인지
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
