# -*- coding: utf-8 -*-
"""공개 문제집 — 내가 만든 문제를 올려 두면 다른 학생이 가져가 풀 수 있다"""

import datetime
import hashlib
import json
import uuid

from aistudy.config import BOOKS_PATH
from aistudy.storage import find_by_id, load_json, save_json


def checksum(items):
    """문제 내용의 지문. 한 글자라도 달라지면 값이 바뀐다."""
    text = json.dumps(items, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Books:
    """공개 문제집을 한 파일에 모아 둔다. 한 권은 이런 꼴입니다.

        {id, owner, title, subject_name, level, grade, items, takers,
         created_at}

    items 는 올릴 때의 문제를 복사해 둔 것입니다 ([{question, answer, note}]).
    누가 몇 번 풀었는지 같은 개인 기록은 담지 않습니다. 올린 뒤에 내 문제를
    고쳐도 문제집은 바뀌지 않습니다 (다시 올리면 됩니다).
    takers 는 가져간 아이디들 — 한 사람이 여러 번 가져가도 한 번만 셉니다.
    checksum 은 올릴 때 문제 내용의 지문입니다. 저장 중에 내용이 깨졌는지,
    나중에 파일이 망가졌는지 가져가기 전에 이것으로 확인합니다.
    subject_id 는 어느 과목에서 올렸는지 — '새 문제로 바꾸기' 때 씁니다.
    reports 는 신고 [{user, reason, at}]. 한 사람당 한 번만 셉니다.
    """

    MAX_TITLE = 40
    MAX_QUESTIONS = 100     # 한 권에 담을 수 있는 문제 수
    MAX_PER_USER = 20       # 한 사람이 올릴 수 있는 문제집 수
    MAX_BOOKS = 1000        # 서버 전체 문제집 수
    HIDE_AFTER_REPORTS = 3  # 이만큼 다른 사람이 신고하면 목록에서 숨긴다
    MAX_REASON = 100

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

    def _clean_items(self, items):
        """내 문제에서 올릴 내용만 뽑는다. 문제가 없거나 너무 많으면 ValueError."""
        items = [{"question": i.get("question"), "answer": i.get("answer"),
                  "note": i.get("note")} for i in items
                 if i.get("question") and i.get("answer")]
        if not items:
            raise ValueError("올릴 문제가 없어요. 먼저 문제를 추가해 주세요")
        if len(items) > self.MAX_QUESTIONS:
            raise ValueError(f"한 문제집에는 {self.MAX_QUESTIONS}문제까지 "
                             f"올릴 수 있어요")
        return items

    def add(self, user, title, subject_name, items, level=None, grade=None,
            subject_id=None, item_ids=None):
        title = title.strip()[:self.MAX_TITLE] if isinstance(title, str) else ""
        if not title:
            raise ValueError("문제집 이름을 적어 주세요")
        items = self._clean_items(items)
        rows = self.all()
        same = next((b for b in rows if b.get("owner") == user
                     and b.get("checksum") == checksum(items)), None)
        if same:
            raise ValueError(f"같은 문제가 이미 '{same.get('title')}' 문제집으로 "
                             f"올라가 있어요")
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
            "subject_id": subject_id,
            "item_ids": item_ids,   # 문제 기록에서 골라 올렸으면 그 문제들 ('새 문제로 바꾸기'에 씀)
            "level": level,
            "grade": grade,
            "items": items,
            "takers": [],
            "reports": [],
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "updated_at": None,
            "checksum": checksum(items),
        }
        rows.insert(0, book)          # 새것이 위로
        self._save(rows)

        # 저장한 뒤 파일에서 다시 읽어 원본과 하나하나 비교한다. 다르면 올린
        # 것을 거두고 알린다 (반쯤 깨진 문제집이 남지 않게).
        saved = self.find(book["id"])
        if saved is None or saved.get("items") != items or not self.verify(saved):
            self.remove(book["id"])
            raise ValueError("올리는 중에 문제가 생겨서 취소했어요. 다시 올려 주세요")
        return saved

    @staticmethod
    def verify(book):
        """문제집 내용이 올릴 때와 같은지 (지문 비교)."""
        if not book.get("checksum"):
            return False
        return checksum(book.get("items") or []) == book["checksum"]

    def remove(self, book_id):
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None:
            return None
        rows.remove(book)
        self._save(rows)
        return book

    def replace_items(self, book_id, items):
        """올린 사람이 문제를 새로 바꾼다 (가져간 수·신고는 그대로).

        올릴 때처럼 저장한 뒤 다시 읽어 확인하고, 다르면 원래대로 돌린다.
        """
        items = self._clean_items(items)
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None:
            return None
        if book.get("checksum") == checksum(items):
            raise ValueError("문제가 바뀐 것이 없어요")
        # 올리기처럼, 같은 사람의 다른 문제집과 똑같아지면 막는다
        same = next((b for b in rows if b.get("id") != book_id
                     and b.get("owner") == book.get("owner")
                     and b.get("checksum") == checksum(items)), None)
        if same:
            raise ValueError(f"바꾼 문제가 '{same.get('title')}' 문제집과 똑같아요")
        old = {k: book.get(k) for k in ("items", "checksum", "updated_at")}
        book["items"] = items
        book["checksum"] = checksum(items)
        book["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        self._save(rows)

        saved = self.find(book_id)
        if saved is None or saved.get("items") != items or not self.verify(saved):
            rows = self.all()
            back = find_by_id(rows, book_id)
            if back is not None:
                back.update(old)
                self._save(rows)
            raise ValueError("바꾸는 중에 문제가 생겨서 원래대로 두었어요. 다시 해 주세요")
        return saved

    def report(self, book_id, user, reason):
        """신고. 한 사람당 한 번만 센다. 새로 신고했으면 True."""
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None:
            return None
        reports = book.get("reports") or []
        if any(r.get("user") == user for r in reports):
            return False
        reason = reason.strip()[:self.MAX_REASON] if isinstance(reason, str) else ""
        reports.append({"user": user, "reason": reason or None,
                        "at": datetime.datetime.now().isoformat(timespec="seconds")})
        book["reports"] = reports
        self._save(rows)
        return True

    def clear_reports(self, book_id):
        """관리자가 확인했는데 괜찮을 때 신고를 지운다 (다시 보이게 된다)."""
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None:
            return None
        book["reports"] = []
        self._save(rows)
        return book

    def is_hidden(self, book):
        """신고가 쌓여 목록에서 숨긴 문제집인지."""
        return len(book.get("reports") or []) >= self.HIDE_AFTER_REPORTS

    def remove_owner(self, user):
        """계정을 지울 때: 그 사람이 올린 문제집을 내리고, 다른 문제집의
        '가져간 사람'·'신고한 사람' 기록에서도 그 아이디를 지운다."""
        rows = self.all()
        kept = [b for b in rows if b.get("owner") != user]
        removed = len(rows) - len(kept)
        touched = False
        for book in kept:
            if user in (book.get("takers") or []):
                book["takers"] = [t for t in book["takers"] if t != user]
                touched = True
            if any(r.get("user") == user for r in book.get("reports") or []):
                book["reports"] = [r for r in book["reports"] if r.get("user") != user]
                touched = True
        if removed or touched:
            self._save(kept)
        return removed

    def mark_taken(self, book_id, user):
        rows = self.all()
        book = find_by_id(rows, book_id)
        if book is None or user in (book.get("takers") or []):
            return
        book["takers"] = (book.get("takers") or []) + [user]
        self._save(rows)
