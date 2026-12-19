# -*- coding: utf-8 -*-
"""설정값: 학교급·과목·한도·가격·관리자 명단·파일 위치"""

import os
import re


APP_NAME = "AI 스터디메이트"
TAGLINE = "AI가 함께하는 똑똑한 공부"
VERSION = "v0.3"

# 학교급과 학년
LEVELS = [
    {"key": "elementary", "name": "초등학교", "grades": [1, 2, 3, 4, 5, 6]},
    {"key": "middle", "name": "중학교", "grades": [1, 2, 3]},
    {"key": "high", "name": "고등학교", "grades": [1, 2, 3]},
]
LEVEL_NAMES = {lv["key"]: lv["name"] for lv in LEVELS}
LEVEL_GRADES = {lv["key"]: lv["grades"] for lv in LEVELS}

SUBJECT_LIMIT = 5   # 새 과목의 기본 하루 한도

# 학교급마다 처음 만들어 주는 과목. 나중에 이름·한도를 바꾸거나 지울 수 있고,
# 고등학교 선택과목처럼 새로 추가할 수도 있습니다.
DEFAULT_SUBJECTS = {
    "elementary": [("korean", "국어", "#f43f5e"), ("math", "수학", "#7c3aed"),
                   ("social", "사회", "#f59e0b"), ("science", "과학", "#10b981"),
                   ("english", "영어", "#0ea5e9"), ("etc", "기타", "#64748b")],
    "middle": [("korean", "국어", "#f43f5e"), ("math", "수학", "#7c3aed"),
               ("social", "사회", "#f59e0b"), ("science", "과학", "#10b981"),
               ("english", "영어", "#0ea5e9"), ("history", "역사", "#b45309"),
               ("etc", "기타", "#64748b")],
    "high": [("korean", "국어", "#f43f5e"), ("math", "수학", "#7c3aed"),
             ("english", "영어", "#0ea5e9"), ("korhist", "한국사", "#b45309"),
             ("social", "사회", "#f59e0b"), ("science", "과학", "#10b981"),
             ("etc", "기타", "#64748b")],
}
# 앱 색. 하나만 정하면 배경·버튼·글씨색이 여기서 다 나옵니다.
DEFAULT_THEME = "#7c3aed"
THEMES = [
    {"key": "purple", "name": "보라", "color": "#7c3aed"},
    {"key": "blue", "name": "파랑", "color": "#2563eb"},
    {"key": "teal", "name": "청록", "color": "#0d9488"},
    {"key": "green", "name": "초록", "color": "#16a34a"},
    {"key": "orange", "name": "주황", "color": "#ea580c"},
    {"key": "rose", "name": "분홍", "color": "#e11d48"},
    {"key": "slate", "name": "먹색", "color": "#475569"},
]

# 밝게 / 어둡게 / 기기 설정 따르기
DARK_MODES = [
    {"key": "auto", "name": "기기 설정 따르기"},
    {"key": "off", "name": "밝게"},
    {"key": "on", "name": "어둡게"},
]
DARK_KEYS = {d["key"] for d in DARK_MODES}
DEFAULT_DARK = "auto"

COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def valid_theme(value):
    """색 검사. #rrggbb 꼴만 받습니다."""
    value = value.strip() if isinstance(value, str) else ""   # 글이 아니면 틀린 값
    if not COLOR_RE.match(value):
        raise ValueError("색은 #rrggbb 꼴로 골라 주세요")
    return value.lower()


SUBJECT_COLORS = ["#7c3aed", "#f43f5e", "#0ea5e9", "#10b981", "#f59e0b",
                  "#b45309", "#64748b", "#db2777", "#0891b2", "#65a30d"]


# 사용 횟수를 셀 때 쓰는 이름: 문제 풀기는 과목별로 따로 셉니다 (quiz:math ...)
def quiz_key(subject):
    return f"quiz:{subject}"


# 복습 간격(일). 틀리면 처음으로 돌아가고, 맞힐 때마다 다음 칸으로 갑니다.
# 마지막 칸까지 맞히면 오답 노트에서 졸업합니다.
#
#   틀림 → 오늘 → (맞힘) 1일 뒤 → 3일 뒤 → 7일 뒤 → 14일 뒤 → 졸업
#
# 사람은 시간이 지나면 잊어버리므로, 잊을 만할 때 다시 보여 주는 것입니다.
REVIEW_STEPS = [1, 3, 7, 14]

