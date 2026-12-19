# -*- coding: utf-8 -*-
"""결제 API — 결제 신청·확인·자동 갱신 (결제사는 verify_payment 한 곳)"""

import datetime

from flask import jsonify

from aistudy.config import (
    IDLE_SKIP_DAYS,
    PAYMENT_PROVIDER,
    PLANS,
    PLAN_KEYS,
    RENEW_BEFORE_DAYS,
)
from aistudy.data.bank import load_bank
from aistudy.server import app, json_body, login_required
from aistudy.stores import payments, users


# --- 결제 API ---------------------------------------------------------------
#
# 결제사가 정해지면 verify_payment() 한 곳만 채우면 됩니다. 나머지는 그대로
# 두면 되고, 첫 결제든 기간 연장이든 모두 apply_payment() 를 지나갑니다.

def verify_payment(order):
    """결제사에 "이 주문 돈이 들어왔나요?" 하고 물어본다.

    돌려주는 값
      True   — 결제됨 (회원 기간에 바로 반영합니다)
      False  — 취소되었거나 실패함
      None   — 아직 모름 (기다리는 중으로 둡니다)

    지금은 결제사를 정하지 않아서 늘 None 입니다. 결제사를 붙일 때 여기에
    그 회사의 조회를 적어 주세요. 예를 들어 토스페이먼츠라면
    GET https://api.tosspayments.com/v1/payments/orders/<주문번호> 를 부르고
    status 가 "DONE" 이면 True 를 돌려주면 됩니다.
    """
    # manual: 사람이 확인해 줄 때까지 기다린다. 결제사를 붙이면 여기에 조회를 적는다.
    return None


def apply_payment(order, provider_key=None):
    """결제된 주문을 회원 기간에 반영한다. 첫 결제도 연장도 여기로 온다.

    이미 반영한 주문은 다시 반영하지 않습니다(같은 알림이 두 번 와도 안전).
    기간이 남아 있으면 set_member 가 남은 기간 뒤로 이어 붙입니다.
    """
    if order.get("applied"):
        return order
    # 회원 기간을 먼저 늘리고 나서 '반영함'으로 적는다. 거꾸로 하면 기간을
    # 늘리다 저장에 실패했을 때, 돈은 냈는데 다시 반영할 수도 없게 된다.
    users.set_member(order["user"], True, order["days"])
    payments.update(order["id"], status="paid", applied=True,
                    provider_key=provider_key or order.get("provider_key"),
                    paid_at=datetime.datetime.now().isoformat(timespec="seconds"))
    return payments.find(order["id"])


def settle(user):
    """기다리는 주문을 결제사에 물어보고, 냈으면 자동으로 반영한다.

    앱을 열 때마다 불립니다. 결제사 웹훅을 못 받는 환경(집 PC)에서도
    이 조회만으로 회원 전환과 기간 연장이 자동으로 됩니다.
    """
    changed = []
    for order in payments.pending(user):
        paid = verify_payment(order)
        if paid is True:
            changed.append(apply_payment(order))
        elif paid is False:
            payments.update(order["id"], status="canceled")
    return changed


def renew_block(user, row=None):
    """자동 갱신을 하면 안 되는 까닭. 괜찮으면 None.

    안 쓰는데 돈만 빠져나가지 않게, 한동안 쓰지 않았으면 건너뜁니다.
    다시 쓰기 시작하면 저절로 되살아납니다.
    """
    row = row if row is not None else (users.get(user) or {})
    idle = users.idle_days(row)
    if idle is not None and idle > IDLE_SKIP_DAYS:
        return (f"{idle}일 동안 쓰지 않아 자동 결제를 건너뛰었어요. "
                f"다시 쓰시면 그때부터 이어집니다")
    return None


def auto_renew_if_due(user):
    """자동 갱신을 켠 사람은 기간이 끝나갈 때 갱신 주문을 미리 만들어 둔다.

    한동안 앱을 쓰지 않았으면 만들지 않습니다.
    """
    row = users.get(user) or {}
    if not row.get("auto_renew"):
        return None
    state = users.member_state(row)
    left = state["left"]
    if left is None:
        return None                       # 회원이었던 적이 없다 (이을 기간이 없다)
    if left > RENEW_BEFORE_DAYS:
        return None                       # 아직 여유가 있다
    # 이 기간을 이으려고 이미 만든 갱신 주문이 있으면(기다리는 중·낸 것·
    # 그만둔 것 모두) 다시 만들지 않는다. 그만둔 뒤 곧바로 또 생기지 않게.
    if any(o.get("auto") and o.get("for_until") == state["until"]
           for o in payments.all(user)):
        return None
    if any(o.get("auto") for o in payments.pending(user)):
        return None                       # 기다리는 갱신 주문이 이미 있다

    if no_bank_yet():
        users.set_renew_note(user, "입금 계좌가 정해지지 않아 갱신 신청을 만들지 않았어요")
        return None

    why = renew_block(user, row)
    if why:
        users.set_renew_note(user, why)   # 화면에 까닭을 보여 주기 위해
        return None

    users.set_renew_note(user, None)
    plan = PLAN_KEYS.get(row.get("renew_plan") or "m1") or PLANS[0]
    try:
        return payments.add(user, plan, auto=True, for_until=state["until"])
    except ValueError:
        return None                       # 기다리는 주문이 이미 많다


