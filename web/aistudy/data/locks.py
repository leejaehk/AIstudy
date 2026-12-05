# -*- coding: utf-8 -*-
"""틀린 횟수 기록 (로그인·비밀번호 재설정·아이디 찾기 잠금) — 파일에 남긴다

예전에는 메모리에만 두어서 서버를 다시 켜면 잠금이 풀렸고, 한 번이라도
틀린 아이디·주소가 서버를 끌 때까지 계속 쌓였다. 이제 locks.json 에 남기고,
잠금 시간이 지난 기록은 저장할 때마다 치운다.

    {"login": {열쇠: [틀린 횟수, 풀리는 시각]}, "reset": {...}, "find": {...}}

풀리는 시각은 유닉스 시각(초)이다. 서버를 다시 켜도 그대로 이어진다.
"""

import time

from aistudy.config import LOCKS_PATH
from aistudy.storage import SaveError, load_json, save_json


class FailBook:
    """한 종류의 틀린 횟수 기록. 사전(dict)처럼 쓴다.

        book.get(key, (0, 0))       → (횟수, 풀리는 시각)
        book[key] = (횟수, 풀리는 시각)
        book.pop(key, None)
        book.clear()
    """

    def __init__(self, kind, path=LOCKS_PATH):
        self.kind = kind
        self.path = path

    def _all(self):
        return load_json(self.path, {})

    def _rows(self, data=None):
        rows = (data if data is not None else self._all()).get(self.kind)
        return rows if isinstance(rows, dict) else {}

    def _save(self, data, rows):
        now = time.time()
        # 잠금 시간이 지난 기록은 치운다 (끝없이 쌓이지 않게)
        data[self.kind] = {k: v for k, v in rows.items()
                           if isinstance(v, list) and len(v) == 2 and v[1] > now}
        try:
            save_json(self.path, data)
        except SaveError:
            # 잠금 기록은 귀한 자료가 아니다. 못 남겨도 로그인은 되게 둔다
            # (이유는 검은 창에 이미 남았다).
            pass

    def get(self, key, default=(0, 0)):
        value = self._rows().get(key)
        if not (isinstance(value, list) and len(value) == 2):
            return default
        return int(value[0]), float(value[1])

    def __setitem__(self, key, value):
        data = self._all()
        rows = self._rows(data)
        rows[key] = [int(value[0]), float(value[1])]
        self._save(data, rows)

    def pop(self, key, default=None):
        data = self._all()
        rows = self._rows(data)
        if key not in rows:
            return default
        value = rows.pop(key)
        self._save(data, rows)
        return value

    def clear(self):
        data = self._all()
        if self._rows(data):
            self._save(data, {})
