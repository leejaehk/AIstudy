# -*- coding: utf-8 -*-
"""학습 계획과 시험일 (계정별)"""

import datetime
import uuid

from aistudy.config import PLANS_PATH
from aistudy.storage import UserFile, find_by_id, today_str


# --- 학습 계획 (계정별) -------------------------------------------------------

# 계획을 얼마마다 되풀이할지
REPEATS = [
    {"key": "", "name": "반복 안 함"},
    {"key": "daily", "name": "매일"},
    {"key": "weekday", "name": "평일 (월~금)"},
    {"key": "weekly", "name": "매주 같은 요일"},
]
REPEAT_KEYS = {r["key"]: r["name"] for r in REPEATS}
WEEKDAY_NAMES = ["월", "화", "수", "목", "금", "토", "일"]


class Plans(UserFile):
    """계획 목록과 시험일을 계정마다 따로 저장.

    항목 하나는 {id, text, time, end, subject, repeat, done_at} 꼴입니다.

    되풀이하지 않는 계획은 한 번 끝내면 done_at 에 그 날짜가 남습니다.
    되풀이하는 계획은 날마다 새로 시작해야 하므로, 끝낸 날들을 done_days 에
    모아 두고 오늘이 그 안에 있는지로 봅니다.
    """

    MAX_TEXT = 60
    MAX_ITEMS = 300
    KEEP_DONE = 90        # 되풀이 계획에서 끝낸 날을 며칠치까지 남길지
    PATH = PLANS_PATH

    def _empty(self):
        return {"exam": None, "items": []}

    def _load(self, user):
        row = self._row(user)
        if row is None:
            return self._empty()
        items = row.get("items")
        return {"exam": row.get("exam"),
                "items": items if isinstance(items, list) else []}

    def _save(self, user, row):
        self._put(user, row)

    @staticmethod
    def shows_today(item, day=None):
        """이 계획을 오늘 보여 줄지."""
        day = day or datetime.date.today()
        until = item.get("until")
        if until and day.isoformat() > until:
            return False                      # 기한이 지났다 (시험이 끝났다)
        repeat = item.get("repeat") or ""
        if not repeat:
            return True                       # 되풀이 안 하면 늘 보인다
        if repeat == "daily":
            return True
        if repeat == "weekday":
            return day.weekday() < 5          # 월~금
        if repeat == "weekly":
            return day.weekday() == item.get("weekday", day.weekday())
        return True

    @staticmethod
    def done_today(item):
        if not (item.get("repeat") or ""):
            return item.get("done_at")
        return (today_str() if today_str() in (item.get("done_days") or [])
                else None)

    def all(self, user, every=False):
        """오늘 할 계획만 돌려준다. every=True 면 되풀이 설정까지 모두."""
        row = self._load(user)
        items = []
        for item in row["items"]:
            if not every and not self.shows_today(item):
                continue
            items.append({**item, "done_at": self.done_today(item),
                          "spent_today": (item.get("spent") or {}).get(
                              today_str(), 0),
                          "repeat_name": REPEAT_KEYS.get(
                              item.get("repeat") or "", ""),
                          "weekday_name": (
                              WEEKDAY_NAMES[item["weekday"]]
                              if item.get("repeat") == "weekly"
                              and item.get("weekday") is not None else None)})
        row["items"] = sort_items(items)
        return row

    def _find(self, row, item_id):
        return find_by_id(row["items"], item_id)

    def find(self, user, item_id):
        return self._find(self._load(user), item_id)

    def add(self, user, text, time=None, end=None, subject=None, repeat=None,
            until=None, auto=False, minutes=None):
        row = self._load(user)
        if len(row["items"]) >= self.MAX_ITEMS:
            raise ValueError("계획이 너무 많습니다")
        repeat = repeat or ""
        item = {
            "id": uuid.uuid4().hex[:8],
            "text": text[:self.MAX_TEXT],
            "time": time,   # 시작 시간 (HH:MM)
            "end": end,     # 끝 시간 (HH:MM)
            "subject": subject,   # 이 계획이 어느 과목인지 (없어도 됨)
            "repeat": repeat,     # "" | daily | weekday | weekly
            "weekday": (datetime.date.today().weekday()
                        if repeat == "weekly" else None),
            "until": until,       # 이 날까지만 보인다 (시험일 등). 없어도 됨
            "auto": bool(auto),   # 자동으로 짠 계획인지 (다시 짤 때 지운다)
            "minutes": minutes,   # 몇 분짜리 계획인지 (시험 계획에만 있음)
            "spent": {},          # 날짜별로 실제 공부한 분 {"2026-09-19": 22}
            "done_days": [] if repeat else None,
            "done_at": None,
        }
        row["items"].append(item)
        self._save(user, row)
        return item

    def update(self, user, item_id, text=None, time=..., end=..., done=None,
               subject=..., repeat=...):
        row = self._load(user)
        item = self._find(row, item_id)
        if item is None:
            return None
        if subject is not ...:
            item["subject"] = subject
        if text is not None:
            item["text"] = text[:self.MAX_TEXT]
        if time is not ...:
            item["time"] = time
        if end is not ...:
            item["end"] = end
        if repeat is not ...:
            repeat = repeat or ""
            item["repeat"] = repeat
            item["weekday"] = (datetime.date.today().weekday()
                               if repeat == "weekly" else None)
            if repeat and item.get("done_days") is None:
                # 되풀이로 바꾸면 오늘 끝낸 것만 이어 간다
                item["done_days"] = ([item["done_at"]]
                                     if item.get("done_at") == today_str()
                                     else [])
                item["done_at"] = None
            elif not repeat and item.get("done_days") is not None:
                # 되풀이를 끄면 오늘 끝낸 것만 이어 간다 (원래 한 번짜리면 그대로)
                item["done_at"] = (today_str() if today_str() in
                                   (item.get("done_days") or []) else None)
                item["done_days"] = None
        # 오늘 '못 함 → 해냄' 으로 바뀌었는지 (공부 기록에 한 번만 세려고)
        was_done = bool(self.done_today(item))
        if done is not None:
            self._mark(item, done)
        self._save(user, row)
        now_done = bool(self.done_today(item))
        return {**item, "done_at": self.done_today(item),
                "newly_done": now_done and not was_done}

    def _mark(self, item, done):
        """끝냈는지 표시. 되풀이 계획은 날마다 따로 센다."""
        if not (item.get("repeat") or ""):
            item["done_at"] = today_str() if done else None
            return
        days = [d for d in (item.get("done_days") or []) if d != today_str()]
        if done:
            days.append(today_str())
        item["done_days"] = sorted(days)[-self.KEEP_DONE:]

    KEEP_SPENT = 90       # 공부한 시간을 며칠치까지 남길지

    def add_spent(self, user, item_id, minutes):
        """이 계획에 오늘 공부한 시간을 더한다.

        정해 둔 시간을 채우면 해낸 것으로 표시합니다.
        """
        row = self._load(user)
        item = self._find(row, item_id)
        if item is None:
            return None
        오늘 = today_str()
        했던것 = item.get("spent") or {}
        했던것[오늘] = min(24 * 60, 했던것.get(오늘, 0) + int(minutes))
        for day in sorted(했던것)[:-self.KEEP_SPENT]:
            했던것.pop(day, None)
        item["spent"] = 했던것

        목표 = item.get("minutes")
        채움 = bool(목표) and 했던것[오늘] >= 목표
        이번에_해냄 = 채움 and not self.done_today(item)   # 이번에 처음 채웠다
        if 이번에_해냄:
            self._mark(item, True)
        self._save(user, row)
        return {**item, "done_at": self.done_today(item),
                "spent_today": 했던것[오늘], "filled": 채움,
                "newly_done": 이번에_해냄}

    def check_subject(self, user, subject):
        """그 과목의 오늘 계획 중 아직 못 한 것 하나를 해낸 것으로 표시한다.

        계획에 과목을 붙여 둔 사람만 해당합니다. 문제를 풀면 계획이 저절로
        체크되게 해서, 계획과 공부가 따로 놀지 않게 합니다.
        """
        if not subject:
            return None
        row = self._load(user)
        for item in row["items"]:
            if (item.get("subject") == subject
                    and self.shows_today(item)
                    and not self.done_today(item)):
                self._mark(item, True)
                self._save(user, row)
                return item
        return None

    def set_auto_until(self, user, date):
        """자동으로 짠 계획들이 보이는 마지막 날을 바꾼다 (시험일을 옮겼을 때)."""
        row = self._load(user)
        changed = False
        for item in row["items"]:
            if item.get("auto") and item.get("until") != date:
                item["until"] = date
                changed = True
        if changed:
            self._save(user, row)
        return changed

    def clear_auto(self, user):
        """전에 자동으로 짠 계획을 걷어 낸다 (다시 짜기 전에)."""
        row = self._load(user)
        before = len(row["items"])
        row["items"] = [i for i in row["items"] if not i.get("auto")]
        gone = before - len(row["items"])
        if gone:
            self._save(user, row)
        return gone

    def remove(self, user, item_id):
        row = self._load(user)
        item = self._find(row, item_id)
        if item is None:
            return False
        row["items"].remove(item)
        self._save(user, row)
        return True

    def set_exam(self, user, title, date):
        row = self._load(user)
        row["exam"] = {"title": title[:20], "date": date} if date else None
        self._save(user, row)
        return row["exam"]


