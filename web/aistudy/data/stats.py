# -*- coding: utf-8 -*-
"""날짜별 공부 기록 (계정별)"""

import datetime

from aistudy.config import STATS_PATH
from aistudy.storage import UserFile, today_str


# --- 공부 기록 (계정별) ------------------------------------------------------

class Stats(UserFile):
    """날짜별로 공부한 것을 남긴다. 하루치는 이런 꼴입니다.

        "2026-09-05": {"solved": 12, "correct": 9, "reviewed": 4,
                       "made": 3, "asked": 2,
                       "subjects": {"math": {"solved": 7, "correct": 5}}}

    usage.json 은 오늘 것만 담고 날짜가 바뀌면 지워지므로, 지난 기록은
    여기에 따로 쌓습니다.
    """

    KEEP_DAYS = 400        # 한 해 남짓만 남긴다
    PATH = STATS_PATH

    def all(self, user):
        days = (self._row(user) or {}).get("days")
        return days if isinstance(days, dict) else {}

    def _save(self, user, days):
        # 오래된 것부터 덜어 낸다
        if len(days) > self.KEEP_DAYS:
            for day in sorted(days)[:len(days) - self.KEEP_DAYS]:
                days.pop(day, None)
        self._put(user, {"days": days})

    def add(self, user, subject=None, **counts):
        """오늘 기록에 더한다. add(user, solved=1, correct=1) 처럼 부릅니다."""
        days = self.all(user)
        today = days.setdefault(today_str(), {})
        for key, step in counts.items():
            today[key] = today.get(key, 0) + step
        if subject:
            per = today.setdefault("subjects", {})
            here = per.setdefault(subject, {})
            for key, step in counts.items():
                if key in ("solved", "correct"):
                    here[key] = here.get(key, 0) + step
        self._save(user, days)
        return today

    def streak(self, user):
        """오늘(또는 어제)부터 며칠을 이어서 공부했는지."""
        days = self.all(user)
        if not days:
            return 0
        day = datetime.date.today()
        if day.isoformat() not in days:      # 오늘 아직 안 했으면 어제부터 센다
            day -= datetime.timedelta(days=1)
            if day.isoformat() not in days:
                return 0
        run = 0
        while day.isoformat() in days:
            run += 1
            day -= datetime.timedelta(days=1)
        return run
