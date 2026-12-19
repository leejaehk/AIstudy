# -*- coding: utf-8 -*-
"""계정 저장 — accounts.json 의 서버장 / 관리자 / 회원 / 비회원 칸"""

import datetime
import os
import re
import secrets

from werkzeug.security import check_password_hash, generate_password_hash

from aistudy.config import (
    ACCOUNTS_PATH,
    DARK_KEYS,
    DEFAULT_PIN,
    DEFAULT_DARK,
    DEFAULT_THEME,
    LEGACY_ADMINS_PATH,
    LEGACY_USERS_PATH,
    LEVEL_GRADES,
    LEVEL_NAMES,
    MEMBER_DAYS,
    PLANS,
    SERVER_OWNERS,
    TEMP_PASSWORD,
    TEMP_PASSWORD_MINUTES,
    TIER_ADMIN,
    TIER_GUEST,
    TIER_MEMBER,
    TIER_OWNER,
    TIERS,
    valid_theme,
)
from aistudy.storage import load_json, save_json


# --- 계정 -------------------------------------------------------------------

# 한글 이름·닉네임은 두 글자가 흔해서 최소 2자로 둡니다
USERNAME_RE = re.compile(r"^[A-Za-z0-9가-힣._-]{2,20}$")
PASSWORD_MIN = 8
PASSWORD_RULE = f"비밀번호는 {PASSWORD_MIN}자 이상, 영문과 숫자를 함께 넣어 지어 주세요"


def _day(value):
    """저장된 'YYYY-MM-DD' 를 날짜로. 없거나 망가졌으면 None (서버가 멈추지 않게)."""
    try:
        return datetime.date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def _moment(value):
    """저장된 날짜+시각을 datetime 으로. 없거나 망가졌으면 None."""
    try:
        return datetime.datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def valid_password(password):
    """새 비밀번호 검사. 8자 이상, 영문과 숫자가 모두 들어가야 합니다.

    임시 비밀번호(TEMP_PASSWORD)는 이 검사를 거치지 않습니다 — 잊었을 때
    잠깐 쓰는 값이고, 로그인하면 이 규칙대로 새로 정해야 합니다.
    """
    password = password if isinstance(password, str) else ""
    if (len(password) < PASSWORD_MIN
            or not re.search(r"[A-Za-z]", password)
            or not re.search(r"[0-9]", password)):
        raise ValueError(PASSWORD_RULE)
    return password

# 관리자·서버장의 두 번째 비밀번호(관리 PIN) — 숫자 6~8자리
PIN_MIN, PIN_MAX = 6, 8
PIN_RE = re.compile(rf"^\d{{{PIN_MIN},{PIN_MAX}}}$")


