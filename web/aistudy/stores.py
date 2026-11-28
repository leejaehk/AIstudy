# -*- coding: utf-8 -*-
"""저장소 하나씩 만들어 두기 — 다른 파일은 여기서 가져다 씁니다"""


from aistudy.data.accounts import Users
from aistudy.data.asks import Asks
from aistudy.data.payments import Payments
from aistudy.data.plans import Plans
from aistudy.data.quiz import Quiz
from aistudy.data.stats import Stats
from aistudy.data.subjects import Subjects
from aistudy.data.usage import Usage
from aistudy.storage import SaveError


users = Users()
try:
    users.sort_out()   # ADMIN_USERS 가 바뀌었으면 계정 파일을 정리한다
except SaveError:
    pass               # 이유는 이미 검은 창에 남겼다. 다음에 켤 때 다시 한다
usage = Usage()
plans = Plans()
quiz = Quiz()
asks = Asks()
subjects = Subjects()
payments = Payments()
stats = Stats()
