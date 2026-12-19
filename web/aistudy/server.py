# -*- coding: utf-8 -*-
"""Flask 앱, 로그인 확인, 한 번에 하나씩 처리, 첫 화면"""

import datetime
import functools
import os
import secrets
import sys
import threading

from flask import (
    Flask,
    g,
    jsonify,
    make_response,
    render_template,
    request,
    session,
    url_for,
)

from aistudy.config import (
    APP_NAME,
    BASE_DIR,
    LEVELS,
    MENU_CARDS,
    REMEMBER_DAYS,
    SECRET_PATH,
    SERVER_OWNERS,
    TAGLINE,
    VERSION,
)
from aistudy.storage import SaveError, load_json, save_json
from aistudy.stores import users


# --- 앱 ---------------------------------------------------------------------

def load_secret():
    """쿠키 서명용 열쇠. 서버를 껐다 켜도 로그인이 풀리지 않도록 파일에 둡니다."""
    key = load_json(SECRET_PATH, {}).get("key")
    if not key:
        key = secrets.token_hex(32)
        try:
            save_json(SECRET_PATH, {"key": key})
        except SaveError:
            # 서버는 켜지지만, 다시 켜면 로그인이 풀린다.
            print("  [!] Could not save the login key - everyone will be logged "
                  "out when the server restarts.", file=sys.stderr, flush=True)
    return key

# 화면(templates)과 static 은 web/ 바로 아래에 있다
app = Flask(__name__, root_path=BASE_DIR)
app.secret_key = load_secret()
app.permanent_session_lifetime = datetime.timedelta(days=REMEMBER_DAYS)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  # 요청 본문은 1MB까지만 받는다 (문제 여러 개 넣기도 이 안에 든다)
                  MAX_CONTENT_LENGTH=1024 * 1024,
                  # 화면(HTML)을 고치면 서버를 다시 켜지 않아도 바로 새 것이 나가게
                  TEMPLATES_AUTO_RELOAD=True)
app.jinja_env.auto_reload = True


# 관리자·서버장 아이디는 이름만 보고 정해지므로, 같은 와이파이의 다른 사람이
# 먼저 그 아이디로 가입하거나 생년월일로 비밀번호를 바꾸면 그 자리를 빼앗긴다.
# 그래서 이 계정들의 가입과 비밀번호 재설정은 서버를 켠 PC에서만 받는다.
# (로그인은 폰에서도 된다. 비밀번호를 알아야 하니까.)
ADMIN_ONLY_HERE = ("관리자·서버장 계정은 서버를 켠 PC에서만 만들거나 "
                   "비밀번호를 다시 정할 수 있어요")


def is_server_owner(username):
    """서버를 끄고 다시 켤 수 있는 계정인지 (SERVER_OWNERS)."""
    return bool(username) and username in SERVER_OWNERS


def is_protected(username):
    """이 PC에서만 가입·비밀번호 재설정을 받는 계정인지 (관리자·서버장)."""
    return users.is_admin(username) or is_server_owner(username)


def json_body():
    """요청 본문(JSON). 객체가 아니면(목록·숫자·깨진 글 등) 빈 객체로 본다.

    예전에는 `request.get_json(silent=True) or {}` 를 곳곳에 썼는데, 본문이
    [1] 같은 목록이면 .get() 에서 서버 오류(500)가 났다.
    """
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def text_field(body, key):
    """본문의 글 칸. 글이 아니면(숫자·목록 등) 빈 글로 보고, 앞뒤 공백을 뗀다."""
    value = body.get(key)
    return value.strip() if isinstance(value, str) else ""


def from_this_pc():
    """요청이 서버를 켠 PC 자신에게서 왔는지 (127.0.0.1 / ::1)."""
    return request.remote_addr in ("127.0.0.1", "::1")


@app.errorhandler(SaveError)
def on_save_error(err):
    """저장에 실패하면 화면에 알린다 (app.js 의 api() 가 error 를 띄운다)."""
    return jsonify({"error": "저장하지 못했어요. 방금 한 것이 기록되지 않았을 수 "
                             "있으니 잠시 뒤 다시 해 주세요. (PC 저장 공간이나 "
                             "폴더 권한을 확인해 주세요)"}), 500

CARD_KEYS = {c["key"] for c in MENU_CARDS}


def session_user():
    """지금 로그인한 아이디. 아니면 None (그때는 세션도 비운다).

    관리자·서버장은 관리 PIN 까지 거쳐 로그인한 세션만 인정한다. PIN 이 생기기
    전에 로그인해 둔 세션(30일 유지 등)은 여기서 끊겨 다시 로그인하게 된다.
    """
    user = session.get("user")
    if not user or not users.exists(user):
        session.clear()
        return None
    if is_protected(user) and not session.get("secure"):
        session.clear()
        return None
    # 비밀번호·PIN 이 바뀌었거나, 계정을 지운 뒤 같은 아이디로 새로 만들었으면
    # 열쇠가 달라진다. 그러면 예전에 로그인해 둔 기기는 여기서 끊긴다.
    if session.get("sid") != users.session_id(user):
        session.clear()
        return None
    return user


# 임시 비밀번호로 들어온 사람이 새 비밀번호를 정하기 전에도 쓸 수 있는 API
TEMP_PASSWORD_OK = {"post_password"}