class Users:
    """계정을 accounts.json 한 파일에 저장하고, 안을 등급별로 나눠 담습니다.

      {"서버장": {아이디: {...}}, "관리자": {...}, "회원": {...}, "비회원": {...}}

      서버장  — config.py 의 SERVER_OWNERS. 관리자 역할도 모두 한다
      관리자  — 서버장이 고른 계정 (정보에 "admin": true)
      회원    — 회원 기간이 남아 있는 계정
      비회원  — 그 밖의 모든 계정 (기간이 지난 회원도 여기로 돌아옵니다)

    저장할 때마다 지금 등급에 맞는 칸으로 다시 나눠 넣습니다. 회원 기간이
    지나도 그날 앱을 쓰거나 서버를 켜면 비회원 칸으로 옮겨집니다.
    비밀번호는 암호화해서 넣기 때문에 원문이 들어가지 않습니다.
    """

    def __init__(self, path=ACCOUNTS_PATH):
        self.path = path

    @staticmethod
    def is_owner(username):
        """서버장인지 (config.py 의 SERVER_OWNERS)."""
        return bool(username) and username in SERVER_OWNERS

    def is_admin(self, username):
        """관리자 역할을 하는지. 서버장이거나, 서버장이 관리자로 고른 계정."""
        if self.is_owner(username):
            return True
        return bool((self.get(username) or {}).get("admin"))

    def tier_of(self, username, row):
        """이 계정이 들어갈 칸 이름."""
        if self.is_owner(username):
            return TIER_OWNER
        if (row or {}).get("admin"):
            return TIER_ADMIN
        return TIER_MEMBER if self.member_state(row)["active"] else TIER_GUEST

    def _load(self):
        """칸을 풀어서 {아이디: 정보} 하나로 본다."""
        raw = load_json(self.path, {})
        flat = {}
        for tier in reversed(TIERS):     # 겹치면 위 칸(서버장 → 관리자 …)이 우선
            group = raw.get(tier)
            if isinstance(group, dict):
                flat.update(group)
        return flat

    def _save(self, flat):
        """지금 등급에 맞춰 칸을 나눠 저장한다."""
        grouped = {tier: {} for tier in TIERS}
        for username, row in flat.items():
            grouped[self.tier_of(username, row)][username] = row
        save_json(self.path, grouped)

    def _load_for(self, username):
        """계정 전체를 읽되, 이 아이디가 없으면 ValueError."""
        data = self._load()
        if username not in data:
            raise ValueError("없는 아이디입니다")
        return data

    def all(self):
        return self._load()

    def get(self, username):
        if not isinstance(username, str):
            return None
        return self.all().get(username)

    def exists(self, username):
        return username in self.all()

    def count(self):
        return len(self.all())

    def sort_out(self):
        """칸이 지금 등급과 맞지 않는 계정을 옮긴다 (서버를 켤 때 등).

        예전 파일(users.json / admins.json)이 있으면 accounts.json 으로 합치고,
        예전 파일은 지우지 않고 .old 로 이름만 바꿔 남겨 둡니다.
        옮긴 아이디들을 돌려줍니다.
        """
        if not os.path.exists(self.path):
            old = load_json(LEGACY_USERS_PATH, {})
            for name, row in load_json(LEGACY_ADMINS_PATH, {}).items():
                if isinstance(row, dict):
                    row["admin"] = True      # 예전 admins.json 은 관리자 명단
                old[name] = row
            if old:
                self._save(old)
                for legacy in (LEGACY_USERS_PATH, LEGACY_ADMINS_PATH):
                    try:
                        os.replace(legacy, legacy + ".old")
                    except OSError:
                        pass   # 없거나 못 옮겨도 accounts.json 이 우선이다
                return list(old)

        raw = load_json(self.path, {})
        # 예전에는 관리자를 config.py 에 적었다. 그때 "관리자" 칸에 있던 계정은
        # 관리자 표시를 붙여 그대로 관리자로 둔다.
        marked = False
        for row in (raw.get(TIER_ADMIN) or {}).values():
            if isinstance(row, dict) and "admin" not in row:
                row["admin"] = True
                marked = True
        if marked:
            save_json(self.path, raw)
        moved = [username
                 for tier, group in raw.items() if isinstance(group, dict)
                 for username, row in group.items()
                 if self.tier_of(username, row) != tier]
        if moved or set(raw) != set(TIERS):
            self._save(self._load())
        self.give_default_pins()
        return moved

    def give_default_pins(self):
        """관리 PIN 이 없는 서버장·관리자에게 처음 PIN 을 넣어 준다."""
        data = self._load()
        missing = [name for name, row in data.items()
                   if (self.is_owner(name) or row.get("admin"))
                   and not row.get("pin")]
        for name in missing:
            self._default_pin(data[name])
        if missing:
            self._save(data)
        return missing

    @staticmethod
    def _default_pin(row):
        row["pin"] = generate_password_hash(DEFAULT_PIN)
        row["pin_default"] = True       # 아직 처음 PIN 이다 → 바꾸라고 알린다
        row["pin_changed_at"] = datetime.datetime.now().isoformat(timespec="seconds")

    def add(self, username, password, name, birth, level, grade):
        """만들면 아이디를 돌려주고, 문제가 있으면 ValueError."""
        if not USERNAME_RE.match(username or ""):
            raise ValueError("아이디는 2~20자의 한글·영문·숫자(그리고 . _ -)로 지어 주세요")
        name = name if isinstance(name, str) else ""
        if not name.strip():
            raise ValueError("이름을 입력해 주세요")
        valid_password(password)
        birth = valid_birth(birth)
        level, grade = valid_school(level, grade)
        if self.exists(username):
            raise ValueError("이미 있는 아이디입니다")
        data = self._load()
        data[username] = {
            "password": generate_password_hash(password),
            "name": name.strip()[:20],
            "birth": birth,
            "level": level,
            "grade": grade,
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "member": False,       # 결제하면 True (관리자가 켜 준다)
            "member_since": None,  # 회원이 된 날
            "member_until": None,  # 회원 기간이 끝나는 날 (이날까지 회원)
            "theme": DEFAULT_THEME,                           # 앱 색
            "dark": DEFAULT_DARK,                             # 밝게/어둡게
            "last_seen": datetime.date.today().isoformat(),   # 마지막으로 쓴 날
            "auto_renew": False,   # 기간이 끝나면 자동으로 다시 결제할지
            "renew_plan": PLANS[0]["key"],
            "sid": secrets.token_hex(8),   # 로그인 열쇠 (아래 session_id 참고)
        }
        if self.is_owner(username):            # 서버장은 처음 PIN 을 받는다
            self._default_pin(data[username])
        self._save(data)
        return username

    def set_school(self, username, level, grade):
        """학년이 올라갔을 때 바꾼다."""
        level, grade = valid_school(level, grade)
        data = self._load_for(username)
        data[username]["level"] = level
        data[username]["grade"] = grade
        self._save(data)
        return level, grade

    def is_member(self, username):
        """지금 회원인지. 관리자는 언제나 회원, 기간이 지났으면 비회원."""
        if self.is_admin(username):
            return True
        return self.member_state(self.get(username))["active"]

    @staticmethod
    def member_state(row):
        """회원 기간을 풀어서 본다.

        active  — 지금 회원인가
        expired — 회원이었는데 기간이 지났는가
        left    — 남은 날수 (오늘까지면 0)
        """
        row = row or {}
        until = row.get("member_until")
        if not row.get("member") or not until:
            return {"active": False, "expired": False, "until": None,
                    "left": None}
        until_day = _day(until)
        if until_day is None:              # 망가진 날짜면 회원이 아닌 것으로 본다
            return {"active": False, "expired": False, "until": None,
                    "left": None}
        left = (until_day - datetime.date.today()).days
        return {"active": left >= 0, "expired": left < 0, "until": until,
                "left": left}

    def set_member(self, username, member, days=None):
        """관리자가 회원 / 비회원을 바꾼다. 결제를 확인한 뒤에 켜는 자리.

        회원으로 바꾸면 오늘부터 days 일 동안입니다. 아직 기간이 남아 있으면
        남은 기간 뒤로 이어 붙입니다 (연장).
        """
        data = self._load_for(username)
        row = data[username]
        if not isinstance(member, bool):    # "false" 같은 글이 '예'가 되지 않게
            raise ValueError("회원 여부는 예/아니오로 보내 주세요")

        if not member:
            row["member"] = False
            row["member_until"] = None
            self._save(data)
            return row

        days = MEMBER_DAYS if days is None else days
        if isinstance(days, bool):
            raise ValueError("기간은 숫자로 적어 주세요")
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ValueError("기간은 숫자로 적어 주세요")
        if not 1 <= days <= 3650:
            raise ValueError("기간은 1일부터 3650일까지 정할 수 있습니다")

        today = datetime.date.today()
        state = self.member_state(row)
        # member_until 은 '이날까지 회원'이다. 그래서 처음이면 오늘부터 days 일
        # (오늘 + days - 1 까지), 남아 있으면 그 마지막 날 뒤로 days 일을 잇는다.
        # 예전에는 처음 결제도 오늘 + days 까지라 하루를 더 주었다.
        if state["active"]:
            until = (_day(state["until"]) or today) + datetime.timedelta(days=days)
        else:
            until = today + datetime.timedelta(days=days - 1)
        row["member"] = True
        row["member_until"] = until.isoformat()
        row["member_since"] = (row.get("member_since") if state["active"]
                               else today.isoformat())
        self._save(data)
        return row

    def touch(self, username):
        """오늘 앱을 썼다고 적어 둔다. 날짜가 바뀔 때만 파일에 쓴다."""
        today = datetime.date.today().isoformat()
        data = self._load()
        row = data.get(username)
        if not row or row.get("last_seen") == today:
            return
        row["last_seen"] = today
        self._save(data)

    @staticmethod
    def idle_days(row):
        """마지막으로 쓴 날로부터 며칠 지났는지. 기록이 없으면 None."""
        seen = _day((row or {}).get("last_seen"))
        if seen is None:
            return None
        return (datetime.date.today() - seen).days

    def remove(self, username):
        """계정을 지운다. 그 사람의 자료는 purge_user 가 함께 치웁니다."""
        data = self._load_for(username)
        data.pop(username)
        self._save(data)
        return username

    def set_theme(self, username, color):
        """앱 색을 바꾼다. 계정에 저장해서 PC와 폰이 같은 색을 본다."""
        color = valid_theme(color)
        data = self._load_for(username)
        data[username]["theme"] = color
        self._save(data)
        return color

    def set_dark(self, username, mode):
        """밝게 / 어둡게 / 기기 설정 따르기."""
        if not isinstance(mode, str) or mode not in DARK_KEYS:
            raise ValueError("밝게·어둡게 중에서 골라 주세요")
        data = self._load_for(username)
        data[username]["dark"] = mode
        self._save(data)
        return mode

    def set_renew_note(self, username, note):
        """자동 결제를 건너뛴 까닭을 적어 둔다 (화면에 보여 주려고)."""
        data = self._load()
        if username not in data or data[username].get("renew_note") == note:
            return
        data[username]["renew_note"] = note
        self._save(data)

    def set_renew(self, username, on=None, plan=None):
        """기간이 끝나면 자동으로 다시 결제할지, 무엇으로 할지."""
        data = self._load_for(username)
        if on is not None:
            if not isinstance(on, bool):    # "false" 같은 글이 '켜기'가 되지 않게
                raise ValueError("자동 갱신은 켜기/끄기로 보내 주세요")
            data[username]["auto_renew"] = on
        if plan is not None:
            data[username]["renew_plan"] = plan
        self._save(data)
        return data[username]

    def check(self, username, password):
        return self.password_state(username, password) == "ok"

    def password_state(self, username, password):
        """"ok" — 맞음, "bad" — 틀림, "expired" — 임시 비밀번호인데 기간이 지남."""
        row = self.get(username)
        if not row or not isinstance(password, str) or not check_password_hash(
                row.get("password", ""), password):
            return "bad"
        if self.temp_expired(username, row):
            return "expired"
        return "ok"

    def temp_expired(self, username, row=None):
        """임시 비밀번호인데 쓸 수 있는 시간이 지났는지 (망가진 값도 지난 것으로)."""
        row = row if row is not None else (self.get(username) or {})
        if not row.get("pw_temp_until"):
            return False
        until = _moment(row.get("pw_temp_until"))
        return until is None or until < datetime.datetime.now()

    def password_is_temp(self, username):
        """임시 비밀번호(TEMP_PASSWORD)인 채로 있는지. 그동안은 새 비밀번호를
        정하기 전에는 다른 것을 할 수 없다."""
        return bool((self.get(username) or {}).get("pw_temp_until"))

    def set_temp_password(self, username):
        """비밀번호를 잊었을 때 임시 비밀번호로 돌린다.

        누구나 아는 값이므로 TEMP_PASSWORD_MINUTES 분 안에만 쓸 수 있다.
        """
        data = self._load_for(username)
        row = data[username]
        now = datetime.datetime.now()
        row["password"] = generate_password_hash(TEMP_PASSWORD)
        row["pw_temp_until"] = (now + datetime.timedelta(
            minutes=TEMP_PASSWORD_MINUTES)).isoformat(timespec="seconds")
        row["password_changed_at"] = now.isoformat(timespec="seconds")
        row["sid"] = secrets.token_hex(8)     # 다른 기기의 로그인을 끊는다
        self._save(data)

    def check_birth(self, username, birth):
        """비밀번호를 잊었을 때 본인 확인용."""
        row = self.get(username)
        return bool(row) and bool(birth) and row.get("birth") == birth

    def find_ids(self, name, birth):
        """아이디를 잊었을 때: 이름과 생년월일이 모두 맞는 아이디들."""
        if not name or not birth:
            return []
        return [username for username, row in self.all().items()
                if row.get("name") == name and row.get("birth") == birth]

    def set_password(self, username, password):
        valid_password(password)
        data = self._load_for(username)
        data[username]["password"] = generate_password_hash(password)
        data[username].pop("pw_temp_until", None)   # 이제 임시 비밀번호가 아니다
        data[username]["sid"] = secrets.token_hex(8)   # 다른 기기의 로그인을 끊는다
        data[username]["password_changed_at"] = \
            datetime.datetime.now().isoformat(timespec="seconds")
        self._save(data)

    def session_id(self, username):
        """이 계정의 로그인 열쇠. 로그인할 때 세션에 담아 두고, 요청마다 같은지
        본다. 비밀번호·PIN 을 바꾸거나 계정을 지웠다 다시 만들면 열쇠가 바뀌어,
        다른 기기에 남아 있던 로그인이 끊긴다. 예전 계정에는 없어서 처음 한 번
        만든다 (그때 한 번 다시 로그인하게 된다)."""
        row = self.get(username)
        if row is None:
            return None
        if not row.get("sid"):
            data = self._load_for(username)
            data[username]["sid"] = secrets.token_hex(8)
            self._save(data)
            return data[username]["sid"]
        return row["sid"]

    def set_admin(self, username, on):
        """관리자로 정하거나 푼다 (서버장만 부른다)."""
        data = self._load_for(username)
        if not isinstance(on, bool):        # "false" 같은 글이 '예'가 되지 않게
            raise ValueError("관리자 여부는 예/아니오로 보내 주세요")
        data[username]["admin"] = on
        if on and not data[username].get("pin"):   # 새 관리자는 처음 PIN 을 받는다
            self._default_pin(data[username])
        self._save(data)
        return data[username]

    # --- 관리 PIN (관리자·서버장의 두 번째 비밀번호) ---------------------------
    # 비밀번호처럼 되돌릴 수 없게 암호화해서 넣습니다.

    def has_pin(self, username):
        return bool((self.get(username) or {}).get("pin"))

    def pin_is_default(self, username):
        """아직 처음 PIN(DEFAULT_PIN)을 쓰고 있는지."""
        row = self.get(username) or {}
        return bool(row.get("pin")) and bool(row.get("pin_default"))

    def check_pin(self, username, pin):
        stored = (self.get(username) or {}).get("pin")
        return bool(stored) and check_password_hash(stored, str(pin or ""))

    def set_pin(self, username, pin):
        pin = str(pin or "").strip()
        if not PIN_RE.match(pin):
            raise ValueError(f"관리 PIN은 숫자 {PIN_MIN}~{PIN_MAX}자리로 "
                             f"정해 주세요")
        if pin == DEFAULT_PIN:
            raise ValueError("처음 PIN과 다른 번호로 정해 주세요")
        data = self._load_for(username)
        data[username]["pin"] = generate_password_hash(pin)
        data[username]["pin_default"] = False
        data[username]["sid"] = secrets.token_hex(8)   # 다른 기기의 로그인을 끊는다
        data[username]["pin_changed_at"] = \
            datetime.datetime.now().isoformat(timespec="seconds")
        self._save(data)

    def reset_pin(self, username):
        """관리 PIN 을 처음 PIN(DEFAULT_PIN)으로 돌린다 (잊어버렸을 때).

        처음 PIN 으로는 서버 PC에서만 로그인되고, 로그인하면 바꾸라고 알린다.
        이미 처음 PIN 이면 False.
        """
        data = self._load_for(username)
        row = data[username]
        if row.get("pin") and row.get("pin_default"):
            return False
        self._default_pin(row)
        row["sid"] = secrets.token_hex(8)     # 다른 기기의 로그인을 끊는다
        self._save(data)
        return True


