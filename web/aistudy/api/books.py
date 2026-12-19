# -*- coding: utf-8 -*-
"""공개 문제집 API — 올리기·찾기·가져가기·새 문제로 바꾸기·신고·내리기"""

from flask import jsonify, request

from aistudy.config import LEVEL_NAMES, LEVELS
from aistudy.data.quiz import ETC_NAME
from aistudy.server import app, json_body, login_required, text_field
from aistudy.stores import books, quiz, stats, subjects, users


# --- 공개 문제집 API --------------------------------------------------------
#
# 내 과목의 문제를 '문제집'으로 올리면, 앱을 쓰는 모든 사람이 목록에서 보고
# 자기 문제로 가져가 풀 수 있습니다. 가져간 문제는 복사본이라 서로 영향이
# 없습니다. 목록에는 실명이 아니라 아이디만 보입니다.
#
# 알맞지 않은 문제집은 누구나 신고할 수 있습니다. 서로 다른 사람
# HIDE_AFTER_REPORTS 명이 신고하면 목록에서 숨기고, 관리자·서버장이 확인해
# 내리거나(삭제) 다시 보이게(신고 지우기) 합니다.
# 올린 사람은 언제든 내리거나 '새 문제로 바꾸기'를 할 수 있습니다.

PAGE_SIZE = 20       # 한 번에 보여 줄 문제집 수 ('더 보기'로 이어서)
SORTS = {"new", "popular"}
VIEWS = {"all", "mine", "teacher", "reported"}


def can_manage(user, book):
    """내리기·신고 보기를 할 수 있는지 — 올린 사람, 또는 관리자·서버장."""
    return book.get("owner") == user or users.is_admin(user)


def visible_to(user, book):
    """목록·미리 보기·가져가기에 보이는지. 신고로 숨긴 것은 올린 사람과
    관리자에게만 보인다."""
    return not books.is_hidden(book) or can_manage(user, book)


def teacher_ids():
    """선생님(관리자·서버장) 아이디들. 이분들이 올린 문제집에 '선생님' 표시를 단다."""
    return {name for name, row in users.all().items()
            if users.is_owner(name) or row.get("admin")}


def book_summary(book, viewer, teachers=None):
    """목록에 보여 줄 한 권. 문제 내용은 담지 않는다 (미리 보기에서만)."""
    if teachers is None:
        teachers = teacher_ids()
    takers = book.get("takers") or []
    reports = book.get("reports") or []
    data = {
        "id": book["id"],
        "title": book.get("title"),
        "owner": book.get("owner"),
        "subject_name": book.get("subject_name"),
        "level": book.get("level"),
        "school": (f"{LEVEL_NAMES[book['level']]} {book.get('grade')}학년"
                   if book.get("level") in LEVEL_NAMES and book.get("grade")
                   else None),
        "count": len(book.get("items") or []),
        "taken": len(takers),
        "taken_by_me": viewer in takers,
        "mine": book.get("owner") == viewer,
        "created_at": book.get("created_at"),
        "updated_at": book.get("updated_at"),
        "verified": books.verify(book),     # 올릴 때와 내용이 같은지
        "reported_by_me": any(r.get("user") == viewer for r in reports),
        "hidden": books.is_hidden(book),
        "can_manage": can_manage(viewer, book),
        "by_teacher": book.get("owner") in teachers,   # 선생님이 올린 것
    }
    if can_manage(viewer, book):
        # 신고 수와 까닭은 올린 사람과 관리자에게만 (신고한 사람 아이디는 빼고)
        data["reports"] = len(reports)
        data["report_reasons"] = [r.get("reason") for r in reports if r.get("reason")]
    return data


def book_detail(book, viewer):
    """미리 보기 — 요약에 문제 목록까지 담는다."""
    return {**book_summary(book, viewer),
            "items": [{"question": i.get("question"), "answer": i.get("answer"),
                       "note": i.get("note")} for i in book.get("items") or []]}


def find_visible(user, book_id):
    """보이는 문제집이면 돌려주고, 없거나 숨겨졌으면 None."""
    book = books.find(book_id)
    return book if book and visible_to(user, book) else None


