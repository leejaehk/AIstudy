# -*- coding: utf-8 -*-
"""과목 API — 과목 보기·추가·이름과 하루 횟수 바꾸기·지우기"""

from flask import jsonify, request

from aistudy.data.quiz import ETC_NAME
from aistudy.limits import usage_payload, user_subjects
from aistudy.server import app, login_required
from aistudy.stores import quiz, subjects


# --- 과목 API ---------------------------------------------------------------
#
# 과목은 사람마다 다릅니다. 고등학교 선택과목처럼 과학이 물리학·화학으로
# 갈라지는 경우, 여기서 이름을 바꾸거나 새 과목을 추가하면 됩니다.
# 잘 모르겠는 문제는 '기타'에 넣어 두었다가 나중에 옮길 수 있습니다.

def subjects_payload(user):
    return {"items": user_subjects(user), "usage": usage_payload(user)}


@app.get("/api/subjects")
@login_required
def get_subjects(user):
    return jsonify(subjects_payload(user))


@app.post("/api/subjects")
@login_required
def post_subject(user):
    body = request.get_json(silent=True) or {}
    try:
        subjects.add(user, body.get("name"), body.get("limit"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(subjects_payload(user)), 201


@app.patch("/api/subjects/<subject_id>")
@login_required
def patch_subject(user, subject_id):
    body = request.get_json(silent=True) or {}
    try:
        row = subjects.update(user, subject_id, body.get("name"),
                              body.get("limit"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    if row is None:
        return jsonify({"error": "없는 과목입니다"}), 404
    return jsonify(subjects_payload(user))


@app.delete("/api/subjects/<subject_id>")
@login_required
def delete_subject(user, subject_id):
    mine = user_subjects(user)
    if len(mine) <= 1:
        return jsonify({"error": "과목을 하나는 남겨 주세요"}), 400

    # 지우는 과목에 문제가 있으면 '기타'로 옮긴다 (없으면 만든다)
    spare = next((s for s in mine if s["name"] == ETC_NAME
                  and s["id"] != subject_id), None)
    if spare is None:
        spare = subjects.add(user, ETC_NAME)
    moved = quiz.move_subject(user, subject_id, spare["id"])

    if subjects.remove(user, subject_id) is None:
        return jsonify({"error": "없는 과목입니다"}), 404
    data = subjects_payload(user)
    data["moved"] = moved
    data["moved_to"] = spare["name"]
    return jsonify(data)