def temp_password_block(user, view):
    """임시 비밀번호인 채면 막는 답, 아니면 None. 화면은 must_change 를 보고
    비밀번호 바꾸는 곳으로 보낸다."""
    if not users.password_is_temp(user):
        return None
    if users.temp_expired(user):
        # 30분이 지나면 임시 비밀번호로는 새 비밀번호도 정할 수 없다 (예전에는
        # '지금 비밀번호가 맞지 않아요'만 떠서 갇혔다). 로그아웃시키고 안내한다.
        session.clear()
        return jsonify({"error": "임시 비밀번호를 쓸 수 있는 시간이 지났어요. "
                                 "'비밀번호를 잊으셨나요?'에서 다시 해 주세요"}), 401
    if view.__name__ in TEMP_PASSWORD_OK:
        return None
    return jsonify({"error": "임시 비밀번호로 로그인했어요. 먼저 새 비밀번호를 "
                             "정해 주세요", "must_change": True}), 403


def login_required(view):
    """로그인한 사람만 쓸 수 있는 API. 아이디를 첫 인자로 넘겨준다."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = session_user()
        if not user:
            return jsonify({"error": "로그인이 필요합니다"}), 401
        blocked = temp_password_block(user, view)
        if blocked:
            return blocked
        users.touch(user)              # 오늘 썼다고 먼저 적는다 (자동 갱신이 이것을 본다)
        return view(user, *args, **kwargs)
    return wrapped


def admin_required(view):
    """관리자만 쓸 수 있는 API. 서버장, 그리고 서버장이 관리자로 정한 계정이 통과합니다."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = session_user()
        if not user:
            return jsonify({"error": "로그인이 필요합니다"}), 401
        blocked = temp_password_block(user, view)
        if blocked:
            return blocked
        if not users.is_admin(user):
            return jsonify({"error": "관리자만 할 수 있습니다"}), 403
        return view(user, *args, **kwargs)
    return wrapped


def owner_required(view):
    """서버장만 쓸 수 있는 API. SERVER_OWNERS 에 적힌 아이디만 통과합니다."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = session_user()
        if not user:
            return jsonify({"error": "로그인이 필요합니다"}), 401
        blocked = temp_password_block(user, view)
        if blocked:
            return blocked
        if not is_server_owner(user):
            return jsonify({"error": "서버장만 할 수 있습니다"}), 403
        return view(user, *args, **kwargs)
    return wrapped


# --- 한 번에 하나씩만 -------------------------------------------------------
#
# 기록을 JSON 파일에 담다 보니, 두 요청이 같은 파일을 동시에 고치면 한쪽이
# 통째로 사라진다 (둘 다 옛 내용을 읽어서 각자 고친 뒤 덮어쓰기 때문).
# PC와 폰에서 같이 쓰면 실제로 일어날 수 있는 일이라, 요청을 한 번에 하나씩
# 처리하게 한다. 한 요청이 아주 짧아서 기다림은 느껴지지 않는다.

_one_at_a_time = threading.Lock()


@app.before_request
def hold_lock():
    # 본문을 먼저 다 받은 뒤에 차례를 잡는다. 예전에는 차례를 잡고 나서 본문을
    # 받았기 때문에, 본문을 아주 천천히 보내는 사람 하나가 서버 전체를 멈출 수
    # 있었다 (로그인하지 않아도).
    request.get_data(cache=True)
    _one_at_a_time.acquire()
    g.holding_lock = True


def release_lock_early():
    """이 요청이 더는 기록을 고치지 않을 때 차례를 미리 놓는다.

    메일 보내기처럼 오래 걸릴 수 있는 일을 하기 전에 부른다. 그러면 그동안
    다른 사람의 요청이 기다리지 않는다. 놓은 뒤에는 파일을 고치면 안 된다.
    """
    if getattr(g, "holding_lock", False):
        g.holding_lock = False
        _one_at_a_time.release()


@app.teardown_request
def free_lock(err=None):
    if getattr(g, "holding_lock", False):
        g.holding_lock = False
        _one_at_a_time.release()


# --- 화면 -------------------------------------------------------------------

@app.context_processor
def asset_helper():
    """style.css?v=... 처럼 파일이 바뀌면 주소도 바뀌게 한다.

    이게 없으면 브라우저가 예전에 받아둔 css/js 를 계속 써서, 코드를 고쳐도
    화면이 안 바뀌거나 버튼이 동작하지 않는 일이 생긴다.
    """
    def asset(filename):
        try:
            stamp = int(os.path.getmtime(
                os.path.join(app.static_folder, filename)))
        except OSError:
            stamp = 0
        return url_for("static", filename=filename, v=stamp)
    return {"asset": asset}


@app.get("/")
def index():
    """화면(HTML)은 받아 두지 않게 한다.

    style.css / app.js 는 파일이 바뀌면 주소도 바뀌지만(asset), 이 HTML 은
    주소가 늘 같아서 브라우저가 예전 것을 계속 쓸 수 있다. 그러면 새 코드가
    화면에 없는 자리를 찾다가 멈춰 버린다.
    """
    page = make_response(render_template(
        "index.html",
        app_name=APP_NAME,
        tagline=TAGLINE,
        version=VERSION,
        cards=MENU_CARDS,
        levels=LEVELS,
    ))
    page.headers["Cache-Control"] = "no-store, must-revalidate"
    return page
