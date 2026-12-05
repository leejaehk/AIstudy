# -*- coding: utf-8 -*-
"""공개 문제집 — 내가 만든 문제를 올려 두면 다른 학생이 가져가 풀 수 있다"""

import datetime
import uuid

from aistudy.config import BOOKS_PATH
from aistudy.storage import find_by_id, load_json, save_json


class Books:
    """공개 문제집을 한 파일에 모아 둔다. 한 권은 이런 꼴입니다.

        {id, owner, title, subject_name, level, grade, items, takers,
         created_at}

    items 는 올릴 때의 문제를 복사해 둔 것입니다 ([{question, answer, note}]).
    누가 몇 번 풀었는지 같은 개인 기록은 담지 않습니다. 올린 뒤에 내 문제를
    고쳐도 문제집은 바뀌지 않습니다 (다시 올리면 됩니다).
    takers 는 가져간 아이디들 — 한 사람이 여러 번 가져가도 한 번만 셉니다.
    """

    MAX_TITLE = 40
    MAX_QUESTIONS = 100     # 한 권에 담을 수 있는 문제 수
    MAX_PER_USER = 20       # 한 사람이 올릴 수 있는 문제집 수
    MAX_BOOKS = 1000        # 서버 전체 문제집 수

    def __init__(self, path=BOOKS_PATH):
        self.path = path

    def all(self):
        rows = load_json(self.path, {}).get("items")
        return rows if isinstance(rows, list) else []

    def _save(self, rows):
        save_json(self.path, {"items": rows})

    def find(self, book_id):
        return find_by_id(self.all(), book_id)

    def of(self, user):
        return [b for b in self.all() if b.get("owner") == user]

    def add(self, user, title, subject_name, items, level=None, grade=None):
        title = title.strip()[:self.MAX_TITLE] if isinstance(title, str) else ""
        if not title:
            raise ValueError("문제집 이름을 적어 주세요")
        items = [{"question": i.get("question"), "answer": i.get("answer"),
                  "note": i.get("note")} for i in items
                 if i.get("question") and i.get("answer")]
        if not items:
            raise ValueError("올릴 문제가 없어요. 먼저 문제를 추가해 주세요")
        if len(items) > self.MAX_QUESTIONS:
            raise ValueError(f"한 문제집에는 {self.MAX_QUESTIONS}문제까지 "
                             f"올릴 수 있어요")
        rows = self.all()
        if sum(1 for b in rows if b.get("owner") == user) >= self.MAX_PER_USER:
            raise ValueError(f"문제집은 한 사람당 {self.MAX_PER_USER}개까지 "
                             f"올릴 수 있어요. 안 쓰는 것을 내려 주세요")
        if len(rows) >= self.MAX_BOOKS:
            raise ValueError("문제집이 너무 많아요. 관리자에게 알려 주세요")
        book = {
            "id": uuid.uuid4().hex[:8],
            "owner": user,
            "title": title,
            "subject_name": subject_name,
            "level": level,
            "grade": grade,
            "items": items,
            "takers": [],
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        rows.insert(0, book)          # 새것이 위로
        self._save(rows)
        return book

    def remove(self, book_id):
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None:
            return None
        rows.remove(book)
        self._save(rows)
        return book

    def remove_owner(self, user):
        """계정을 지울 때 그 사람이 올린 문제집도 함께 지운다."""
        rows = self.all()
        kept = [b for b in rows if b.get("owner") != user]
        if len(kept) != len(rows):
            self._save(kept)
        return len(rows) - len(kept)

    def mark_taken(self, book_id, user):
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None or user in (book.get("takers") or []):
            return
        book["takers"] = (book.get("takers") or []) + [user]
        self._save(rows)
