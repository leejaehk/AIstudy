# -*- coding: utf-8 -*-
"""과목 API — 과목 보기·추가·이름과 하루 횟수 바꾸기·지우기"""

from flask import jsonify

from aistudy.data.quiz import ETC_NAME
from aistudy.limits import usage_payload, user_subjects
from aistudy.server import app, json_body, login_required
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
    body = json_body()
    try:
        subjects.add(user, body.get("name"), body.get("limit"))
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    return jsonify(subjects_payload(user)), 201


@app.patch("/api/subjects/<subject_id>")
@login_required
def patch_subject(user, subject_id):
    body = json_body()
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
    """과목을 지운다. 그 과목의 문제는 '기타'로 옮긴다 (없으면 만든다).

    예전에는 '기타' 자체를 지우거나, 과목이 20개 꽉 찬 채로 지우면 서버
    오류(500)가 났다. 없는 과목인데도 '기타'를 먼저 만들어 버리기도 했다.
    """
    mine = user_subjects(user)
    target = next((s for s in mine if s["id"] == subject_id), None)
    if target is None:
        return jsonify({"error": "없는 과목입니다"}), 404
    if len(mine) <= 1:
        return jsonify({"error": "과목을 하나는 남겨 주세요"}), 400

    has_items = any(i.get("subject") == subject_id for i in quiz.all(user))
    if target["name"] == ETC_NAME and has_items:
        return jsonify({"error": "기타에 문제가 있어서 지울 수 없어요. "
                                 "문제를 다른 과목으로 옮긴 뒤 지워 주세요"}), 400

    spare = None
    if has_items:
        spare = next((s for s in mine if s["name"] == ETC_NAME
                      and s["id"] != subject_id), None)
    subjects.remove(user, subject_id)      # 먼저 지워야 '기타'를 만들 자리가 난다
    if has_items and spare is None:
        try:
            spare = subjects.add(user, ETC_NAME)
        except ValueError as err:
            return jsonify({"error": str(err)}), 400
    # 문제가 없어도 부른다: 다른 문제가 이 과목을 '주된 과목'으로 가리키고
    # 있을 수 있어서, 그 표시도 함께 지워야 한다
    moved = quiz.move_subject(user, subject_id, spare["id"] if spare else None)

    data = subjects_payload(user)
    data["moved"] = moved
    data["moved_to"] = spare["name"] if spare else None
    return jsonify(data)
