# -*- coding: utf-8 -*-
"""AI에게 질문 API"""

from flask import jsonify, request

from aistudy.limits import over_limit, usage_payload
from aistudy.server import app, login_required
from aistudy.stores import asks, stats, usage


# --- AI에게 질문 API --------------------------------------------------------
#
# 글을 실제로 써서 보낼 때만 횟수가 오릅니다. 빈 칸으로는 오르지 않습니다.

def asks_payload(user):
    return {"items": asks.all(user), "usage": usage_payload(user)}


@app.get("/api/asks")
@login_required
def get_asks(user):
    return jsonify(asks_payload(user))


@app.post("/api/asks")
@login_required
def post_ask(user):
    body = request.get_json(silent=True) or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"error": "질문을 입력해 주세요"}), 400

    full = over_limit(user, "ask")
    if full:
        return jsonify({"error": full, **asks_payload(user)}), 429

    asks.add(user, text)
    usage.add(user, "ask")   # 글을 보낸 이번 한 번만 센다
    stats.add(user, asked=1)
    return jsonify(asks_payload(user)), 201


@app.delete("/api/asks/<item_id>")
@login_required
def delete_ask(user, item_id):
    if not asks.remove(user, item_id):
        return jsonify({"error": "없는 질문입니다"}), 404
    return jsonify(asks_payload(user))
