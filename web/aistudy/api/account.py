# -*- coding: utf-8 -*-
"""계정 API — 가입·로그인·아이디 찾기·비밀번호·계정 설정"""

import time

from flask import jsonify, request, session

from aistudy.config import (
    ADMIN_USERS,
    ASKS_PATH,
    DARK_MODES,
    DEFAULT_DARK,
    DEFAULT_THEME,
    LEVELS,
    PAYMENTS_PATH,
    PLANS_PATH,
    QUIZ_PATH,
    STATS_PATH,
    SUBJECTS_PATH,
    THEMES,
    USAGE_PATH,
)
from aistudy.data.accounts import school_label
from aistudy.server import ADMIN_ONLY_HERE, app, from_this_pc, login_required
from aistudy.storage import load_json, save_json
from aistudy.stores import payments, subjects, users


# --- 계정 API ---------------------------------------------------------------

def start_session(username, remember):
    session.clear()
    session["user"] = username
    session.permanent = bool(remember)   # 켜면 REMEMBER_DAYS 동안 유지


def account_payload(user):
    """화면이 알아야 할 '나' 정보. 내 정보·가입·로그인·학년 바꾸기·비밀번호
    재설정이 모두 이것 하나를 돌려준다 (예전에는 다섯 곳에 따로 적혀 있었다)."""
    row = users.get(user) if user else None
    state = users.member_state(row)
    return {
        "user": user,
        "name": (row or {}).get("name") or user,
        "birth": (row or {}).get("birth"),
        "level": (row or {}).get("level"),
        "grade": (row or {}).get("grade"),
        "school": school_label(row),
        "admin": bool(user) and user in ADMIN_USERS,
        "member": bool(user) and users.is_member(user),
        "theme": (row or {}).get("theme") or DEFAULT_THEME,
        "themes": THEMES,
        "dark": (row or {}).get("dark") or DEFAULT_DARK,
        "darks": DARK_MODES,
        "member_until": state["until"],
        "member_left": state["left"],
        "has_users": users.count() > 0,
        "levels": LEVELS,
    }


@app.get("/api/me")
def get_me():
    user = session.get("user")
    if user and not users.get(user):
        session.clear()
        user = None
    return jsonify(account_payload(user))


@app.patch("/api/me")
@login_required
def patch_me(user):
    """학년이 올라갔을 때 바꾼다."""
    body = request.get_json(silent=True) or {}
    try:
        users.set_school(user, body.get("level"), body.get("grade"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(account_payload(user))


def migrate_legacy_data(user):
    """계정 기능이 생기기 전에 저장된 기록을 첫 계정으로 옮긴다."""
    raw = load_json(PLANS_PATH, {})
    if "items" in raw or "exam" in raw:
        save_json(PLANS_PATH, {user: {"exam": raw.get("exam"),
                                      "items": raw.get("items") or []}})
    raw = load_json(USAGE_PATH, {})
    if "counts" in raw or "date" in raw:
        save_json(USAGE_PATH, {user: raw})


def purge_user(username):
    """지운 계정의 자료를 파일마다 치운다. 남겨 두면 아이디를 다시 만들었을 때
    남의(예전) 기록이 딸려 오므로 반드시 지웁니다."""
    for path in (QUIZ_PATH, PLANS_PATH, ASKS_PATH, SUBJECTS_PATH,
                 USAGE_PATH, STATS_PATH):
        data = load_json(path, {})
        if username in data:
            data.pop(username)
            save_json(path, data)
    # 결제 기록은 한 파일에 모여 있다
    rows = [r for r in payments.all() if r.get("user") != username]
    save_json(PAYMENTS_PATH, {"items": rows})


@app.post("/api/password")
@login_required
def post_password(user):
    """로그인한 채로 비밀번호 바꾸기. 지금 쓰는 비밀번호를 먼저 확인합니다."""
    body = request.get_json(silent=True) or {}
    if not users.check(user, body.get("current")):
        return jsonify({"error": "지금 비밀번호가 맞지 않아요"}), 400
    new = body.get("new") or ""
    if new != (body.get("new2") or new):
        return jsonify({"error": "새 비밀번호가 서로 다릅니다"}), 400
    if users.check(user, new):
        return jsonify({"error": "지금 쓰는 것과 다른 비밀번호로 지어 주세요"}), 400
    try:
        users.set_password(user, new)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"ok": True})


@app.delete("/api/me")
@login_required
def delete_me(user):
    """계정 지우기. 비밀번호로 본인을 확인하고, 자료도 함께 지웁니다."""
    body = request.get_json(silent=True) or {}
    if not users.check(user, body.get("password")):
        return jsonify({"error": "비밀번호가 맞지 않아요"}), 400
    if user in ADMIN_USERS:
        return jsonify({"error": "관리자 계정은 여기서 지울 수 없습니다"}), 400
    users.remove(user)
    purge_user(user)
    session.clear()
    return jsonify({"ok": True, "has_users": users.count() > 0})


