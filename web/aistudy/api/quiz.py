# -*- coding: utf-8 -*-
"""문제 풀기 / 오답 노트 / 찾기 / 여러 개 넣기 API"""

import datetime
import re

from flask import jsonify, request

from aistudy.config import MAKE_DAILY_LIMIT, REVIEW_STEPS, quiz_key
from aistudy.data.plans import valid_date
from aistudy.data.quiz import ETC_NAME, guess_subject
from aistudy.limits import (
    over_limit,
    solve_limit,
    usage_payload,
    user_subjects,
)
from aistudy.server import app, json_body, login_required, text_field
from aistudy.stores import plans, quiz, stats, subjects, usage, users


# --- 문제 풀기 / 오답 노트 API ----------------------------------------------
#
# 두 화면이 같은 목록을 봅니다. 문제를 틀리면 wrong 이 켜지고, 그 문제가
# 오답 노트에 나타납니다. 오답 노트에서 다시 풀어 맞히면 wrong 이 꺼집니다.

def effective_main(user, item):
    """이 문제의 '주된 과목'. 정해 두지 않았고 기타에 있으면 글을 보고 짐작한다."""
    if item.get("main"):
        return item["main"]
    here = subjects.find(user, item.get("subject")) or {}
    if here.get("name") != ETC_NAME:
        return None                        # 과목을 골라 넣었으면 그대로 존중
    text = " ".join(filter(None, [item.get("question"), item.get("answer"),
                                  item.get("note")]))
    found = guess_subject(text, user_subjects(user))
    return found["id"] if found else None


def charge_order(user, item):
    """어느 과목의 횟수를 올릴지 순서대로.

    주된 과목이 먼저이고, 그 과목을 오늘 다 썼으면 보관해 둔 과목으로 넘어갑니다.
    두 과목이 섞인 문제라도 한 번에 한 과목만 셉니다.
    """
    order = []
    for key in (effective_main(user, item), item.get("subject")):
        if key and key not in order:
            order.append(key)
    return order


def pick_charged_subject(user, item):
    """실제로 횟수를 올릴 과목을 고른다. 못 고르면 (None, 안내문)."""
    last = None
    for key in charge_order(user, item):
        row = subjects.find(user, key)
        if row is None:
            continue
        last = over_limit(user, quiz_key(key), solve_limit(user, row))
        if last is None:
            return key, None
    return None, last or "오늘은 이 문제를 풀 수 없어요"


def review_info(item):
    """이 문제를 언제 다시 볼지. 오답 노트에 있는 문제에만 붙습니다."""
    if not item.get("wrong"):
        return item
    # 복습 기능이 생기기 전에 틀린 문제는 오늘부터 본다
    due = item.get("due") or datetime.date.today().isoformat()
    left = (datetime.date.fromisoformat(due) - datetime.date.today()).days
    return {**item, "due": due, "due_in": left, "due_today": left <= 0,
            "stage": item.get("stage", 0), "steps": len(REVIEW_STEPS)}


def sort_wrong(items):
    """오늘 볼 것을 맨 위로, 그다음 가까운 날짜 순."""
    return sorted(items, key=lambda i: (i["due_in"], -i.get("misses", 0)))


def solved_state(item):
    """푼 문제가 지금 어떤 상태인지.

      wrong — 마지막에 틀림 (오답 노트에 있는 것)
      fixed — 틀렸다가 다시 풀어서 맞힘
      clean — 한 번도 안 틀리고 맞힘
    """
    if item.get("wrong"):
        return "wrong"
    return "fixed" if item.get("misses") else "clean"


STATE_NAMES = {"wrong": "오답", "fixed": "다시 맞힘", "clean": "한 번에 맞힘"}


