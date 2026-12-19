# -*- coding: utf-8 -*-
"""계정 API — 가입·로그인·아이디 찾기·비밀번호·계정 설정"""

import time

from flask import jsonify, request, session

from aistudy.config import (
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
    TEMP_PASSWORD,
    TEMP_PASSWORD_MINUTES,
    THEMES,
    USAGE_PATH,
)
from aistudy.data.accounts import school_label
from aistudy.data.locks import FailBook
from aistudy.mailer import alert_login_failures
from aistudy.server import (
    ADMIN_ONLY_HERE,
    app,
    from_this_pc,
    is_protected,
    is_server_owner,
    json_body,
    login_required,
    session_user,
    text_field,
)
from aistudy.storage import load_json, save_json
from aistudy.stores import books, payments, subjects, users


# --- 계정 API ---------------------------------------------------------------

def start_session(username, remember):
    """로그인 상태로 만든다. 비밀번호(관리자·서버장은 PIN 까지)를 확인한 뒤에만
    부른다."""
    session.clear()
    session["user"] = username
    # 관리자·서버장으로 확인을 다 거쳤다는 표시 (session_user 가 본다). 일반
    # 계정으로 로그인해 둔 사람이 나중에 관리자가 되면, 이 표시가 없어서 한 번
    # 로그아웃되고 관리 PIN 으로 다시 들어와야 한다.
    session["secure"] = is_protected(username)
    session["sid"] = users.session_id(username)   # 비밀번호가 바뀌면 끊기는 열쇠
    # 관리자·서버장이 서버 PC가 아닌 곳(폰 등)에서 들어오면 '로그인 유지'를
    # 하지 않는다. 브라우저를 닫으면 로그아웃되어, 폰을 잃어버려도 안전하다.
    if is_protected(username) and not from_this_pc():
        remember = False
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
        "admin": bool(user) and users.is_admin(user),
        "owner": is_server_owner(user),   # 서버 끄기·다시 켜기 버튼
        "protected": bool(user) and is_protected(user),   # 관리 PIN 이 필요한 계정
        "has_pin": bool(user) and users.has_pin(user),
        "pin_default": bool(user) and users.pin_is_default(user),   # 바꾸라고 알림
        "pw_temp": bool(user) and users.password_is_temp(user),     # 새 비밀번호를 정해야 함
        "on_server_pc": from_this_pc(),   # 관리 PIN 은 서버 PC에서만 정한다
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
    return jsonify(account_payload(session_user()))


@app.patch("/api/me")
@login_required
def patch_me(user):
    """학년이 올라갔을 때 바꾼다."""
    body = json_body()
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
    books.remove_owner(username)      # 올린 공개 문제집도 내린다
    # 잠금 기록도 지운다 (같은 아이디로 새로 만든 사람이 잠금을 물려받지 않게)
    for key in (username, f"{username}@pc", f"{username}@away"):
        _login_fails.pop(key, None)
    _reset_fails.pop(username, None)


@app.post("/api/password")
@login_required
def post_password(user):
    """로그인한 채로 비밀번호 바꾸기. 지금 쓰는 비밀번호를 먼저 확인합니다."""
    body = json_body()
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
    # 열쇠가 바뀌어 다른 기기의 로그인은 끊기고, 지금 이 기기는 그대로 둔다
    session["sid"] = users.session_id(user)
    return jsonify({"ok": True})


@app.delete("/api/me")
@login_required
def delete_me(user):
    """계정 지우기. 비밀번호로 본인을 확인하고, 자료도 함께 지웁니다."""
    body = json_body()
    if not users.check(user, body.get("password")):
        return jsonify({"error": "비밀번호가 맞지 않아요"}), 400
    if users.is_admin(user):
        return jsonify({"error": "관리자·서버장 계정은 여기서 지울 수 없습니다"}), 400
    users.remove(user)
    purge_user(user)
    session.clear()
    return jsonify({"ok": True, "has_users": users.count() > 0})