@app.put("/api/theme")
@login_required
def put_theme(user):
    """앱 색 바꾸기. 고른 색은 계정에 저장됩니다."""
    body = request.get_json(silent=True) or {}
    try:
        color = users.set_theme(user, body.get("color"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"theme": color, "themes": THEMES})


@app.put("/api/dark")
@login_required
def put_dark(user):
    """밝게 / 어둡게 바꾸기."""
    body = request.get_json(silent=True) or {}
    try:
        mode = users.set_dark(user, body.get("mode"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"dark": mode, "darks": DARK_MODES})


@app.post("/api/signup")
def post_signup():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if password != (body.get("password2") or password):
        return jsonify({"error": "비밀번호가 서로 다릅니다"}), 400
    if users.is_admin(username) and not from_this_pc():
        return jsonify({"error": ADMIN_ONLY_HERE}), 403
    first = users.count() == 0
    try:
        users.add(username, password, body.get("name"), body.get("birth"),
                  body.get("level"), body.get("grade"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    if first:
        migrate_legacy_data(username)
    subjects.seed(username, body.get("level"))   # 학교급에 맞는 기본 과목
    start_session(username, body.get("remember"))
    return jsonify(account_payload(username)), 201


@app.post("/api/login")
def post_login():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    if not users.check(username, body.get("password")):
        return jsonify({"error": "아이디 또는 비밀번호가 맞지 않습니다"}), 401
    start_session(username, body.get("remember"))
    return jsonify(account_payload(username))


@app.post("/api/logout")
def post_logout():
    session.clear()
    return jsonify({"user": None})


# 생년월일을 찍어서 맞히려는 시도를 막는다 {아이디: [실패횟수, 풀리는 시각]}
RESET_MAX_TRIES = 5
RESET_LOCK_SECONDS = 600
_reset_fails = {}


def reset_locked_for(username):
    """아직 잠겨 있으면 남은 초, 아니면 0."""
    tries, until = _reset_fails.get(username, (0, 0))
    left = until - time.monotonic()
    return int(left) if tries >= RESET_MAX_TRIES and left > 0 else 0


@app.post("/api/reset-password")
def post_reset_password():
    """비밀번호를 잊었을 때: 아이디 + 생년월일이 맞으면 새로 정한다.

    저장된 비밀번호는 되돌릴 수 없게 암호화돼 있어 알려줄 수 없습니다.
    관리자는 생년월일만으로는 부족해서, 서버를 켠 PC에서만 다시 정할 수 있다.
    """
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""

    if users.is_admin(username) and not from_this_pc():
        return jsonify({"error": ADMIN_ONLY_HERE}), 403

    left = reset_locked_for(username)
    if left:
        return jsonify({"error": f"여러 번 틀렸습니다. {left // 60 + 1}분 뒤에 "
                                 f"다시 시도해 주세요"}), 429
    if password != (body.get("password2") or password):
        return jsonify({"error": "비밀번호가 서로 다릅니다"}), 400

    if not users.check_birth(username, body.get("birth")):
        tries = _reset_fails.get(username, (0, 0))[0] + 1
        _reset_fails[username] = (tries, time.monotonic() + RESET_LOCK_SECONDS)
        return jsonify({"error": "아이디 또는 생년월일이 맞지 않습니다"}), 401

    try:
        users.set_password(username, password)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    _reset_fails.pop(username, None)
    start_session(username, body.get("remember"))
    return jsonify(account_payload(username))


# 이름과 생년월일을 바꿔 가며 찍어 보는 것을 막는다 {접속 주소: [실패횟수, 풀리는 시각]}
_find_fails = {}


def mask_id(username):
    """아이디 일부를 가린다. 다 보여 주면 이름과 생년월일만 아는 사람이
    비밀번호 재설정까지 할 수 있으므로, 본인이 알아볼 만큼만 보여 준다."""
    if len(username) <= 3:
        return username[0] + "*" * (len(username) - 1)
    return username[:2] + "*" * (len(username) - 3) + username[-1]


@app.post("/api/find-id")
def post_find_id():
    """아이디를 잊었을 때: 이름 + 생년월일이 맞으면 일부를 가려서 알려 준다."""
    who = request.remote_addr
    tries, until = _find_fails.get(who, (0, 0))
    left = int(until - time.monotonic())
    if tries >= RESET_MAX_TRIES and left > 0:
        return jsonify({"error": f"여러 번 틀렸습니다. {(left + 59) // 60}분 뒤에 "
                                 f"다시 시도해 주세요"}), 429

    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    name = str(body.get("name") or "").strip()
    found = users.find_ids(name, str(body.get("birth") or ""))
    if not found:
        _find_fails[who] = (tries + 1, time.monotonic() + RESET_LOCK_SECONDS)
        return jsonify({"error": "이름과 생년월일이 맞는 계정이 없습니다"}), 404

    _find_fails.pop(who, None)
    return jsonify({"ids": [mask_id(one) for one in found]})
