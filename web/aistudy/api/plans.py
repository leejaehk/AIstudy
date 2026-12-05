# -*- coding: utf-8 -*-
"""학습 계획 API"""

import datetime

from flask import jsonify

from aistudy.data.plans import REPEATS, REPEAT_KEYS, read_when
from aistudy.limits import user_subjects
from aistudy.server import app, json_body, login_required, text_field
from aistudy.stores import plans, stats, subjects


# --- 학습 계획 API ----------------------------------------------------------

def plans_payload(user):
    names = {sub["id"]: sub["name"] for sub in user_subjects(user)}
    row = plans.all(user)
    for item in row["items"]:
        item["subject_name"] = names.get(item.get("subject"))
    exam = row["exam"]
    if exam and exam.get("date"):
        left = (datetime.date.fromisoformat(exam["date"])
                - datetime.date.today()).days
        exam = {**exam, "days_left": left}
    return {"exam": exam, "items": row["items"], "repeats": REPEATS}


@app.get("/api/plans")
@login_required
def get_plans(user):
    return jsonify(plans_payload(user))


@app.post("/api/plans")
@login_required
def post_plan(user):
    body = json_body()
    text = text_field(body, "text")
    if not text:
        return jsonify({"error": "내용을 입력해 주세요"}), 400
    when, err = read_when(body)
    if err:
        return jsonify({"error": err}), 400
    start, end = when
    subject = body.get("subject") or None
    if subject and (not isinstance(subject, str)
                    or not subjects.find(user, subject)):
        return jsonify({"error": "없는 과목입니다"}), 400
    repeat = body.get("repeat") or ""
    if not isinstance(repeat, str) or repeat not in REPEAT_KEYS:
        return jsonify({"error": "반복은 골라 둔 것 중에서 정해 주세요"}), 400
    try:
        plans.add(user, text, start, end, subject, repeat)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(plans_payload(user)), 201


@app.patch("/api/plans/<item_id>")
@login_required
def patch_plan(user, item_id):
    body = json_body()
    text = body.get("text")
    if text is not None:
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            return jsonify({"error": "내용을 입력해 주세요"}), 400

    start = end = ...
    if {"time", "end"} & body.keys():
        when, err = read_when(body, plans.find(user, item_id))
        if err:
            return jsonify({"error": err}), 400
        start, end = when

    subject = ...
    if "subject" in body:
        subject = body["subject"] or None
        if subject and (not isinstance(subject, str)
                        or not subjects.find(user, subject)):
            return jsonify({"error": "없는 과목입니다"}), 400

    repeat = ...
    if "repeat" in body:
        repeat = body["repeat"] or ""
        if not isinstance(repeat, str) or repeat not in REPEAT_KEYS:
            return jsonify({"error": "반복은 골라 둔 것 중에서 정해 주세요"}), 400

    done = body.get("done")
    if done is not None and not isinstance(done, bool):
        return jsonify({"error": "끝냈는지는 예/아니오로 보내 주세요"}), 400
    changed = plans.update(user, item_id, text=text, time=start, end=end,
                           done=done, subject=subject, repeat=repeat)
    if changed is None:
        return jsonify({"error": "없는 계획입니다"}), 404
    if changed["newly_done"]:
        stats.add(user, planned=1)      # 계획 하나를 해냈다 (오늘 처음일 때만)
    return jsonify(plans_payload(user))


@app.delete("/api/plans/<item_id>")
@login_required
def delete_plan(user, item_id):
    if not plans.remove(user, item_id):
        return jsonify({"error": "없는 계획입니다"}), 404
    return jsonify(plans_payload(user))
