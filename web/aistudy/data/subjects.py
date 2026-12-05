# -*- coding: utf-8 -*-
"""과목 목록 (계정별)"""

import uuid

from aistudy.config import (
    DEFAULT_SUBJECTS,
    SUBJECTS_PATH,
    SUBJECT_COLORS,
    SUBJECT_LIMIT,
)
from aistudy.storage import UserFile, find_by_id


# --- 과목 (계정별) ----------------------------------------------------------

class Subjects(UserFile):
    """과목 목록을 계정마다 따로 저장.

    학교급에 맞는 기본 과목으로 시작하고, 이름·하루 한도를 바꾸거나 새 과목을
    추가할 수 있습니다. 고등학교 선택과목처럼 사람마다 다른 경우에 대비한 것.
    """

    MAX_ITEMS = 20
    MAX_NAME = 20
    PATH = SUBJECTS_PATH

    def _load(self, user):
        return self._items(user)

    def _save(self, user, items):
        self._put(user, {"items": items})

    def seed(self, user, level):
        """가입할 때 학교급에 맞는 기본 과목을 만들어 준다."""
        items = [{"id": key, "name": name, "limit": SUBJECT_LIMIT, "color": color}
                 for key, name, color in
                 DEFAULT_SUBJECTS.get(level, DEFAULT_SUBJECTS["middle"])]
        self._save(user, items)
        return items

    def all(self, user, level=None):
        items = self._load(user)
        if items is None:                  # 아직 없으면 기본 과목으로 시작
            items = self.seed(user, level)
        return items

    def find(self, user, subject_id):
        return find_by_id(self.all(user), subject_id)

    def add(self, user, name, limit=None):
        items = self.all(user)
        if len(items) >= self.MAX_ITEMS:
            raise ValueError("과목이 너무 많습니다")
        name = name.strip() if isinstance(name, str) else ""
        if not name:
            raise ValueError("과목 이름을 입력해 주세요")
        if any(i["name"] == name[:self.MAX_NAME] for i in items):
            raise ValueError("이미 있는 과목입니다")
        item = {
            "id": uuid.uuid4().hex[:8],
            "name": name[:self.MAX_NAME],
            "limit": valid_limit(limit),
            "color": SUBJECT_COLORS[len(items) % len(SUBJECT_COLORS)],
        }
        items.append(item)
        self._save(user, items)
        return item

    def update(self, user, subject_id, name=None, limit=None):
        items = self.all(user)
        for item in items:
            if item.get("id") != subject_id:
                continue
            if name is not None:
                name = name.strip() if isinstance(name, str) else ""
                if not name:
                    raise ValueError("과목 이름을 입력해 주세요")
                if any(i["name"] == name[:self.MAX_NAME]
                       and i["id"] != subject_id for i in items):
                    raise ValueError("이미 있는 과목입니다")
                item["name"] = name[:self.MAX_NAME]
            if limit is not None:
                item["limit"] = valid_limit(limit)
            self._save(user, items)
            return item
        return None

    def remove(self, user, subject_id):
        items = self.all(user)
        item = find_by_id(items, subject_id)
        if item is not None:
            items.remove(item)
            self._save(user, items)
        return item


def valid_limit(value):
    """하루 한도. 0 이면 '무제한'으로 본다."""
    if value in (None, ""):
        return SUBJECT_LIMIT
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError("하루 횟수는 숫자로 적어 주세요") from None
    if not 0 <= n <= 999:
        raise ValueError("하루 횟수는 0~999 사이로 적어 주세요")
    return n
