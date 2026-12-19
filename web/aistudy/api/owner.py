# -*- coding: utf-8 -*-
"""서버장 API — 관리자 정하기·관리자의 관리 PIN 되돌리기·보안 알림 메일"""

from flask import jsonify

from aistudy.data.accounts import school_label
from aistudy.data.bank import load_bank, save_bank
from aistudy.mailer import load_mail, mail_public, save_mail, send_mail
from aistudy.server import (
    app,
    from_this_pc,
    is_server_owner,
    json_body,
    owner_required,
    release_lock_early,
)
from aistudy.stores import users


# --- 서버장 API -------------------------------------------------------------
#
# 관리자는 서버장만 정합니다. 관리자가 다른 사람을 관리자로 만들 수 있으면,
# 관리자 계정 하나가 뚫렸을 때 관리자가 끝없이 늘어날 수 있기 때문입니다.
# 서버장 명단(SERVER_OWNERS)은 서버 PC의 config.py 에서만 바뀝니다.

def owner_row(name, row):
    """관리자 정하기 화면에 보여 줄 한 사람. 비밀번호·PIN 은 담지 않는다."""
    return {
        "user": name,
        "name": row.get("name") or name,
        "school": school_label(row),
        "admin": users.is_admin(name),     # 서버장은 언제나 관리자 역할도 한다
        "owner": is_server_owner(name),
        "has_pin": bool(row.get("pin")),
        "pin_default": bool(row.get("pin")) and bool(row.get("pin_default")),
    }


def owner_list():
    people = [owner_row(name, row) for name, row in users.all().items()]
    # 서버장 → 관리자 → 나머지, 그 안은 아이디 순서
    people.sort(key=lambda p: (not p["owner"], not p["admin"], p["user"]))
    return {"users": people}


@app.get("/api/owner/accounts")
@owner_required
def get_owner_accounts(user):
    return jsonify(owner_list())


@app.post("/api/owner/accounts/<username>/admin")
@owner_required
def post_owner_admin(user, username):
    """관리자로 정하거나 푼다.

    새로 관리자가 된 사람은 관리 PIN 이 필요하므로, 서버 PC에서 로그인해
    PIN 을 정하기 전에는 폰 등 다른 기기에서 로그인할 수 없습니다.
    """
    if not users.exists(username):
        return jsonify({"error": "없는 아이디입니다"}), 404
    if is_server_owner(username):
        return jsonify({"error": "서버장은 언제나 관리자 역할도 합니다. "
                                 "바꾸려면 config.py 의 SERVER_OWNERS 를 "
                                 "고쳐 주세요"}), 400
    body = json_body()
    if "admin" not in body:
        return jsonify({"error": "바꿀 내용이 없습니다"}), 400
    try:
        users.set_admin(username, body.get("admin"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(owner_list())


@app.post("/api/owner/accounts/<username>/clear-pin")
@owner_required
def post_owner_clear_pin(user, username):
    """관리자가 관리 PIN 을 잊었을 때 서버장이 처음 PIN(123456)으로 돌려 준다.

    그 뒤에는 그 관리자가 서버 PC에서 처음 PIN 으로 로그인해 새 PIN 을
    정합니다. 서버장의 PIN 은 여기서 돌릴 수 없습니다 — 서버 PC에서
    '관리PIN초기화.py' 로 돌립니다 (서버장끼리 서로 돌리지 못하게).
    """
    if not users.exists(username):
        return jsonify({"error": "없는 아이디입니다"}), 404
    if is_server_owner(username):
        return jsonify({"error": "서버장의 PIN은 서버 PC에서 "
                                 "관리PIN초기화.py 로 돌려 주세요"}), 400
    if not users.reset_pin(username):
        return jsonify({"error": "이미 처음 PIN입니다"}), 400
    return jsonify(owner_list())


# --- 보안 알림 메일 ---------------------------------------------------------
#
# 서버장·관리자 계정 로그인을 폰 등에서 여러 번 틀리면 이 주소로 알린다.
# 보내는 메일의 비밀번호가 들어가므로 정하고 바꾸는 것은 서버 PC에서만 된다.

PC_ONLY = "알림 메일은 서버 PC에서만 정하거나 시험할 수 있어요"


@app.get("/api/owner/mail")
@owner_required
def get_owner_mail(user):
    return jsonify(mail_public())


@app.put("/api/owner/mail")
@owner_required
def put_owner_mail(user):
    if not from_this_pc():
        return jsonify({"error": PC_ONLY}), 403
    body = json_body()
    try:
        conf = save_mail(body.get("to"), body.get("smtp_host"),
                         body.get("smtp_port"), body.get("smtp_user"),
                         body.get("smtp_password"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(mail_public(conf))


@app.post("/api/owner/mail/test")
@owner_required
def post_owner_mail_test(user):
    """설정이 맞는지 시험 메일을 한 통 보낸다 (기다렸다가 결과를 알려 준다)."""
    if not from_this_pc():
        return jsonify({"error": PC_ONLY}), 403
    conf = load_mail()          # 설정은 차례를 놓기 전에 읽어 둔다
    # 메일 서버가 늦으면 15초까지 걸릴 수 있다. 그동안 다른 사람들이 기다리지
    # 않게 차례를 먼저 놓는다 (이 뒤로는 기록을 고치지 않는다).
    release_lock_early()
    try:
        send_mail("시험 메일", "보안 알림 메일이 잘 도착했습니다.\n\n"
                  "서버장·관리자 계정 로그인을 서버 PC가 아닌 기기에서 "
                  "여러 번 틀리면 이 주소로 알려 드립니다.", conf)
    except Exception as err:   # 메일 서버가 거절하거나 연결이 안 되면
        return jsonify({"error": f"보내지 못했어요: {err}"}), 400
    return jsonify({"ok": True})


# --- 입금 계좌 --------------------------------------------------------------
#
# 학생이 회원비를 보낼 서버장의 계좌. 돈이 들어가는 곳이라, 바꾸는 것은
# 서버장만·서버 PC에서만·지금 관리 PIN을 확인한 뒤에만 된다.


@app.get("/api/owner/bank")
@owner_required
def get_owner_bank(user):
    return jsonify({"bank": load_bank()})


@app.put("/api/owner/bank")
@owner_required
def put_owner_bank(user):
    if not from_this_pc():
        return jsonify({"error": "입금 계좌는 서버 PC에서만 정할 수 있어요"}), 403
    body = json_body()
    pin = body.get("current_pin")
    if not isinstance(pin, str) or not users.check_pin(user, pin.strip()):
        return jsonify({"error": "지금 관리 PIN이 맞지 않아요"}), 400
    try:
        bank = save_bank(body.get("bank"), body.get("number"), body.get("holder"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify({"bank": bank})