@app.put("/api/theme")
@login_required
def put_theme(user):
    """앱 색 바꾸기. 고른 색은 계정에 저장됩니다."""
    body = json_body()
    try:
        color = users.set_theme(user, body.get("color"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"theme": color, "themes": THEMES})


@app.put("/api/dark")
@login_required
def put_dark(user):
    """밝게 / 어둡게 바꾸기."""
    body = json_body()
    try:
        mode = users.set_dark(user, body.get("mode"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"dark": mode, "darks": DARK_MODES})


@app.post("/api/signup")
def post_signup():
    body = json_body()
    username = text_field(body, "username")
    password = body.get("password") or ""
    if password != (body.get("password2") or password):
        return jsonify({"error": "비밀번호가 서로 다릅니다"}), 400
    if is_protected(username) and not from_this_pc():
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


# 아이디는 20자까지라, 그보다 긴 것은 잘라서 본다. 예전에는 아주 긴 가짜 아이디로
# 계속 틀리면 잠금 기록 파일이 수십 MB로 커져 모든 요청이 느려졌다.
USERNAME_MAX = 40

# 비밀번호를 바꿔 가며 찍어 보는 것을 막는다 {열쇠: (실패횟수, 풀리는 시각)}
#   일반 계정        — 5번 틀리면 5분 잠금
#   관리자·서버장    — 3번 틀리면 30분 잠금 (비밀번호와 관리 PIN 틀린 것을 함께 센다)
# 관리자·서버장은 서버 PC에서 틀린 것과 다른 기기에서 틀린 것을 따로 센다.
# 같은 와이파이의 누군가가 일부러 틀려서 잠가도, 서버 PC에서는 들어갈 수 있게.
LOGIN_MAX_TRIES = 5
LOGIN_LOCK_SECONDS = 300
STRICT_MAX_TRIES = 3
STRICT_LOCK_SECONDS = 1800
_login_fails = FailBook("login")   # 파일에 남는다 (data/locks.py)


def login_rule(username):
    """(잠금 열쇠, 최대 횟수, 잠금 초)."""
    if is_protected(username):
        place = "pc" if from_this_pc() else "away"
        return f"{username}@{place}", STRICT_MAX_TRIES, STRICT_LOCK_SECONDS
    return username, LOGIN_MAX_TRIES, LOGIN_LOCK_SECONDS


def login_failed(username, key, tries, max_tries, lock_seconds, what):
    """틀린 횟수를 올리고 알맞은 답을 돌려준다.

    서버장·관리자 계정을 서버 PC가 아닌 기기(폰 등)에서 잠길 만큼 틀리면
    보안 알림 메일을 보낸다. 잠긴 동안에는 더 틀릴 수 없으므로 메일은
    잠금 한 번에 한 통이다.
    """
    tries += 1
    _login_fails[key] = (tries, time.time() + lock_seconds)
    if tries == max_tries and is_protected(username) and not from_this_pc():
        alert_login_failures(
            username,
            role="서버장" if is_server_owner(username) else "관리자",
            tries=tries,
            lock_minutes=lock_seconds // 60,
            address=request.remote_addr,
            device=request.headers.get("User-Agent", "")[:200])
    if tries >= max_tries:
        return jsonify({"error": f"{max_tries}번 틀려서 {lock_seconds // 60}분 "
                                 f"동안 로그인할 수 없습니다"}), 429
    return jsonify({"error": f"{what} 맞지 않습니다 "
                             f"({tries}/{max_tries})"}), 401