def sort_items(items):
    """안 끝난 것 먼저, 그 안에서는 시간 빠른 순. 시간 없는 건 뒤로."""
    def key(item):
        return (
            bool(item.get("done_at")),
            item.get("time") or "99:99",
            item.get("text", ""),
        )
    return sorted(items, key=key)


def valid_date(value):
    """빈 값이면 None, 올바른 날짜면 'YYYY-MM-DD'. 형식이 틀리면 ValueError.

    '20261205' 처럼 붙여 쓴 것도 받되, 저장된 날짜와 비교할 수 있게
    '2026-12-05' 꼴로 바꿔 돌려준다. 글이 아니면(숫자 등) 틀린 형식으로 본다.
    """
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError("날짜 형식이 올바르지 않습니다")
    return datetime.date.fromisoformat(value).isoformat()  # 틀리면 ValueError


def valid_time(value):
    """빈 값이면 None, 'HH:MM' 이면 그대로. 형식이 틀리면 예외."""
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError("시간 형식이 올바르지 않습니다")
    return datetime.time.fromisoformat(value).strftime("%H:%M")  # 틀리면 ValueError


def read_when(body, old=None):
    """요청에서 시작·끝 시간을 꺼내 검사한다. 문제가 있으면 메시지를 돌려준다.

    old 를 주면(고칠 때) 요청에 없는 쪽은 원래 값을 그대로 쓴다. 예전에는
    시작 시간만 바꾸면 끝 시간이 지워졌다.
    """
    old = old or {}
    try:
        start = valid_time(body["time"] if "time" in body else old.get("time"))
        end = valid_time(body["end"] if "end" in body else old.get("end"))
    except ValueError:
        return None, "시간 형식이 올바르지 않습니다"
    if end and not start:
        return None, "시작 시간도 정해 주세요"
    if start and end and end <= start:
        return None, "끝 시간이 시작 시간보다 빠릅니다"
    return (start, end), None
