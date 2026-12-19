# -*- coding: utf-8 -*-
"""시험까지 계획 자동으로 짜기 / 시간 재기 / 시험일 API"""

import datetime

from flask import jsonify, request

from aistudy.api.plans import plans_payload
from aistudy.api.quiz import effective_main
from aistudy.api.stats import stats_payload
from aistudy.data.plans import valid_date, valid_time
from aistudy.data.quiz import ETC_NAME
from aistudy.limits import user_subjects
from aistudy.server import app, json_body, login_required, text_field
from aistudy.stores import plans, quiz, stats


# --- 시험까지 계획 자동으로 짜기 ---------------------------------------------

AUTO_MIN_MINUTES = 20      # 한 과목에 이보다 짧게는 주지 않는다
AUTO_SLOT = 35             # 한 과목에 이만큼은 주도록 과목 수를 줄인다
AUTO_STEP = 5              # 시간은 5분 단위로 끊는다


def weak_weights(user, mine):
    """과목마다 얼마나 손이 가는지. 클수록 시간을 더 준다.

    정답률이 낮을수록, 오답이 많을수록 무겁게 봅니다. 아직 푼 적이 없는 과목은
    가운데쯤(1.0)으로 두어 골고루 들어가게 합니다.
    """
    seen = {row["id"]: row for row in stats_payload(user)["subjects"]}
    wrongs = {}
    for item in quiz.all(user):
        if item.get("wrong"):
            key = effective_main(user, item) or item.get("subject")
            wrongs[key] = wrongs.get(key, 0) + 1

    out = {}
    for sub in mine:
        row = seen.get(sub["id"])
        if row and row["solved"]:
            # 정답률 100% → 0.4, 50% → 1.0, 0% → 1.6
            weight = 0.4 + (100 - row["rate"]) / 100 * 1.2
        else:
            weight = 1.0                      # 아직 풀어 본 적 없는 과목
        weight += min(wrongs.get(sub["id"], 0), 20) * 0.03   # 오답이 많으면 더
        out[sub["id"]] = round(weight, 3)
    return out