@app.post("/api/login")
def post_login():
    body = json_body()
    username = text_field(body, "username")[:USERNAME_MAX]   # 잠금 기록이 커지지 않게
    key, max_tries, lock_seconds = login_rule(username)

    tries, until = _login_fails.get(key, (0, 0))
    left = int(until - time.time())
    if tries >= max_tries and left > 0:
        return jsonify({"error": f"여러 번 틀렸습니다. {(left + 59) // 60}분 "
                                 f"뒤에 다시 시도해 주세요"}), 429
    if left <= 0:                    # 마지막으로 틀린 지 잠금 시간이 지났으면 다시 센다
        tries = 0

    state = users.password_state(username, body.get("password"))
    if state == "expired":
        return jsonify({"error": f"임시 비밀번호는 {TEMP_PASSWORD_MINUTES}분 "
                                 f"안에만 쓸 수 있어요. '비밀번호를 잊으셨나요?'"
                                 f"에서 다시 해 주세요"}), 401
    if state != "ok":
        return login_failed(username, key, tries, max_tries,
                            lock_seconds, "아이디 또는 비밀번호가")

    # 관리자·서버장은 관리 PIN 까지 맞혀야 한다
    if is_protected(username):
        if not users.has_pin(username):
            if not from_this_pc():
                return jsonify({"error": "관리 PIN을 아직 정하지 않았어요. "
                                         "서버 PC에서 로그인해 계정 설정에서 "
                                         "먼저 정해 주세요"}), 403
            # 서버 PC에서는 들어가게 하고, 계정 설정에서 PIN 을 정하게 한다
        else:
            pin = text_field(body, "pin")
            if not pin:
                # 비밀번호는 맞았다. 화면이 PIN 칸을 띄운다 (틀린 것으로 세지 않음)
                return jsonify({"error": "관리 PIN을 입력해 주세요",
                                "need_pin": True}), 401
            if not users.check_pin(username, pin):
                return login_failed(username, key, tries, max_tries,
                                    lock_seconds, "관리 PIN이")
            # 처음 PIN(누구나 볼 수 있는 값)으로는 서버 PC에서만 들어온다
            if users.pin_is_default(username) and not from_this_pc():
                _login_fails.pop(key, None)
                return jsonify({"error": "관리 PIN이 아직 처음 PIN이에요. "
                                         "서버 PC에서 로그인해 PIN을 바꾼 뒤에 "
                                         "폰에서 쓸 수 있어요"}), 403

    _login_fails.pop(key, None)
    start_session(username, body.get("remember"))
    return jsonify(account_payload(username))


@app.put("/api/pin")
@login_required
def put_pin(user):
    """관리 PIN 바꾸기. 관리자·서버장만, 서버 PC에서만 됩니다.

    지금 PIN 을 확인한다 (예전에는 계정 비밀번호를 확인했다). PIN 을 잊었으면
    처음 PIN(123456)으로 돌린 뒤 그것을 지금 PIN 으로 넣으면 된다.
    지금 PIN 을 틀린 것은 로그인 잠금과 같이 센다 (3번 틀리면 30분).
    폰에서 바꿀 수 있으면, 폰을 잠깐 빼앗긴 사이에 PIN 까지 바뀔 수 있다.
    """
    if not is_protected(user):
        return jsonify({"error": "관리자·서버장만 정할 수 있어요"}), 403
    if not from_this_pc():
        return jsonify({"error": "관리 PIN은 서버 PC에서만 정할 수 있어요"}), 403
    body = json_body()

    key, max_tries, lock_seconds = login_rule(user)
    tries, until = _login_fails.get(key, (0, 0))
    left = int(until - time.time())
    if tries >= max_tries and left > 0:
        return jsonify({"error": f"여러 번 틀렸습니다. {(left + 59) // 60}분 "
                                 f"뒤에 다시 시도해 주세요"}), 429
    if left <= 0:
        tries = 0
    if users.has_pin(user):
        ok = users.check_pin(user, text_field(body, "current_pin"))
        what = "지금 PIN이"
    else:                       # PIN 이 아직 없는 계정 (예전 계정) — 비밀번호로 확인
        ok = users.check(user, body.get("password"))
        what = "비밀번호가"
    if not ok:
        tries += 1
        _login_fails[key] = (tries, time.time() + lock_seconds)
        if tries >= max_tries:
            return jsonify({"error": f"{max_tries}번 틀려서 {lock_seconds // 60}분 "
                                     f"동안 바꿀 수 없어요"}), 429
        return jsonify({"error": f"{what} 맞지 않아요 ({tries}/{max_tries})"}), 400
    _login_fails.pop(key, None)

    pin = text_field(body, "pin")
    if pin != text_field(body, "pin2"):
        return jsonify({"error": "PIN이 서로 다릅니다"}), 400
    try:
        users.set_pin(user, pin)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    session["sid"] = users.session_id(user)    # 이 기기는 로그인을 그대로 둔다
    return jsonify(account_payload(user))