def done_list(user, every, names):
    """한 번이라도 푼 문제를 상태와 함께 모은다.

    오답 노트를 '푼 문제를 모아 보는 곳' 으로 쓰기 위한 것. 아직 안 푼 문제는
    넣지 않습니다.
    """
    나온것 = []
    for item in every:
        if not (item.get("tries") or item.get("wrong")):
            continue                     # 아직 한 번도 안 풀었다
        상태 = solved_state(item)
        줄 = review_info(item) if 상태 == "wrong" else dict(item)
        줄["state"] = 상태
        줄["state_name"] = STATE_NAMES[상태]
        줄["subject_name"] = names.get(item.get("subject"), "지운 과목")
        줄["main_name"] = names.get(item.get("main"))
        줄.setdefault("due_in", None)
        줄.setdefault("due_today", False)
        줄.setdefault("stage", item.get("stage", 0))
        줄.setdefault("steps", len(REVIEW_STEPS))
        줄["last_at"] = item.get("last_at")
        줄["tries"] = item.get("tries", 0)
        줄["misses"] = item.get("misses", 0)
        나온것.append(줄)

    # 먼저 최근에 푼 순으로 늘어놓고,
    나온것.sort(key=lambda i: i.get("last_at") or "", reverse=True)
    # 그 순서를 지키면서 오답을 맨 위로, 오답끼리는 오늘 볼 것부터
    차례 = {"wrong": 0, "fixed": 1, "clean": 2}
    나온것.sort(key=lambda i: (차례[i["state"]],
                               i["due_in"] if i["state"] == "wrong" else 0))
    return 나온것


def quiz_payload(user, subject=None):
    """subject 를 주면 그 과목만, 아니면 전체를 돌려준다."""
    every = quiz.all(user)
    items = [i for i in every if i.get("subject") == subject] if subject else every
    mine = user_subjects(user)
    counts = {s["id"]: 0 for s in mine}
    wrongs = {s["id"]: 0 for s in mine}
    for item in every:
        key = item.get("subject")
        if key in counts:
            counts[key] += 1
            if item.get("wrong"):
                wrongs[key] += 1
    names = {sub["id"]: sub["name"] for sub in mine}
    wrong = sort_wrong([review_info(i) for i in every if i.get("wrong")])
    done = done_list(user, every, names)
    return {
        "subject": subject,
        "items": items,
        "wrong": wrong,                       # 오답만 (전 과목)
        "done": done,                         # 한 번이라도 푼 문제 (상태 붙여서)
        "done_counts": {
            "all": len(done),
            "wrong": sum(1 for i in done if i["state"] == "wrong"),
            "fixed": sum(1 for i in done if i["state"] == "fixed"),
            "clean": sum(1 for i in done if i["state"] == "clean"),
            "todo": len(every) - len(done),   # 아직 안 푼 문제
        },
        "states": [{"key": k, "name": v} for k, v in STATE_NAMES.items()],
        "review": {                           # 복습 — 오늘 볼 것
            "due": [i for i in wrong if i["due_today"]],
            "steps": REVIEW_STEPS,
        },
        "total": len(items),
        "by_subject": {"count": counts, "wrong": wrongs},
        "usage": usage_payload(user),
    }


@app.get("/api/quiz")
@login_required
def get_quiz(user):
    subject = request.args.get("subject") or None
    if subject and not subjects.find(user, subject):
        return jsonify({"error": "없는 과목입니다"}), 404
    return jsonify(quiz_payload(user, subject))


SEARCH_MAX = 50        # 한 번에 보여 줄 결과 수
SIMILAR_MAX = 20       # 비슷한 문제를 몇 개까지 보여 줄지

WORD_RE = re.compile(r"[가-힣]{2,}|[A-Za-z]{2,}|\d+")


def words_of(text):
    """글에서 뜻이 있을 만한 낱말만 골라 낸다."""
    return set(WORD_RE.findall((text or "").lower()))


def item_text(item):
    return " ".join([item.get("question") or "", item.get("answer") or "",
                     item.get("note") or ""])


def dress(item, names):
    """화면에 보낼 꼴로 다듬는다.

    복습 기능이 생기기 전에 만든 문제에는 last_at 같은 칸이 없으므로, 없으면
    없는 대로 빈 값을 넣어 화면이 걸리지 않게 한다.
    """
    return {**item,
            "subject_name": names.get(item.get("subject"), "지운 과목"),
            "main_name": names.get(item.get("main")),
            "last_at": item.get("last_at"),
            "tries": item.get("tries", 0),
            "misses": item.get("misses", 0),
            "wrong": bool(item.get("wrong"))}


