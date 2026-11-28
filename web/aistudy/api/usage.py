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


@app.post("/api/reset-usage")   # /api/usage/<key> 와 겹치지 않게 따로 둔다
@login_required
def post_usage_reset(user):
    usage.reset(user)
    return jsonify(usage_payload(user))