@app.post("/api/logout")
def post_logout():
    session.clear()
    return jsonify({"user": None})


# 생년월일을 찍어서 맞히려는 시도를 막는다 {아이디: [실패횟수, 풀리는 시각]}
RESET_MAX_TRIES = 5
RESET_LOCK_SECONDS = 600
_reset_fails = FailBook("reset")


def reset_locked_for(username):
    """아직 잠겨 있으면 남은 초, 아니면 0."""
    tries, until = _reset_fails.get(username, (0, 0))
    left = until - time.time()
    return int(left) if tries >= RESET_MAX_TRIES and left > 0 else 0


@app.post("/api/reset-password")
def post_reset_password():
    """비밀번호를 잊었을 때: 아이디 + 생년월일이 맞으면 임시 비밀번호로 돌린다.

    저장된 비밀번호는 되돌릴 수 없게 암호화돼 있어 알려줄 수 없으므로,
    임시 비밀번호(TEMP_PASSWORD)로 돌려 두고 로그인하면 새로 정하게 한다.
    임시 비밀번호는 누구나 아는 값이라 TEMP_PASSWORD_MINUTES 분 안에만 쓸 수
    있다. 관리자·서버장은 생년월일만으로는 부족해서 서버 PC에서만 된다.
    """
    body = json_body()
    username = text_field(body, "username")[:USERNAME_MAX]   # 잠금 기록이 커지지 않게

    if is_protected(username) and not from_this_pc():
        return jsonify({"error": ADMIN_ONLY_HERE}), 403

    left = reset_locked_for(username)
    if left:
        return jsonify({"error": f"여러 번 틀렸습니다. {(left + 59) // 60}분 뒤에 "
                                 f"다시 시도해 주세요"}), 429

    if not users.check_birth(username, body.get("birth")):
        tries, until = _reset_fails.get(username, (0, 0))
        tries = (tries if until > time.time() else 0) + 1   # 풀린 기록은 처음부터
        _reset_fails[username] = (tries, time.time() + RESET_LOCK_SECONDS)
        return jsonify({"error": "아이디 또는 생년월일이 맞지 않습니다"}), 401

    users.set_temp_password(username)
    _reset_fails.pop(username, None)
    return jsonify({"ok": True, "username": username,
                    "temp_password": TEMP_PASSWORD,
                    "minutes": TEMP_PASSWORD_MINUTES})


# 이름과 생년월일을 바꿔 가며 찍어 보는 것을 막는다 {접속 주소: [실패횟수, 풀리는 시각]}
_find_fails = FailBook("find")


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
    left = int(until - time.time())
    if left <= 0:
        tries = 0                      # 잠금 시간이 지났으면 처음부터 다시 센다
    if tries >= RESET_MAX_TRIES and left > 0:
        return jsonify({"error": f"여러 번 틀렸습니다. {(left + 59) // 60}분 뒤에 "
                                 f"다시 시도해 주세요"}), 429

    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    name = text_field(body, "name")
    found = users.find_ids(name, str(body.get("birth") or ""))
    if not found:
        _find_fails[who] = (tries + 1, time.time() + RESET_LOCK_SECONDS)
        return jsonify({"error": "이름과 생년월일이 맞는 계정이 없습니다"}), 404

    _find_fails.pop(who, None)
    return jsonify({"ids": [mask_id(one) for one in found]})