@app.get("/api/books")
@login_required
def get_books(user):
    """문제집 찾기.

        q        이름·과목·올린 아이디에 들어간 낱말 (띄어쓰기·대소문자 무시)
        level    학교급 (elementary / middle / high)
        subject  과목 이름
        sort     new (최신순, 기본) / popular (많이 가져간 순)
        view     all (기본) / mine (내 문제집) / teacher (선생님 문제집)
                 / reported (신고된 것 — 관리자만)
        owner    이 아이디가 올린 것만 (목록에서 @아이디를 눌렀을 때)
        offset   몇 번째부터 (더 보기)
    """
    args = request.args
    word = "".join((args.get("q") or "").split()).lower()[:40]
    level = args.get("level") or ""
    subject_name = (args.get("subject") or "").strip()
    owner = (args.get("owner") or "").strip()
    sort = args.get("sort") if args.get("sort") in SORTS else "new"
    view = args.get("view") if args.get("view") in VIEWS else "all"
    if view == "reported" and not users.is_admin(user):
        return jsonify({"error": "관리자만 볼 수 있어요"}), 403
    try:
        offset = max(0, int(args.get("offset") or 0))
    except ValueError:
        offset = 0

    teachers = teacher_ids()
    rows = [b for b in books.all() if visible_to(user, b)]
    if view == "mine":
        rows = [b for b in rows if b.get("owner") == user]
    elif view == "teacher":
        rows = [b for b in rows if b.get("owner") in teachers
                and not books.is_hidden(b)]
    elif view == "reported":
        rows = [b for b in rows if b.get("reports")]
    else:
        # 모두 보기: 숨긴 것은 올린 사람 자신에게만 (자기 것이 왜 안 보이는지 알게)
        rows = [b for b in rows if not books.is_hidden(b) or b.get("owner") == user]
    subject_choices = sorted({b.get("subject_name") for b in rows if b.get("subject_name")})

    if word:
        def hay(b):
            return "".join(f"{b.get('title')}{b.get('subject_name')}{b.get('owner')}"
                           .split()).lower()
        rows = [b for b in rows if word in hay(b)]
    if owner:
        rows = [b for b in rows if b.get("owner") == owner]
    if level in LEVEL_NAMES:
        rows = [b for b in rows if b.get("level") == level]
    if subject_name:
        rows = [b for b in rows if b.get("subject_name") == subject_name]
    if sort == "popular":
        rows = sorted(rows, key=lambda b: -len(b.get("takers") or []))
    elif view == "reported":
        rows = sorted(rows, key=lambda b: -len(b.get("reports") or []))
    # 'new' 는 저장된 순서 그대로 (새것이 앞에 들어 있다)

    page = rows[offset:offset + PAGE_SIZE]
    return jsonify({
        "items": [book_summary(b, user, teachers) for b in page],
        "owner": owner or None,
        "total": len(rows),
        "offset": offset,
        "has_more": offset + PAGE_SIZE < len(rows),
        "subjects": subject_choices,
        "levels": [{"key": lv["key"], "name": lv["name"]} for lv in LEVELS],
        "is_admin": users.is_admin(user),
        "max_questions": books.MAX_QUESTIONS,
        "hide_after": books.HIDE_AFTER_REPORTS,
    })


def picked_items(user, ids):
    """내 문제 중에서 고른 것들 (고른 순서대로). 없어진 문제는 빠진다."""
    mine = {i["id"]: i for i in quiz.all(user)}
    return [mine[i] for i in ids if i in mine]


def subject_label(user, items):
    """문제들의 과목 이름. 한 과목이면 그 이름, 섞여 있으면 '여러 과목'."""
    ids = {i.get("subject") for i in items}
    if len(ids) != 1:
        return "여러 과목"
    found = subjects.find(user, ids.pop())
    return found["name"] if found else "여러 과목"


@app.post("/api/books")
@login_required
def post_book(user):
    """내 문제를 문제집으로 올린다 (모든 학생이 할 수 있다).

        subject  과목에서 올릴 때 — 그 과목의 문제 전부 (문제 풀기 화면)
        items    문제 기록에서 올릴 때 — 지금 보고 있는 목록의 문제 아이디들
    """
    body = json_body()
    row = users.get(user) or {}
    ids = body.get("items")
    if ids is not None:
        if (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)
                or len(ids) > books.MAX_QUESTIONS):
            return jsonify({"error": f"문제는 {books.MAX_QUESTIONS}개까지 골라 "
                                     f"올릴 수 있어요"}), 400
        ids = list(dict.fromkeys(ids))             # 같은 것을 두 번 보내도 한 번만
        items = picked_items(user, ids)
        subject_name, subject_id, item_ids = subject_label(user, items), None, ids
    else:
        subject_id = body.get("subject")
        here = subjects.find(user, subject_id) if isinstance(subject_id, str) else None
        if not here:
            return jsonify({"error": "과목을 골라 주세요"}), 400
        items = [i for i in quiz.all(user) if i.get("subject") == subject_id]
        subject_name, item_ids = here["name"], None
    try:
        book = books.add(user, text_field(body, "title"), subject_name, items,
                         row.get("level"), row.get("grade"), subject_id, item_ids)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    # 올라간 문제를 화면에서 다시 확인한다
    return jsonify({"book": book_detail(book, user)}), 201


