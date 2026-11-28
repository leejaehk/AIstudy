# -*- coding: utf-8 -*-
"""공부 기록 API"""

import datetime

from flask import jsonify

from aistudy.limits import user_subjects
from aistudy.server import app, login_required
from aistudy.stores import stats, subjects


# --- 공부 기록 API ----------------------------------------------------------

STATS_DAYS = 14        # 막대그래프로 보여 줄 날수
STATS_RANGE = 30       # 정답률·약점을 볼 기간


def blank_day():
    return {"solved": 0, "correct": 0, "reviewed": 0,
            "made": 0, "asked": 0, "planned": 0, "minutes": 0}


def sum_days(days, since):
    """since 이후의 기록을 모두 더한다."""
    total = blank_day()
    for day, row in days.items():
        if day < since:
            continue
        for key in total:
            total[key] += row.get(key, 0)
    return total


def rate(correct, solved):
    return round(correct / solved * 100) if solved else None


def stats_payload(user):
    days = stats.all(user)
    today = datetime.date.today()

    def ago(n):
        return (today - datetime.timedelta(days=n)).isoformat()

    # 최근 며칠간의 막대그래프 — 기록이 없는 날은 0으로 채운다
    bars = []
    for n in range(STATS_DAYS - 1, -1, -1):
        day = ago(n)
        row = days.get(day, {})
        bars.append({"date": day,
                     "solved": row.get("solved", 0),
                     "correct": row.get("correct", 0)})

    # 과목별 — 약한 과목이 앞으로 오게
    per = {}
    for day, row in days.items():
        if day < ago(STATS_RANGE - 1):
            continue
        for sid, one in (row.get("subjects") or {}).items():
            here = per.setdefault(sid, {"solved": 0, "correct": 0})
            here["solved"] += one.get("solved", 0)
            here["correct"] += one.get("correct", 0)

    names = {sub["id"]: sub["name"] for sub in user_subjects(user)}
    subjects = [{"id": sid, "name": names.get(sid, "지운 과목"),
                 "solved": v["solved"], "correct": v["correct"],
                 "rate": rate(v["correct"], v["solved"])}
                for sid, v in per.items() if v["solved"]]
    subjects.sort(key=lambda x: (x["rate"], -x["solved"]))

    week = sum_days(days, ago(6))
    month = sum_days(days, ago(STATS_RANGE - 1))
    return {
        "today": {**blank_day(), **{k: v for k, v in
                                    days.get(today.isoformat(), {}).items()
                                    if k != "subjects"}},
        "week": week,
        "month": month,
        "week_rate": rate(week["correct"], week["solved"]),
        "month_rate": rate(month["correct"], month["solved"]),
        "streak": stats.streak(user),
        "bars": bars,
        "subjects": subjects,
        "range": STATS_RANGE,
        "studied_days": len([d for d in days if d >= ago(STATS_RANGE - 1)]),
    }


@app.get("/api/stats")
@login_required
def get_stats(user):
    return jsonify(stats_payload(user))