# 비회원의 하루 한도. 회원과 관리자는 이 한도를 받지 않습니다. 0 이면 무제한.
ASK_DAILY_LIMIT = 10     # 비회원 — AI에게 질문 하루 10번
#
# 문제를 손으로 만드는 것은 막지 않습니다. 서버에 부담도 없고 돈도 들지
# 않는데, 문제를 넣어 두는 일까지 막으면 앱을 쓸 이유가 없어지기 때문입니다.
# 값이 나가는 것은 '푸는 것'이므로 한도는 과목별 풀기 횟수로 겁니다.
MAKE_DAILY_LIMIT = 0     # 문제 만들기 — 제한 없음
AI_MAKE_DAILY_LIMIT = 5  # 나중에 AI가 출제할 때 — 요금이 나가므로 제한

# 비회원이 한 과목에서 하루에 풀 수 있는 최대 횟수.
#
# 과목별 하루 횟수는 사용자가 '과목 편집'에서 바꿀 수 있습니다. 그런데 그 값을
# 그대로 믿으면 비회원이 스스로 0(무제한)으로 두어 한도를 없앨 수 있으므로,
# 비회원에게는 이 값을 넘지 못하게 서버가 다시 한 번 조입니다.
# 자기 한도를 더 낮게(예: 3번) 두는 것은 그대로 지켜집니다 — 스스로 정한
# 목표를 막을 이유는 없기 때문입니다.
GUEST_SOLVE_LIMIT = 5

# 관리자가 손으로 회원을 켤 때의 기본 기간(일). 결제는 PLANS 의 days 를 쓴다.
MEMBER_DAYS = 30

# 살 수 있는 것. days 만큼 회원 기간이 늘어납니다.
PLANS = [
    {"key": "m1", "name": "1개월", "days": 30, "price": 4900},
    {"key": "m3", "name": "3개월", "days": 90, "price": 12900},
    {"key": "m12", "name": "1년", "days": 365, "price": 45000},
]
PLAN_KEYS = {p["key"]: p for p in PLANS}

# 어느 결제사를 쓸지. 아직 안 정해서 "manual" 입니다.
#
#   manual — 결제사 없이 관리자가 입금을 확인해 승인합니다
#   그 밖 — verify_payment() 안에 그 결제사의 조회를 적으면 자동으로 바뀝니다
#
# 결제사를 정하면 이 값만 바꾸고 verify_payment() 한 곳만 채우면 됩니다.
# 회원 전환도 기간 연장도 모두 같은 길(apply_payment)로 지나갑니다.
PAYMENT_PROVIDER = os.environ.get("AISTUDY_PAY", "manual")

# 만료 며칠 전부터 자동 갱신 주문을 미리 만들지
RENEW_BEFORE_DAYS = 3

# 이만큼 앱을 쓰지 않았으면 자동 결제를 건너뜁니다.
# 안 쓰는데 돈만 빠져나가지 않게 하려는 것. 다시 쓰기 시작하면 되살아납니다.
IDLE_SKIP_DAYS = 14

# 관리자는 여기 적지 않습니다. 서버장이 앱의 '계정 설정 → 관리자 정하기'에서
# 가입한 계정 중에 고릅니다 (accounts.json 의 "관리자" 칸에 저장됩니다).
# 관리자는 한도를 모두 무시하고, 계정 관리 화면을 씁니다.

# 서버장 계정. 여기 적힌 아이디만 서버를 끄거나 다시 켜고, 관리자를 정합니다.
# 서버장은 관리자가 할 수 있는 일도 모두 합니다 (계정 관리, 한도 없음 등).
# 계정 정보는 accounts.json 의 "서버장" 칸에 저장됩니다.
# 서버를 켠 PC에서 이 파일을 고쳐야만 바뀌므로, 앱 화면에서는 바꿀 수 없습니다.
# 서버장을 늘리려면 이 줄에 아이디만 추가하면 됩니다.
SERVER_OWNERS = {"leejaehk1019"}

# 서버장·관리자가 처음 받는 관리 PIN. 이 값은 GitHub에 공개되어 있으므로,
# 처음 PIN으로는 서버 PC에서만 로그인되고 로그인하면 바꾸라고 알립니다.
# 바꾸기 전에는 폰 등 다른 기기에서 로그인할 수 없습니다.
DEFAULT_PIN = "123456"

# 비밀번호를 잊었을 때 돌려 두는 임시 비밀번호. 이 값도 공개되어 있으므로
# TEMP_PASSWORD_MINUTES 분 안에만 쓸 수 있고, 로그인하면 새 비밀번호를 정하기
# 전에는 다른 것을 할 수 없습니다.
TEMP_PASSWORD = "123456"
TEMP_PASSWORD_MINUTES = 30

