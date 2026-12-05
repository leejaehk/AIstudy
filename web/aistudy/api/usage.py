# -*- coding: utf-8 -*-
"""오늘 사용횟수 API"""

from flask import jsonify

from aistudy.limits import over_limit, usage_payload
from aistudy.server import CARD_KEYS, app, login_required
from aistudy.stores import usage


@app.get("/api/usage")
@login_required
def get_usage(user):
    return jsonify(usage_payload(user))


@app.post("/api/usage/<key>")
@login_required
def post_usage(user, key):
    if key not in CARD_KEYS:
        return jsonify({"error": "없는 카드입니다"}), 404
    full = over_limit(user, key)
    if full:
        return jsonify({"error": full, "usage": usage_payload(user)}), 429
    usage.add(user, key)
    return jsonify(usage_payload(user))


# 예전에는 /api/reset-usage 로 오늘 사용횟수를 0으로 되돌릴 수 있었는데,
# 로그인한 누구나 부를 수 있어서 비회원이 하루 한도를 마음대로 없앨 수 있었다.
# 화면에서도 쓰지 않으므로 없앴다. 횟수는 날짜가 바뀌면 저절로 새로 시작한다.
