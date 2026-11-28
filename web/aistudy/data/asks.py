# -*- coding: utf-8 -*-
"""AI에게 보낸 질문 (계정별)"""

import datetime
import uuid

from aistudy.config import ASKS_PATH
from aistudy.storage import UserFile, find_by_id


# --- AI에게 보낸 질문 (계정별) -----------------------------------------------

class Asks(UserFile):
    """보낸 질문을 계정마다 저장. 나중에 AI를 붙이면 answer 를 채워 넣습니다."""

    MAX_LEN = 500
    KEEP = 100      # 최근 몇 개까지 보관할지
    PATH = ASKS_PATH

    def all(self, user):
        return self._items(user) or []

    def add(self, user, text):
        items = self.all(user)
        item = {
            "id": uuid.uuid4().hex[:8],
            "text": text[:self.MAX_LEN],
            "answer": None,   # AI를 붙이면 여기에 답이 들어갑니다
            "asked_at": datetime.datetime.now().isoformat(timespec="minutes"),
        }
        items.insert(0, item)          # 최근 질문이 위로
        self._put(user, {"items": items[:self.KEEP]})
        return item

    def remove(self, user, item_id):
        items = self.all(user)
        item = find_by_id(items, item_id)
        if item is None:
            return False
        items.remove(item)
        self._put(user, {"items": items})
        return True