# 브라우저를 모두 닫고 이 시간(초)이 지나면 서버가 스스로 꺼집니다.
# 0 으로 두면 자동으로 꺼지지 않습니다 (서버 끄기 버튼이나 Ctrl+C 로 종료).
AUTO_STOP_SECONDS = 0

# '로그인 유지'를 켜면 이 기간 동안 다시 로그인하지 않아도 됩니다.
REMEMBER_DAYS = 30

# web/ 폴더 (이 파일은 web/aistudy/ 안에 있으므로 한 칸 위)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 계정과 기록이 저장되는 곳. 평소에는 web/ 폴더이고, 시험 삼아 돌려볼 때는
# AISTUDY_DATA_DIR 로 다른 폴더를 지정해 실제 자료를 건드리지 않게 합니다.
DATA_DIR = os.environ.get("AISTUDY_DATA_DIR") or BASE_DIR
os.makedirs(DATA_DIR, exist_ok=True)

# 계정은 accounts.json 한 파일에, 서버장 / 관리자 / 회원 / 비회원 칸으로 나눠 담는다.
ACCOUNTS_PATH = os.path.join(DATA_DIR, "accounts.json")
TIER_OWNER, TIER_ADMIN, TIER_MEMBER, TIER_GUEST = "서버장", "관리자", "회원", "비회원"
TIERS = (TIER_OWNER, TIER_ADMIN, TIER_MEMBER, TIER_GUEST)
# 예전에 쓰던 두 파일. 있으면 서버를 켤 때 accounts.json 으로 합친다.
LEGACY_USERS_PATH = os.path.join(DATA_DIR, "users.json")
LEGACY_ADMINS_PATH = os.path.join(DATA_DIR, "admins.json")
USAGE_PATH = os.path.join(DATA_DIR, "usage.json")
QUIZ_PATH = os.path.join(DATA_DIR, "quiz.json")
PLANS_PATH = os.path.join(DATA_DIR, "plans.json")
ASKS_PATH = os.path.join(DATA_DIR, "asks.json")
SUBJECTS_PATH = os.path.join(DATA_DIR, "subjects.json")
SECRET_PATH = os.path.join(DATA_DIR, "secret.key")
PAYMENTS_PATH = os.path.join(DATA_DIR, "payments.json")   # 결제 기록
STATS_PATH = os.path.join(DATA_DIR, "stats.json")         # 날짜별 공부 기록
# 보안 알림 메일 설정 (받을 주소, 보내는 메일 계정). 메일 비밀번호가 들어
# 있으므로 GitHub에 올리지 않고(.gitignore), 백업에도 넣지 않습니다.
MAIL_PATH = os.path.join(DATA_DIR, "mail.json")
BOOKS_PATH = os.path.join(DATA_DIR, "books.json")         # 공개 문제집
LOCKS_PATH = os.path.join(DATA_DIR, "locks.json")         # 로그인 잠금 기록
# 학생이 회원비를 입금할 서버장의 계좌 (서버장이 앱에서 정함). GitHub에는 올리지 않는다.
BANK_PATH = os.path.join(DATA_DIR, "bank.json")

# 자동 백업: 하루에 한 번, backup/2026-11-28/ 처럼 날짜별 폴더에 복사해 둔다.
BACKUP_DIR = os.path.join(DATA_DIR, "backup")
BACKUP_KEEP_DAYS = 30      # 이보다 오래된 날짜 폴더는 지운다
BACKUP_FILES = [ACCOUNTS_PATH, QUIZ_PATH, PLANS_PATH, SUBJECTS_PATH, STATS_PATH,
                PAYMENTS_PATH, ASKS_PATH, USAGE_PATH, SECRET_PATH, BOOKS_PATH, BANK_PATH,
                LEGACY_USERS_PATH, LEGACY_ADMINS_PATH]   # 없는 파일은 건너뛴다

# 홈 화면 카드
MENU_CARDS = [
    {"key": "quiz", "title": "문제 풀기",
     "desc": "문제를 풀고 바로 채점하기",
     "color": "#7c3aed", "icon": "pencil"},
    {"key": "wrong", "title": "문제 기록",
     "desc": "푼 문제를 오답·맞힌 것으로 나눠 봅니다",
     "color": "#f59e0b", "icon": "list"},
    {"key": "plan", "title": "학습 계획",
     "desc": "시험까지 남은 기간에 맞춘 계획표",
     "color": "#0ea5e9", "icon": "calendar"},
    {"key": "ask", "title": "AI에게 질문",
     "desc": "모르는 개념을 바로 물어보기",
     "color": "#10b981", "icon": "chat"},
]
