# -*- coding: utf-8 -*-
"""오늘 사용횟수 API"""

from flask import jsonify

from aistudy.limits import usage_payload
from aistudy.server import app, login_required
from aistudy.stores import payments, users


@app.get("/api/usage")
@login_required
def get_usage(user):
    # 홈 화면을 열 때마다 불린다. 결제를 확인하고 자동 갱신 주문을 만드는 일도
    # 여기서 한다 (예전에는 결제 화면을 열 때만 해서, 안 열면 갱신되지 않았다).
    from aistudy.api.billing import auto_renew_if_due, settle
    auto_renew_if_due(user)
    settle(user)
    data = usage_payload(user)
    if users.is_admin(user):
        # 관리자 홈에 '입금 확인할 주문 N개' 를 띄운다
        data["pending_orders"] = len(payments.pending())
    return jsonify(data)


# 예전에는 /api/usage/<카드> 로 카드마다 횟수를 셌지만 화면에서 쓰지 않아 없앴다.
# 예전에는 /api/reset-usage 로 오늘 사용횟수를 0으로 되돌릴 수 있었는데,
# 로그인한 누구나 부를 수 있어서 비회원이 하루 한도를 마음대로 없앨 수 있었다.
# 화면에서도 쓰지 않으므로 없앴다. 횟수는 날짜가 바뀌면 저절로 새로 시작한다.
