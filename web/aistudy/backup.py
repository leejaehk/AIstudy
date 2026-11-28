# -*- coding: utf-8 -*-
"""자동 백업 — 날짜별 폴더에 하루 한 번"""

import datetime
import os
import re
import sys
import time

from aistudy.config import BACKUP_DIR, BACKUP_FILES, BACKUP_KEEP_DAYS
from aistudy.server import _one_at_a_time
from aistudy.stores import users


# --- 자동 백업 --------------------------------------------------------------
#
# 서버를 켤 때, 그리고 켜 둔 채로 날짜가 바뀌면 그날 처음 한 번 기록 파일을
# backup/<날짜>/ 에 복사합니다. 같은 날 다시 켜도 덮어쓰지 않습니다 — 그날
# 무언가 잘못돼 다시 켰을 때, 멀쩡하던 아침 백업이 남아 있어야 하니까요.
# BACKUP_KEEP_DAYS 보다 오래된 날짜 폴더는 지웁니다. 개인정보라 GitHub에는
# 올리지 않습니다(.gitignore).

BACKUP_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def backup_today():
    """오늘 백업이 없으면 만든다. 만든 폴더 경로, 이미 있었으면 None."""
    import shutil
    day = datetime.date.today().isoformat()
    final = os.path.join(BACKUP_DIR, day)
    if os.path.isdir(final):
        return None
    # 가입한 계정이 하나도 없으면 아직 만들지 않는다. 만들어 버리면 그날
    # 나중에 생긴 기록이 다음 날까지 백업되지 않는다.
    if users.count() == 0:
        return None
    spare = final + ".tmp"            # 다 복사한 뒤에 이름을 바꾼다
    try:
        shutil.rmtree(spare, ignore_errors=True)
        os.makedirs(spare)
        with _one_at_a_time:          # 복사하는 동안 저장이 끼어들지 않게
            for path in BACKUP_FILES:
                if os.path.isfile(path):
                    shutil.copy2(path, os.path.join(spare,
                                                    os.path.basename(path)))
        os.replace(spare, final)
    except OSError as err:
        shutil.rmtree(spare, ignore_errors=True)
        print(f"  [!] Backup failed: {err}", file=sys.stderr, flush=True)
        return None
    prune_backups()
    return final


def prune_backups(today=None):
    """BACKUP_KEEP_DAYS 보다 오래된 날짜 폴더를 지운다. 지운 이름들을 돌려준다."""
    import shutil
    today = today or datetime.date.today()
    oldest = (today - datetime.timedelta(days=BACKUP_KEEP_DAYS - 1)).isoformat()
    removed = []
    try:
        names = os.listdir(BACKUP_DIR)
    except OSError:
        return removed
    for name in names:
        if BACKUP_NAME_RE.match(name) and name < oldest:
            shutil.rmtree(os.path.join(BACKUP_DIR, name), ignore_errors=True)
            removed.append(name)
    return sorted(removed)


def backup_daily():
    """켜 둔 채로 날짜가 바뀌어도 그날 백업을 만든다 (한 시간마다 확인)."""
    while True:
        time.sleep(3600)
        backup_today()
