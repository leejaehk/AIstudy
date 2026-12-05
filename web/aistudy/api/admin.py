# -*- coding: utf-8 -*-
"""관리자 API — 계정 관리·입금 확인"""

from flask import jsonify, request

from aistudy.api.account import purge_user
from aistudy.api.billing import apply_payment
from aistudy.config import MEMBER_DAYS
from aistudy.data.accounts import school_label
from aistudy.server import admin_required, app, is_server_owner
from aistudy.stores import asks, payments, plans, quiz, subjects, users


# --- 관리자 API -------------------------------------------------------------

def account_row(name, row, viewer):
    """관리자 화면에 보여 줄 한 사람의 요약. 비밀번호는 절대 담지 않는다.

    서버장의 생년월일은 관리자에게 보여 주지 않는다 (본인 확인에 쓰이는 값).
    """
    items = quiz.all(name)
    state = users.member_state(row)
    return {
        "user": name,
        "name": row.get("name") or name,
        "birth": None if is_server_owner(name) else row.get("birth"),
        "level": row.get("level"),
        "grade": row.get("grade"),
        "school": school_label(row),
        "admin": users.is_admin(name),     # 서버장도 관리자 역할을 한다
        "owner": is_server_owner(name),
        "member": users.is_member(name),
        "member_since": row.get("member_since"),
        "member_until": state["until"],
        "member_left": state["left"],
        "expired": state["expired"],
        "auto_renew": bool(row.get("auto_renew")),
        "last_seen": row.get("last_seen"),
        "idle_days": users.idle_days(row),
        "pending": payments.pending(name),   # 결제를 기다리는 주문
        "tier": ("owner" if is_server_owner(name)
                 else "admin" if row.get("admin")
                 else "member" if state["active"] else "guest"),
        "created_at": row.get("created_at"),
        "me": name == viewer,
        "quiz": len(items),
        "wrong": sum(1 for i in items if i.get("wrong")),
        "plans": len(plans.all(name)["items"]),
        "asks": len(asks.all(name)),
        "subjects": len(subjects.all(name, row.get("level"))),
    }


@app.get("/api/admin/users")
@admin_required
def get_admin_users(user):
    """가입한 계정 목록. 서버장 → 관리자 → 회원 → 비회원, 그 안은 가입한 순서."""
    people = [account_row(name, row, user)
              for name, row in users.all().items()]
    order = {"owner": 0, "admin": 1, "member": 2, "guest": 3}
    people.sort(key=lambda p: (order[p["tier"]], p["created_at"] or "",
                               p["user"]))
    return jsonify({
        "users": people,
        "count": len(people),
        "owners": sum(1 for p in people if p["tier"] == "owner"),
        "admins": sum(1 for p in people if p["tier"] == "admin"),
        "members": sum(1 for p in people if p["tier"] == "member"),
        "guests": sum(1 for p in people if p["tier"] == "guest"),
        "expired": sum(1 for p in people if p["expired"]),
        "member_days": MEMBER_DAYS,
    })


@app.delete("/api/admin/users/<username>")
@admin_required
def delete_admin_user(user, username):
    """관리자가 다른 계정을 지운다 (시험용 계정 정리 등)."""
    if not users.exists(username):
        return jsonify({"error": "없는 아이디입니다"}), 404
    if is_server_owner(username):
        return jsonify({"error": "서버장 계정은 지울 수 없습니다"}), 400
    if users.is_admin(username):
        return jsonify({"error": "관리자 계정은 지울 수 없습니다"}), 400
    users.remove(username)
    purge_user(username)
    return jsonify({"removed": username})


@app.post("/api/admin/payments/<order_id>/confirm")
@admin_required
def post_confirm_payment(user, order_id):
    """입금을 눈으로 확인했을 때 관리자가 승인한다.

    결제사를 붙이면 이 승인 없이 apply_payment 가 저절로 불립니다. 승인해도
    지나가는 길은 같으므로, 첫 결제든 기간 연장이든 똑같이 처리됩니다.
    """
    order = payments.find(order_id)
    if not order:
        return jsonify({"error": "없는 주문입니다"}), 404
    if order.get("status") != "pending":
        return jsonify({"error": "이미 끝난 주문입니다"}), 400
    apply_payment(order)
    return jsonify(account_row(order["user"], users.get(order["user"]), user))


@app.patch("/api/admin/users/<username>")
@admin_required
def patch_admin_user(user, username):
    """결제를 확인하고 회원 / 비회원을 바꾼다."""
    body = request.get_json(silent=True) or {}
    if "member" not in body:
        return jsonify({"error": "바꿀 내용이 없습니다"}), 400
    row = users.get(username)
    if not row:
        return jsonify({"error": "없는 아이디입니다"}), 404
    if is_server_owner(username):
        return jsonify({"error": "서버장은 언제나 회원입니다"}), 400
    if users.is_admin(username):
        return jsonify({"error": "관리자는 언제나 회원입니다"}), 400
    try:
        users.set_member(username, body.get("member"), body.get("days"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(account_row(username, users.get(username), user))
