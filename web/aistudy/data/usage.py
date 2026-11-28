# -*- coding: utf-8 -*-
"""오늘 사용횟수 (계정별)"""


from aistudy.config import USAGE_PATH
from aistudy.storage import UserFile, today_str


# --- 오늘 사용횟수 (계정별) ---------------------------------------------------

class Usage(UserFile):
    """카드별로 오늘 몇 번 썼는지를 계정마다 따로 저장.

    홈 화면의 '오늘 사용횟수' 카드는 HOME_COUNT_KEY(문제 풀기)만 셉니다.
    날짜가 바뀌면 모두 0부터 다시 셉니다.
    """

    MAX_COUNT = 9999
    PATH = USAGE_PATH

    def read(self, user):
        row = self._row(user)
        if not row or row.get("date") != today_str():
            return {}
        counts = row.get("counts")
        if not isinstance(counts, dict):
            return {}
        return {k: int(v) for k, v in counts.items()
                if isinstance(v, int) and v >= 0}

    def write(self, user, counts):
        self._put(user, {"date": today_str(), "counts": counts})

    def count(self, user, key):
        return self.read(user).get(key, 0)

    def add(self, user, key, step=1):
        counts = self.read(user)
        counts[key] = min(self.MAX_COUNT, counts.get(key, 0) + step)
        self.write(user, counts)
        return counts

    def reset(self, user):
        self.write(user, {})
        return {}