def like_score(word_set, item, hint_subjects):
    """이 문제가 찾는 것과 얼마나 닮았는지. 0 이면 안 닮은 것이다.

    낱말이 겹치거나 같은 과목으로 보일 때만 '비슷하다'고 봅니다. 그렇지 않은데
    틀렸다는 이유만으로 딸려 나오면, 엉뚱한 과목 문제가 섞여 쓸모가 없습니다.
    """
    같은낱말 = word_set & words_of(item_text(item))
    점수 = len(같은낱말) * 2
    if (item.get("main") or item.get("subject")) in hint_subjects:
        점수 += 1                      # 글로 미루어 같은 과목으로 보이면
    if not 점수:
        return 0                       # 닮은 구석이 없다
    if item.get("wrong"):
        점수 += 0.5                    # 닮은 것들 중에서는 틀렸던 것을 앞으로
    return 점수


def search_quiz(user, word, only=None, day=None):
    """쌓인 문제에서 찾는다.

    날짜를 적으면 그 날 푼 것만 봅니다. 날짜가 기억나지 않아 비워 두면 낱말로
    찾고, 꼭 맞는 것이 적을 때는 **비슷한 문제**도 함께 돌려줍니다.
    아무것도 적지 않으면 최근에 푼 순서로 보여 줍니다.
    """
    names = {sub["id"]: sub["name"] for sub in user_subjects(user)}
    every = quiz.all(user)

    def 거르기(items):
        if only == "wrong":
            return [i for i in items if i.get("wrong")]
        if only:
            return [i for i in items if i.get("subject") == only]
        return items

    고른것 = 거르기(every)
    if day:
        고른것 = [i for i in 고른것 if i.get("last_at") == day]

    needle = (word or "").replace(" ", "").lower()
    if needle:
        맞는것 = [i for i in 고른것
                  if needle in item_text(i).replace(" ", "").lower()]
    else:
        맞는것 = 고른것                # 낱말 없이 날짜만, 또는 그냥 둘러보기

    맞는것.sort(key=lambda i: (i.get("last_at") or "", i.get("id")),
                reverse=True)

    # 날짜를 안 적었을 때만 비슷한 것을 찾는다 (날짜를 적었으면 그 날 것이 답)
    비슷한것 = []
    if needle and not day:
        고른 = set(words_of(word))
        hint = guess_subject(word, user_subjects(user))
        hint_subjects = {hint["id"]} if hint else set()
        이미 = {i["id"] for i in 맞는것}
        매긴것 = []
        for item in 거르기(every):
            if item["id"] in 이미:
                continue
            점수 = like_score(고른, item, hint_subjects)
            if 점수 > 0:
                매긴것.append((점수, item))
        매긴것.sort(key=lambda x: (-x[0], x[1].get("last_at") or ""))
        비슷한것 = [i for _, i in 매긴것[:SIMILAR_MAX]]

    return ([dress(i, names) for i in 맞는것],
            [dress(i, names) for i in 비슷한것])


@app.get("/api/quiz/search")
@login_required
def get_quiz_search(user):
    """쌓인 문제에서 찾기. 과목을 고르지 않아도 전체에서 찾습니다."""
    word = request.args.get("q", "")
    only = request.args.get("only") or None
    day = request.args.get("day") or None
    if only and only != "wrong" and not subjects.find(user, only):
        return jsonify({"error": "없는 과목입니다"}), 400
    if day:
        try:
            day = valid_date(day)
        except ValueError:
            return jsonify({"error": "날짜 형식이 올바르지 않습니다"}), 400

    맞는것, 비슷한것 = search_quiz(user, word, only, day)
    return jsonify({
        "q": word,
        "only": only,
        "day": day,
        "total": len(맞는것),
        "items": 맞는것[:SEARCH_MAX],
        "more": max(0, len(맞는것) - SEARCH_MAX),
        "similar": 비슷한것,
    })


