# -*- coding: utf-8 -*-
"""하루 한도 규칙 — 과목마다 몇 번, 비회원 한도, 오늘 사용횟수 묶음"""

import datetime

from aistudy.config import (
    ASK_DAILY_LIMIT,
    GUEST_SOLVE_LIMIT,
    MAKE_DAILY_LIMIT,
    SUBJECT_LIMIT,
    quiz_key,
)
from aistudy.storage import today_str
from aistudy.stores import subjects, usage, users


# --- 오늘 사용횟수 API --------------------------------------------------------

def user_subjects(user):
    row = users.get(user) or {}
    return subjects.all(user, row.get("level"))


def usage_payload(user):
    """홈 카드는 모든 과목의 문제 풀기 횟수를 합쳐서 센다.

    학습 계획 체크는 반영하지 않는다.
    """
    counts = usage.read(user)
    free = users.is_member(user)      # 회원·관리자는 한도가 없다
    mine = user_subjects(user)
    solved = sum(v for k, v in counts.items() if k.startswith("quiz:"))
    goal = None                          # 아래에서 과목별로 실제 한도를 더한다

    def one(s):
        used = counts.get(quiz_key(s["id"]), 0)
        limit = solve_limit(user, s, member=free)
        endless = limit == 0
        return {**s, "used": used, "limit": limit, "own_limit": s["limit"],
                "left": None if endless else max(0, limit - used)}

    rows = [one(s) for s in mine]
    # 홈 화면의 목표: 과목마다 실제로 풀 수 있는 횟수를 더한다. 비회원이 999로
    # 적어 두어도 5번이다. 무제한(0)인 과목은 스스로 정한 횟수(없으면 기본)로 센다.
    goal = sum(r["limit"] or r["own_limit"] or SUBJECT_LIMIT for r in rows) or 1
    state = users.member_state(users.get(user))
    tomorrow = datetime.date.today() + datetime.timedelta(days=1)
    return {
        "date": today_str(),
        "reset_at": datetime.datetime.combine(
            tomorrow, datetime.time.min).timestamp(),   # 횟수가 새로 시작되는 때
        "counts": counts,
        "unlimited": free,
        "member": free,
        "admin": users.is_admin(user),
        "member_until": state["until"],
        "member_left": state["left"],
        "ask_limit": None if free else ASK_DAILY_LIMIT,
        "ask_used": counts.get("ask", 0),
        "make_limit": None if (free or not MAKE_DAILY_LIMIT)
                      else MAKE_DAILY_LIMIT,
        "make_used": counts.get("make", 0),
        "subjects": rows,
        "done": min(goal, solved),
        "goal": goal,
    }


def over_limit(user, key, limit=None):
    """하루 한도를 다 썼으면 안내 문구, 아니면 None.

    limit 을 주지 않으면 AI 질문 한도로 본다. 0 이면 무제한.
    """
    if users.is_member(user):        # 회원·관리자는 한도가 없다
        return None
    if limit is None:
        limit = ASK_DAILY_LIMIT
    if limit == 0 or usage.count(user, key) < limit:
        return None
    return (f"비회원은 오늘 {limit}번까지만 쓸 수 있어요. "
            f"내일 다시 하거나 회원이 되어 주세요")


def solve_limit(user, subject_row, member=None):
    """이 과목에서 오늘 실제로 풀 수 있는 횟수. 0 이면 무제한.

    회원·관리자는 무제한입니다. 비회원은 '과목 편집'에서 정한 값을 쓰되,
    아무리 크게 잡아도 GUEST_SOLVE_LIMIT 을 넘지 못합니다. 스스로 더 낮게
    두는 것은 그대로 지켜집니다 — 자기가 정한 목표까지 막을 이유는 없으니까요.
    """
    if member is None:
        member = users.is_member(user)
    if member:
        return 0                       # 무제한
    mine = (subject_row or {}).get("limit", SUBJECT_LIMIT)
    if not mine:                       # 스스로 무제한으로 둔 경우
        return GUEST_SOLVE_LIMIT
    return min(mine, GUEST_SOLVE_LIMIT)