def no_bank_yet():
    """수동 방식인데 입금 계좌가 아직 없는지 (그러면 학생이 낼 방법이 없다)."""
    return PAYMENT_PROVIDER == "manual" and load_bank() is None


def billing_payload(user):
    row = users.get(user) or {}
    state = users.member_state(row)
    return {
        "plans": PLANS,
        "provider": PAYMENT_PROVIDER,
        "member": users.is_member(user),
        "admin": users.is_admin(user),
        "member_until": state["until"],
        "member_left": state["left"],
        "expired": state["expired"],
        "auto_renew": bool(row.get("auto_renew")),
        "renew_plan": row.get("renew_plan") or PLANS[0]["key"],
        "last_seen": row.get("last_seen"),
        "idle_days": users.idle_days(row),
        "idle_limit": IDLE_SKIP_DAYS,
        "renew_note": row.get("renew_note"),
        "orders": payments.all(user),
        # 학생이 입금할 서버장 계좌 (관리자·서버장은 결제할 일이 없어 보내지 않는다)
        "bank": None if users.is_admin(user) else load_bank(),
    }


@app.get("/api/billing")
@login_required
def get_billing(user):
    auto_renew_if_due(user)
    settle(user)                 # 열 때마다 결제됐는지 확인한다
    return jsonify(billing_payload(user))


@app.post("/api/billing/checkout")
@login_required
def post_checkout(user):
    """살 것을 고르면 주문을 만든다.

    결제사를 붙이면 여기서 결제창에 넘길 정보(주문번호·금액)를 함께 돌려주면
    됩니다. 주문번호는 order["id"] 를 그대로 쓰면 됩니다.
    """
    body = json_body()
    plan = body.get("plan")
    plan = PLAN_KEYS.get(plan) if isinstance(plan, str) else None
    if not plan:
        return jsonify({"error": "무엇을 살지 골라 주세요"}), 400
    if no_bank_yet():
        return jsonify({"error": "아직 입금 계좌가 정해지지 않았어요. 선생님(서버장)께 "
                                 "알려 주세요"}), 400
    try:
        order = payments.add(user, plan)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    data = billing_payload(user)
    data["order"] = order
    return jsonify(data), 201


@app.post("/api/billing/check")
@login_required
def post_billing_check(user):
    """지금 결제됐는지 다시 물어본다 (결제창을 닫고 돌아왔을 때)."""
    done = settle(user)
    data = billing_payload(user)
    data["applied"] = [o["id"] for o in done]
    return jsonify(data)


@app.post("/api/billing/cancel/<order_id>")
@login_required
def post_billing_cancel(user, order_id):
    order = payments.find(order_id)
    if not order or order.get("user") != user:
        return jsonify({"error": "없는 주문입니다"}), 404
    if order.get("status") != "pending":
        return jsonify({"error": "이미 끝난 주문입니다"}), 400
    payments.update(order_id, status="canceled")
    return jsonify(billing_payload(user))


@app.post("/api/billing/auto-renew")
@login_required
def post_auto_renew(user):
    """기간이 끝나면 자동으로 다시 결제할지 정한다."""
    body = json_body()
    plan = body.get("plan")
    if plan is not None and (not isinstance(plan, str)
                             or plan not in PLAN_KEYS):
        return jsonify({"error": "없는 상품입니다"}), 400
    try:
        users.set_renew(user, body.get("on"), plan)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(billing_payload(user))


@app.post("/api/billing/webhook")
def post_billing_webhook():
    """결제사가 결제되자마자 알려 주는 자리 (로그인 없이 부릅니다).

    서버를 인터넷에 올렸을 때만 쓸 수 있습니다. 집 PC에서 돌릴 때는 결제사가
    여기까지 닿지 못하므로 위의 조회(settle)가 대신합니다.

    결제사를 붙일 때 할 일이 두 가지 있습니다.
      1. 이 알림이 정말 그 결제사가 보낸 것인지 서명을 확인한다
      2. 주문번호와 금액이 우리 기록과 같은지 확인한다
    확인 전에는 아무것도 반영하지 않습니다.
    """
    if PAYMENT_PROVIDER == "manual":
        return jsonify({"error": "결제사를 정하지 않았습니다"}), 503

    body = json_body()
    order = payments.find(body.get("orderId") or "")
    if not order:
        return jsonify({"error": "없는 주문입니다"}), 404

    # 여기에 결제사 서명 확인을 적습니다. 확인이 되기 전에는 돌려보냅니다.
    verified = False
    if not verified:
        return jsonify({"error": "확인하지 못했습니다"}), 400

    apply_payment(order, body.get("paymentKey"))
    return jsonify({"ok": True})