@app.get("/api/books/<book_id>")
@login_required
def get_book(user, book_id):
    """문제집 미리 보기 (가져가기 전에, 또는 올린 뒤에 내용을 확인한다)."""
    book = find_visible(user, book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    return jsonify(book_detail(book, user))


@app.post("/api/books/<book_id>/take")
@login_required
def post_book_take(user, book_id):
    """문제집을 내 과목으로 가져온다. 이미 있는 문제는 건너뛴다.

    과목을 고르지 않으면 같은 이름의 내 과목에, 없으면 '기타'에 넣는다.
    """
    book = find_visible(user, book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    if book.get("owner") == user:
        return jsonify({"error": "내가 올린 문제집이에요"}), 400
    if books.is_hidden(book):
        return jsonify({"error": "신고가 쌓여 관리자가 확인하고 있는 문제집이에요"}), 403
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

    return jsonify({"added": added, "duplicate": dup, "no_room": full,
                    "verified": True,
                    "subject": {"id": target["id"], "name": target["name"]},
                    "book": book_summary(books.find(book_id) or book, user)})


@app.post("/api/books/<book_id>/refresh")
@login_required
def post_book_refresh(user, book_id):
    """올린 사람이 문제를 지금 내 과목의 문제로 바꾼다.

    가져간 사람 수와 신고는 그대로 남는다. 이미 가져간 사람의 문제는
    바뀌지 않는다 (복사본이라서). 올릴 때처럼 저장 뒤 다시 읽어 확인한다.
    """
    book = books.find(book_id)
    if not book or book.get("owner") != user:
        return jsonify({"error": "내가 올린 문제집만 바꿀 수 있어요"}), 404
    if book.get("item_ids"):
        # 문제 기록에서 골라 올린 것: 그때 고른 문제들의 지금 내용으로 바꾼다
        items = picked_items(user, book["item_ids"])
        if not items:
            return jsonify({"error": "올렸던 문제가 모두 지워졌어요. 새로 올려 주세요"}), 400
        try:
            book = books.replace_items(book_id, items)
        except ValueError as err:
            return jsonify({"error": str(err)}), 400
        return jsonify({"book": book_detail(book, user)})
    mine = subjects.all(user, (users.get(user) or {}).get("level"))
    here = (next((s for s in mine if s["id"] == book.get("subject_id")), None)
            or next((s for s in mine if s["name"] == book.get("subject_name")), None))
    if not here:
        return jsonify({"error": "올렸던 과목이 없어졌어요. 새로 올려 주세요"}), 400
    items = [i for i in quiz.all(user) if i.get("subject") == here["id"]]
    try:
        book = books.replace_items(book_id, items)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"book": book_detail(book, user)})


@app.post("/api/books/<book_id>/report")
@login_required
def post_book_report(user, book_id):
    """알맞지 않은 문제집을 신고한다. 한 사람당 한 번, 내 것은 못 한다."""
    book = find_visible(user, book_id)
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    if book.get("owner") == user:
        return jsonify({"error": "내가 올린 문제집은 신고할 수 없어요"}), 400
    added = books.report(book_id, user, json_body().get("reason"))
    if added is False:
        return jsonify({"error": "이미 신고했어요"}), 400
    book = books.find(book_id)
    return jsonify({"ok": True, "hidden": books.is_hidden(book),
                    "book": book_summary(book, user)})


@app.post("/api/books/<book_id>/clear-reports")
@login_required
def post_book_clear_reports(user, book_id):
    """관리자·서버장이 확인했는데 괜찮을 때 신고를 지운다 (다시 보이게 된다)."""
    if not users.is_admin(user):
        return jsonify({"error": "관리자만 할 수 있어요"}), 403
    book = books.clear_reports(book_id)
    if book is None:
        return jsonify({"error": "없는 문제집입니다"}), 404
    return jsonify({"ok": True, "book": book_summary(book, user)})


@app.delete("/api/books/<book_id>")
@login_required
def delete_book(user, book_id):
    """문제집 내리기. 올린 사람, 또는 관리자·서버장만 할 수 있다.

    이미 가져간 사람의 문제는 그대로 남는다 (복사본이라서).
    """
    book = find_visible(user, book_id)    # 숨긴 문제집이 있다는 것도 드러내지 않게
    if not book:
        return jsonify({"error": "없는 문제집입니다"}), 404
    if not can_manage(user, book):
        return jsonify({"error": "올린 사람이나 관리자만 내릴 수 있어요"}), 403
    books.remove(book_id)
    return jsonify({"ok": True})
