# -*- coding: utf-8 -*-
"""공개 문제집 API — 올리기·목록·가져가기·내리기"""

from flask import jsonify

from aistudy.config import LEVEL_NAMES
from aistudy.data.quiz import ETC_NAME
from aistudy.server import app, json_body, login_required, text_field
from aistudy.stores import books, quiz, stats, subjects, users


# --- 공개 문제집 API --------------------------------------------------------
#
# 내 과목의 문제를 '문제집'으로 올리면, 앱을 쓰는 모든 사람이 목록에서 보고
# 자기 문제로 가져가 풀 수 있습니다. 가져간 문제는 복사본이라 서로 영향이
# 없습니다. 목록에는 실명이 아니라 아이디만 보입니다.
# 올린 사람은 언제든 내릴 수 있고, 관리자·서버장은 어떤 문제집이든 내릴 수
# 있습니다 (알맞지 않은 내용을 치우려고).


def book_summary(book, viewer):
    """목록에 보여 줄 한 권. 문제 내용은 담지 않는다 (가져갈 때만 쓴다)."""
    takers = book.get("takers") or []
    return {
        "id": book["id"],
        "title": book.get("title"),
        "owner": book.get("owner"),
        "subject_name": book.get("subject_name"),
        "school": (f"{LEVEL_NAMES[book['level']]} {book.get('grade')}학년"
                   if book.get("level") in LEVEL_NAMES and book.get("grade")
                   else None),
        "count": len(book.get("items") or []),
        "taken": len(takers),
        "taken_by_me": viewer in takers,
        "mine": book.get("owner") == viewer,
        "created_at": book.get("created_at"),
        "verified": books.verify(book),     # 올릴 때와 내용이 같은지
    }


def book_detail(book, viewer):
    """미리 보기 — 요약에 문제 목록까지 담는다."""
    return {**book_summary(book, viewer),
            "items": [{"question": i.get("question"), "answer": i.get("answer"),
                       "note": i.get("note")} for i in book.get("items") or []]}


def books_payload(user):
    return {
        "items": [book_summary(b, user) for b in books.all()],
        "can_remove_any": users.is_admin(user),
        "max_questions": books.MAX_QUESTIONS,
    }


@app.get("/api/books")
@login_required
def get_books(user):
    return jsonify(books_payload(user))


@app.post("/api/books")
@login_required
def post_book(user):
    """내 과목의 문제를 문제집으로 올린다 (모든 학생이 할 수 있다)."""
    body = json_body()
    subject_id = body.get("subject")
    here = subjects.find(user, subject_id) if isinstance(subject_id, str) else None
    if not here:
        return jsonify({"error": "과목을 골라 주세요"}), 400
    items = [i for i in quiz.all(user) if i.get("subject") == subject_id]
    row = users.get(user) or {}
    try:
        book = books.add(user, text_field(body, "title"), here["name"], items,
                         row.get("level"), row.get("grade"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    data = books_payload(user)
    data["book"] = book_detail(book, user)   # 올라간 문제를 화면에서 다시 확인한다
    return jsonify(data), 201


@app.get("/api/books/<book_id>")
@login_required
def get_book(user, book_id):
    """문제집 미리 보기 (가져가기 전에, 또는 올린 뒤에 내용을 확인한다)."""
    book = books.find(book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    return jsonify(book_detail(book, user))


@app.post("/api/books/<book_id>/take")
@login_required
def post_book_take(user, book_id):
    """문제집을 내 과목으로 가져온다. 이미 있는 문제는 건너뛴다.

    과목을 고르지 않으면 같은 이름의 내 과목에, 없으면 '기타'에 넣는다.
    """
    book = books.find(book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    if book.get("owner") == user:
        return jsonify({"error": "내가 올린 문제집이에요"}), 400
    if not books.verify(book):
        return jsonify({"error": "이 문제집은 내용이 올릴 때와 달라졌어요(손상). "
                                 "올린 사람에게 다시 올려 달라고 해 주세요"}), 409

    body = json_body()
    mine = subjects.all(user, (users.get(user) or {}).get("level"))
    target = None
    if isinstance(body.get("subject"), str) and body["subject"]:
        target = subjects.find(user, body["subject"])
        if not target:
            return jsonify({"error": "없는 과목입니다"}), 400
    if target is None:
        target = (next((s for s in mine if s["name"] == book.get("subject_name")), None)
                  or next((s for s in mine if s["name"] == ETC_NAME), None))
    if target is None:
        try:
            target = subjects.add(user, ETC_NAME)
        except ValueError as err:
            return jsonify({"error": str(err)}), 400

    row = users.get(user) or {}
    items = book.get("items") or []
    added, dup, full = quiz.add_many(user, target["id"], items,
                                     row.get("level"), row.get("grade"))

    # 넣은 뒤 내 문제를 다시 읽어, 문제집의 문제가 빠짐없이 들어갔는지 본다.
    # 자리가 모자라 못 넣은 것(full)만큼만 빠져 있어야 정상이다.
    have = {(i.get("question"), i.get("answer")) for i in quiz.all(user)}
    cut = quiz.MAX_LEN
    missing = sum(1 for i in items
                  if ((i.get("question") or "")[:cut], (i.get("answer") or "")[:cut])
                  not in have)
    if missing != full:
        return jsonify({"error": "가져오는 중에 문제가 생겼어요. 다시 가져와 "
                                 "주세요"}), 409
    if added:
        books.mark_taken(book_id, user)
        stats.add(user, made=added)
    if not added and full:
        return jsonify({"error": "문제가 너무 많아 더 넣을 수 없어요. "
                                 "안 쓰는 문제를 지워 주세요"}), 400

    data = books_payload(user)
    data.update(added=added, duplicate=dup, no_room=full, verified=True,
                subject={"id": target["id"], "name": target["name"]})
    return jsonify(data)


@app.delete("/api/books/<book_id>")
@login_required
def delete_book(user, book_id):
    """문제집 내리기. 올린 사람, 또는 관리자·서버장만 할 수 있다.

    이미 가져간 사람의 문제는 그대로 남는다 (복사본이라서).
    """
    book = books.find(book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    if book.get("owner") != user and not users.is_admin(user):
        return jsonify({"error": "올린 사람이나 관리자만 내릴 수 있어요"}), 403
    books.remove(book_id)
    return jsonify(books_payload(user))