@app.post("/api/quiz")
@login_required
def post_quiz(user):
    body = json_body()
    subject = body.get("subject")
    question = text_field(body, "question")
    answer = text_field(body, "answer")
    row = users.get(user) or {}
    if not subjects.find(user, subject):
        return jsonify({"error": "과목을 골라 주세요"}), 400
    if not question:
        return jsonify({"error": "문제를 입력해 주세요"}), 400
    if not answer:
        return jsonify({"error": "정답을 입력해 주세요"}), 400
    main = body.get("main") or None
    if main and not subjects.find(user, main):
        return jsonify({"error": "없는 과목입니다"}), 400

    full = over_limit(user, "make", MAKE_DAILY_LIMIT)
    if full:
        return jsonify({"error": full, **quiz_payload(user, subject)}), 429

    note = text_field(body, "note")
    guessed = None
    here = subjects.find(user, subject) or {}
    if not main and here.get("name") == ETC_NAME:
        # 과목을 모르고 기타에 넣은 경우 — 글을 보고 짐작해 둔다
        found = guess_subject(" ".join([question, answer, note]),
                              user_subjects(user))
        if found:
            main = found["id"]
            guessed = found["name"]

    try:
        quiz.add(user, subject, question, answer, note,
                 row.get("level"), row.get("grade"), main)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    usage.add(user, "make")          # 만든 이번 한 번을 센다
    stats.add(user, made=1)
    data = quiz_payload(user, subject)
    data["guessed"] = guessed        # 화면에 '○○로 짐작했어요' 를 띄우기 위해
    return jsonify(data), 201


BULK_MAX_LINES = 100      # 한 번에 받을 줄 수


def read_bulk(text):
    """여러 줄을 문제로 읽는다.

        3의 제곱은? / 9
        물의 화학식은? / H2O / 수소 둘에 산소 하나
        2+2 , 4
        광합성이란? 	 식물이 빛으로 양분을 만드는 일

    가르는 글자는 ` / `, 쉼표, 탭 어느 것이나 됩니다. 빈 줄과 `#` 로 시작하는
    줄은 넘어갑니다. 읽은 것과 못 읽은 줄을 함께 돌려줍니다.
    """
    rows, bad = [], []
    if not isinstance(text, str):
        text = ""
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if len(rows) >= BULK_MAX_LINES:
            bad.append({"line": no, "text": line[:40],
                        "why": f"한 번에 {BULK_MAX_LINES}줄까지만 돼요. "
                               f"이 줄부터는 넣지 않았어요"})
            break

        # 띄어 쓴 ' / ' 를 먼저 본다. 그래야 '1/2 + 1/2 = ? / 1' 이나
        # '속도의 단위는? / m/s' 처럼 문제·정답 안의 / 가 갈리지 않는다.
        # 앞의 두 번만 가르므로 해설 안의 / 나 쉼표는 그대로 남는다.
        parts = None
        for sep in (" / ", "	", "/", ","):
            if sep in line:
                parts = [p.strip() for p in line.split(sep, 2)]
                break
        if not parts or len(parts) < 2 or not parts[0] or not parts[1]:
            bad.append({"line": no, "text": line[:40],
                        "why": "문제와 정답을 / 로 나눠 주세요"})
            continue
        rows.append({"question": parts[0], "answer": parts[1],
                     "note": (parts[2] if len(parts) > 2 else "") or None,
                     "line": no})          # 못 넣었을 때 몇 번째 줄인지 알려 주려고
    return rows, bad


@app.post("/api/quiz/bulk")
@login_required
def post_quiz_bulk(user):
    """여러 줄을 한 번에 문제로 넣는다. 만들기 한도만큼만 들어갑니다."""
    body = json_body()
    subject = body.get("subject")
    if not subjects.find(user, subject):
        return jsonify({"error": "과목을 골라 주세요"}), 400

    rows, bad = read_bulk(body.get("text"))
    if not rows and not bad:
        return jsonify({"error": "넣을 문제가 없어요"}), 400

    # 오늘 몇 개까지 더 만들 수 있는지 (회원·관리자는 제한 없음)
    room = None
    if MAKE_DAILY_LIMIT and not users.is_member(user):
        room = max(0, MAKE_DAILY_LIMIT - usage.count(user, "make"))
        if room == 0:
            return jsonify({"error": over_limit(user, "make", MAKE_DAILY_LIMIT),
                            **quiz_payload(user, subject)}), 429

    row = users.get(user) or {}
    here = subjects.find(user, subject) or {}
    added, guessed = 0, {}
    for at, one in enumerate(rows):
        if room is not None and added >= room:
            bad.append({"line": one["line"], "text": one["question"][:40],
                        "why": "오늘 몫을 다 써서 넣지 못했어요"})
            continue
        main = None
        if here.get("name") == ETC_NAME:
            found = guess_subject(" ".join(
                [one["question"], one["answer"], one["note"] or ""]),
                user_subjects(user))
            if found:
                main = found["id"]
                guessed[found["name"]] = guessed.get(found["name"], 0) + 1
        try:
            quiz.add(user, subject, one["question"], one["answer"],
                     one["note"], row.get("level"), row.get("grade"), main)
        except ValueError as err:
            # 문제 수 한도에 닿았다: 이 줄과 남은 줄을 모두 알려 준다
            for rest in rows[at:]:
                bad.append({"line": rest["line"], "text": rest["question"][:40],
                            "why": str(err)})
            break
        usage.add(user, "make")
        stats.add(user, made=1)
        added += 1

    data = quiz_payload(user, subject)
    data["added"] = added
    data["skipped"] = bad
    data["guessed_counts"] = guessed
    if not added:
        data["error"] = "한 문제도 넣지 못했어요. 아래에서 줄마다 까닭을 확인해 주세요"
    return jsonify(data), 201 if added else 400