def valid_school(level, grade):
    """학교급과 학년 검사. 이상하면 ValueError."""
    if not isinstance(level, str) or level not in LEVEL_GRADES:
        raise ValueError("학교를 골라 주세요")
    try:
        grade = int(grade)
    except (TypeError, ValueError):
        raise ValueError("학년을 골라 주세요") from None
    if grade not in LEVEL_GRADES[level]:
        raise ValueError(f"{LEVEL_NAMES[level]}에 없는 학년입니다")
    return level, grade


def school_label(row):
    """'중학교 2학년' 처럼 보여 줄 글자."""
    level, grade = (row or {}).get("level"), (row or {}).get("grade")
    if level in LEVEL_NAMES and grade:
        return f"{LEVEL_NAMES[level]} {grade}학년"
    return None


def valid_birth(value):
    """생년월일 검사. 없거나 이상하면 ValueError."""
    if not value:
        raise ValueError("생년월일을 입력해 주세요")
    try:
        day = datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("생년월일 형식이 올바르지 않습니다") from None
    if day > datetime.date.today():
        raise ValueError("생년월일이 오늘보다 뒤일 수는 없습니다")
    if day.year < 1900:
        raise ValueError("생년월일을 다시 확인해 주세요")
    # '20100506' 처럼 붙여 써도 '2010-05-06' 꼴로 저장한다 (본인 확인 때 비교하므로)
    return day.isoformat()