def split_minutes(total, weights, keys):
    """전체 시간을 무게대로 나눈다. 합이 정확히 total 이 되게 한다.

    먼저 과목마다 최소 시간을 똑같이 주고, 남는 시간만 무게대로 나눕니다.
    시간이 모자라면 무거운(약한) 과목부터 몇 개만 넣습니다.
    """
    keys = [k for k in keys if weights.get(k)]
    if not keys or total < AUTO_MIN_MINUTES:
        return {}
    # 하루에 너무 많은 과목을 건드리면 다 최소 시간만 받아서, 약한 과목에
    # 시간을 더 준다는 뜻이 사라진다. 그래서 과목 수를 줄이고 약한 것부터 넣는다.
    room = max(1, int(total // AUTO_SLOT))
    keys = sorted(keys, key=lambda k: -weights[k])[:room]

    got = {k: AUTO_MIN_MINUTES for k in keys}
    spare = total - AUTO_MIN_MINUTES * len(keys)
    sum_w = sum(weights[k] for k in keys)

    used = 0
    for key in keys:
        share = int(spare * weights[key] / sum_w // AUTO_STEP) * AUTO_STEP
        got[key] += share
        used += share
    got[keys[0]] += spare - used          # 남은 자투리는 가장 약한 과목에
    return got


def add_minutes(clock, minutes):
    hour, minute = (int(x) for x in clock.split(":"))
    total = (hour * 60 + minute + minutes) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def auto_share(user, total):
    """하루 시간을 과목별로 어떻게 나눌지 추천한다 (저장은 하지 않는다)."""
    mine = [s for s in user_subjects(user) if s["name"] != ETC_NAME]
    if not mine:
        return None, None, "과목이 없어요"
    weights = weak_weights(user, mine)
    share = split_minutes(total, weights, [s["id"] for s in mine])
    if not share:
        return None, None, "시간이 너무 짧아요"

    rates = {row["id"]: row["rate"]
             for row in stats_payload(user)["subjects"]}
    names = {s["id"]: s["name"] for s in mine}
    나눔 = [{"id": key, "name": names[key], "minutes": share[key],
             "weight": weights[key], "rate": rates.get(key)}
            for key in sorted(share, key=lambda k: -weights[k])]
    쉬는것 = [{"id": s["id"], "name": s["name"], "minutes": 0,
               "weight": weights[s["id"]], "rate": rates.get(s["id"])}
              for s in mine if s["id"] not in share]
    return 나눔, 쉬는것, None


@app.get("/api/plans/auto/suggest")
@login_required
def get_auto_suggest(user):
    """하루 몇 분을 어느 과목에 줄지 미리 보여 준다. 사람이 고쳐도 된다."""
    try:
        total = int(request.args.get("minutes", 120))
    except ValueError:
        return jsonify({"error": "하루에 몇 분 할지 정해 주세요"}), 400
    if not AUTO_MIN_MINUTES <= total <= 720:
        return jsonify({"error": f"하루 공부 시간은 {AUTO_MIN_MINUTES}분에서 "
                                 f"12시간 사이로 정해 주세요"}), 400
    나눔, 쉬는것, 잘못 = auto_share(user, total)
    if 잘못:
        return jsonify({"error": 잘못}), 400
    return jsonify({"total": total, "items": 나눔, "rest": 쉬는것,
                    "min": AUTO_MIN_MINUTES, "step": AUTO_STEP})


@app.post("/api/plans/auto")
@login_required
def post_plans_auto(user):
    """시험일까지 되풀이되는 시간표를 짠다. 약한 과목에 시간을 더 준다."""
    body = json_body()
    exam = plans.all(user, every=True)["exam"]
    if not exam or not exam.get("date"):
        return jsonify({"error": "먼저 시험일을 정해 주세요"}), 400
    left = (datetime.date.fromisoformat(exam["date"])
            - datetime.date.today()).days
    if left < 0:
        return jsonify({"error": "시험일이 이미 지났어요"}), 400

    try:
        total = int(body.get("minutes"))
    except (TypeError, ValueError):
        return jsonify({"error": "하루에 몇 분 할지 정해 주세요"}), 400
    if not AUTO_MIN_MINUTES <= total <= 720:
        return jsonify({"error": f"하루 공부 시간은 {AUTO_MIN_MINUTES}분에서 "
                                 f"12시간 사이로 정해 주세요"}), 400

    try:
        start = valid_time(body.get("start") or "19:00")
    except ValueError:
        start = None
    if not start:
        return jsonify({"error": "시작 시각이 올바르지 않습니다"}), 400
    repeat = body.get("repeat") or "daily"
    if repeat not in ("daily", "weekday"):
        return jsonify({"error": "매일 또는 평일 중에 골라 주세요"}), 400

    mine = [s for s in user_subjects(user) if s["name"] != ETC_NAME]
    if not mine:
        return jsonify({"error": "과목이 없어요"}), 400

    weights = weak_weights(user, mine)
    있는과목 = {s["id"] for s in mine}

    # 사람이 과목별 시간을 손수 정했으면 그대로 따른다.
    # 빈 값을 보낸 것도 '손수 정했다'로 본다 (조용히 추천으로 넘어가면
    # 고른 것과 다르게 짜여서 헷갈린다).
    손수 = body.get("share")
    if 손수 is not None:
        if not isinstance(손수, dict):
            return jsonify({"error": "과목별 시간이 올바르지 않습니다"}), 400
        share = {}
        for key, 분 in 손수.items():
            if key not in 있는과목:
                return jsonify({"error": "없는 과목입니다"}), 400
            try:
                분 = int(분)
            except (TypeError, ValueError):
                return jsonify({"error": "시간은 숫자로 적어 주세요"}), 400
            if 분 < 0 or 분 > 720:
                return jsonify({"error": "한 과목은 0분에서 12시간 사이로 "
                                         "정해 주세요"}), 400
            if 분:
                share[key] = 분
        if not share:
            return jsonify({"error": "적어도 한 과목은 시간을 주세요"}), 400
        합 = sum(share.values())
        if 합 > 720:
            return jsonify({"error": "하루에 12시간을 넘길 수 없어요"}), 400
        total = 합
    else:
        share = split_minutes(total, weights, [s["id"] for s in mine])
        if not share:
            return jsonify({"error": "시간이 너무 짧아요"}), 400

    # 자정을 넘기면 끝 시각이 시작보다 앞서게 된다 (23:30 + 60분 → 00:30)
    sh, sm = (int(x) for x in start.split(":"))
    if sh * 60 + sm + total >= 24 * 60:       # 딱 자정(00:00)에 끝나도 시작보다 앞선다
        return jsonify({"error": "공부가 자정을 넘겨요. 시작 시각을 앞당기거나 "
                                 "하루 시간을 줄여 주세요"}), 400

    # 계획 수 한도를 넘기면 중간에 멈춰서, 예전 계획만 지워지고 새 계획은 반만
    # 들어간다. 그래서 걷어 내기 전에 자리가 있는지 먼저 본다.
    keep = sum(1 for i in plans.all(user, every=True)["items"] if not i.get("auto"))
    if keep + len(share) > plans.MAX_ITEMS:
        return jsonify({"error": "계획이 너무 많아요. 안 쓰는 계획을 지운 뒤 "
                                 "다시 짜 주세요"}), 400

    plans.clear_auto(user)                    # 전에 짜 둔 것을 걷어 낸다
    names = {s["id"]: s["name"] for s in mine}
    clock, made = start, []
    for key in sorted(share, key=lambda k: -weights[k]):   # 약한 과목을 먼저
        minutes = share[key]
        end = add_minutes(clock, minutes)
        item = plans.add(user, f"{names[key]} {minutes}분", clock, end,
                         key, repeat, until=exam["date"], auto=True,
                         minutes=minutes)
        made.append({**item, "minutes": minutes, "name": names[key],
                     "weight": weights[key]})
        clock = end

    data = plans_payload(user)
    data["made"] = made
    data["days_left"] = left
    data["total"] = total
    data["by_hand"] = bool(손수)
    return jsonify(data), 201


@app.post("/api/plans/<item_id>/spend")
@login_required
def post_plan_spend(user, item_id):
    """이 계획으로 공부한 시간을 적는다 (시간 재기).

    계획에 적어 둔 시간을 채우면 해낸 것으로 표시하고, 공부 기록에도 남깁니다.
    """
    body = json_body()
    try:
        minutes = int(body.get("minutes"))
    except (TypeError, ValueError):
        return jsonify({"error": "잰 시간이 올바르지 않습니다"}), 400
    if not 1 <= minutes <= 24 * 60:
        return jsonify({"error": "1분에서 24시간 사이만 적을 수 있어요"}), 400

    done = plans.add_spent(user, item_id, minutes)
    if done is None:
        return jsonify({"error": "없는 계획입니다"}), 404

    stats.add(user, subject=done.get("subject"), minutes=minutes)
    if done["newly_done"]:              # 이번에 처음 채웠을 때만 센다
        stats.add(user, planned=1)

    data = plans_payload(user)
    data["spent_today"] = done["spent_today"]
    data["filled"] = done["filled"]
    data["text"] = done.get("text")
    return jsonify(data)


@app.delete("/api/plans/auto")
@login_required
def delete_plans_auto(user):
    """자동으로 짠 계획만 걷어 낸다."""
    gone = plans.clear_auto(user)
    data = plans_payload(user)
    data["removed"] = gone
    return jsonify(data)


@app.put("/api/exam")
@login_required
def put_exam(user):
    body = json_body()
    try:
        date = valid_date(body.get("date"))
    except ValueError:
        return jsonify({"error": "날짜 형식이 올바르지 않습니다"}), 400
    plans.set_exam(user, text_field(body, "title") or "시험", date)
    if date:
        # 시험일을 옮기면 '시험까지' 짜 둔 계획도 새 날짜까지만 보이게 한다
        plans.set_auto_until(user, date)
    gone = 0
    if not date:
        # 시험이 없어졌으니 '시험까지' 짜 둔 계획도 함께 치운다.
        # 직접 적은 계획은 건드리지 않는다.
        gone = plans.clear_auto(user)
    data = plans_payload(user)
    data["cleared"] = gone            # 실제로 치운 계획 수 (없으면 0)
    return jsonify(data)
