# -*- coding: utf-8 -*-
"""파일 읽고 쓰기 (공통) — 저장 실패 알림, 계정별 파일 바탕 클래스"""

import datetime
import json
import os
import sys


# --- 파일 읽고 쓰기 (공통) ---------------------------------------------------

# 있는데 읽지 못한 파일들. 망가졌거나(글이 깨짐) 다른 프로그램이 잠깐 잡고
# 있었던 것이다. 이런 파일에 그대로 저장하면 빈 내용에 내 칸만 더해 덮어써서
# 다른 사람들의 기록이 통째로 사라진다. 그래서 다시 읽힐 때까지 저장을 막는다.
_unreadable = set()


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        _unreadable.discard(path)      # 아직 없는 파일은 빈 것으로 시작해도 된다
        return default
    except (OSError, ValueError) as err:
        if path not in _unreadable:
            print(f"  [!] Cannot read {os.path.basename(path)}: {err}. "
                  f"Saving to it is blocked until it can be read again.",
                  file=sys.stderr, flush=True)
        _unreadable.add(path)
        return default
    if not isinstance(data, type(default)):
        _unreadable.add(path)          # 모양이 다르면 망가진 것으로 본다
        return default
    _unreadable.discard(path)
    return data


class SaveError(Exception):
    """기록을 파일에 쓰지 못했다. 화면에 알려서 사용자가 알 수 있게 한다."""


def save_json(path, data):
    """먼저 임시 파일에 쓰고 나서 바꿔 끼운다.

    바로 덮어쓰면 쓰는 도중에 전기가 나가거나 앱이 꺼졌을 때 파일이 반쯤
    쓰인 채로 남아 그동안의 기록이 통째로 날아간다. 임시 파일에 다 쓴 뒤
    이름만 바꾸면, 어느 쪽이든 온전한 파일이 남는다.

    쓰지 못하면(디스크가 꽉 참, 권한 없음, 다른 프로그램이 잡고 있음 등)
    검은 창에 이유를 남기고 SaveError 를 낸다. 예전처럼 조용히 넘어가면
    화면에는 저장된 것처럼 보이는데 실제로는 기록이 사라진다.
    """
    if path in _unreadable:
        print(f"  [!] Not saving {os.path.basename(path)}: the file exists but "
              f"could not be read (would wipe other users' records).",
              file=sys.stderr, flush=True)
        raise SaveError(os.path.basename(path))
    spare = path + ".tmp"
    try:
        with open(spare, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(spare, path)
    except OSError as err:
        try:
            os.remove(spare)   # 반쯤 쓴 임시 파일은 치운다
        except OSError:
            pass
        print(f"  [!] Save failed: {os.path.basename(path)}: {err}",
              file=sys.stderr, flush=True)
        raise SaveError(os.path.basename(path)) from err


def find_by_id(items, item_id):
    """목록에서 id 가 같은 것을 찾는다. 없으면 None.

    문제·과목·질문·결제·계획이 모두 이렇게 찾는다.
    """
    for item in items:
        if item.get("id") == item_id:
            return item
    return None


def today_str():
    return datetime.date.today().isoformat()


# --- 계정마다 칸을 나눠 담는 파일 (공통) --------------------------------------

class UserFile:
    """{아이디: {...}} 꼴로 계정마다 칸을 나눠 담는 파일의 공통 읽고 쓰기.

    사용횟수·공부 기록·과목·질문·문제·계획이 모두 이 꼴이라, 예전에는 같은
    읽고 쓰는 코드가 클래스마다 따로 적혀 있었다.
    """

    PATH = None   # 클래스마다 자기 파일을 적는다

    def __init__(self, path=None):
        self.path = path or self.PATH

    def _row(self, user):
        """이 사람 칸. 없거나 망가졌으면 None."""
        row = load_json(self.path, {}).get(user)
        return row if isinstance(row, dict) else None

    def _put(self, user, row):
        """이 사람 칸만 바꿔 저장한다."""
        data = load_json(self.path, {})
        data[user] = row
        save_json(self.path, data)

    def _items(self, user):
        """이 사람 칸의 items 목록. 없으면 None."""
        items = (self._row(user) or {}).get("items")
        return items if isinstance(items, list) else None