@app.patch("/api/quiz/<item_id>")
@login_required
def patch_quiz(user, item_id):
    """과목 바꾸기 / 주된 과목 정하기.

    '기타'에 넣어 둔 문제의 주된 과목을 나중에 정해 주면, 그때부터 그 과목의
    횟수가 오릅니다. 주된 과목을 오늘 다 썼으면 보관 과목으로 넘어갑니다.
    """
    body = json_body()
    subject = body.get("subject")
    if subject is not None and not subjects.find(user, subject):
        return jsonify({"error": "없는 과목입니다"}), 400

    main = ...
    if "main" in body:
        main = body["main"] or None
        if main and not subjects.find(user, main):
            return jsonify({"error": "없는 과목입니다"}), 400

    if quiz.set_subject(user, item_id, subject, main) is None:
        return jsonify({"error": "없는 문제입니다"}), 404
    return jsonify(quiz_payload(user, request.args.get("subject") or None))


@app.delete("/api/quiz/<item_id>")
@login_required
def delete_quiz(user, item_id):
    item = quiz.find(user, item_id)
    if item is None or not quiz.remove(user, item_id):
        return jsonify({"error": "없는 문제입니다"}), 404
    return jsonify(quiz_payload(user, request.args.get("subject") or None))


@app.post("/api/quiz/<item_id>/grade")
@login_required
def post_grade(user, item_id):
    """채점. 복습(틀린 문제 다시 풀기)은 횟수를 세지 않는다.

    복습인지는 화면 말을 믿지 않고 서버가 정합니다 — 지금 오답 노트에 들어
    있는(마지막에 틀린) 문제를 다시 푸는 것이면 복습입니다. 틀린 것을 다시
    보는 일에 한도를 걸면 공부를 막는 셈이라, 이것만은 언제나 열어 둡니다.
    """
    item = quiz.find(user, item_id)
    if item is None:
        return jsonify({"error": "없는 문제입니다"}), 404

    subject = item.get("subject")
    review = bool(item.get("wrong"))       # 오답 노트에 있는 문제 = 복습

    charge = None
    if not review:
        charge, full = pick_charged_subject(user, item)
        if charge is None:
            return jsonify({"error": full,
                            "quiz": quiz_payload(user, subject),
                            "usage": usage_payload(user)}), 429

    body = json_body()
    result = quiz.grade(user, item_id, body.get("given"))
    if result is None:
        return jsonify({"error": "없는 문제입니다"}), 404

    main = effective_main(user, item) or subject
    stats.add(user, subject=main, solved=1,
              correct=1 if result["correct"] else 0,
              reviewed=1 if review else 0)

    # 계획에 이 과목을 적어 두었으면 해낸 것으로 표시한다
    done = plans.check_subject(user, main) or plans.check_subject(user, subject)
    if done:
        stats.add(user, planned=1)
        result["plan_done"] = done.get("text")

    if charge:
        usage.add(user, quiz_key(charge))   # 그 과목의 오늘 사용횟수가 오른다
        row = subjects.find(user, charge) or {}
        result["charged"] = {"id": charge, "name": row.get("name")}
    else:
        result["charged"] = None
    result["review"] = review              # 화면에 '복습은 횟수에 안 들어가요'
    result["usage"] = usage_payload(user)
    result["quiz"] = quiz_payload(user, subject)
    return jsonify(result)
