# -*- coding: utf-8 -*-
"""문제·정답·복습 단계 (계정별), 과목 짐작, 채점 비교"""

import datetime
import re
import uuid

from aistudy.config import QUIZ_PATH, REVIEW_STEPS
from aistudy.storage import UserFile, find_by_id


# --- 문제 (계정별) ----------------------------------------------------------

class Quiz(UserFile):
    """문제와 정답을 계정마다 따로 저장.

    한 문제는 {id, question, answer, note, wrong, tries, misses} 꼴입니다.
    wrong 이 True 면 '마지막에 틀린 문제' = 오답 노트에 보입니다.
    """

    MAX_LEN = 300
    MAX_ITEMS = 500
    PATH = QUIZ_PATH

    def _load(self, user):
        return self._items(user) or []

    def _save(self, user, items):
        self._put(user, {"items": items})

    def all(self, user):
        return self._load(user)

    def find(self, user, item_id):
        return find_by_id(self._load(user), item_id)

    def add(self, user, subject, question, answer, note=None,
            level=None, grade=None, main=None):
        items = self._load(user)
        if len(items) >= self.MAX_ITEMS:
            raise ValueError("문제가 너무 많습니다")
        item = {
            "id": uuid.uuid4().hex[:8],
            "subject": subject,   # 보관해 둔 과목 (사용자가 고른 곳)
            "main": main,         # 주된 과목 — 비면 subject 를 주 과목으로 본다
            "level": level,   # 만들 때의 학교급·학년 (나중에 AI가 참고)
            "grade": grade,
            "question": question[:self.MAX_LEN],
            "answer": answer[:self.MAX_LEN],
            "note": (note or "")[:self.MAX_LEN] or None,
            "wrong": False,   # 마지막에 틀렸는지 = 오답 노트에 있는지
            "tries": 0,
            "misses": 0,
            "last_at": None,      # 마지막으로 푼 날 (나중에 찾을 때 쓴다)
        }
        items.append(item)
        self._save(user, items)
        return item

    def add_many(self, user, subject, rows, level=None, grade=None):
        """여러 문제를 한 번에 넣는다 (문제집 가져오기). 저장은 한 번만 한다.

        rows 는 [{question, answer, note}]. 이미 있는 문제(문제·정답이 같음)는
        건너뛰고, MAX_ITEMS 를 넘으면 거기서 멈춘다.
        돌려주는 값: (넣은 수, 이미 있어서 건너뛴 수, 자리가 없어 못 넣은 수)
        """
        items = self._load(user)
        have = {(i.get("question"), i.get("answer")) for i in items}
        added = dup = full = 0
        for one in rows:
            question = (one.get("question") or "")[:self.MAX_LEN]
            answer = (one.get("answer") or "")[:self.MAX_LEN]
            if not question or not answer:
                continue
            if (question, answer) in have:
                dup += 1
                continue
            if len(items) >= self.MAX_ITEMS:
                full += 1
                continue
            items.append({
                "id": uuid.uuid4().hex[:8], "subject": subject, "main": None,
                "level": level, "grade": grade,
                "question": question, "answer": answer,
                "note": (one.get("note") or "")[:self.MAX_LEN] or None,
                "wrong": False, "tries": 0, "misses": 0, "last_at": None,
            })
            have.add((question, answer))
            added += 1
        if added:
            self._save(user, items)
        return added, dup, full

    def remove(self, user, item_id):
        items = self._load(user)
        item = find_by_id(items, item_id)
        if item is None:
            return False
        items.remove(item)
        self._save(user, items)
        return True

    def set_subject(self, user, item_id, subject=None, main=...):
        """보관 과목이나 주된 과목을 바꾼다.

        '기타'에 넣어 둔 문제의 주된 과목을 나중에 정해 줄 때 씁니다.
        """
        items = self._load(user)
        item = find_by_id(items, item_id)
        if item is None:
            return None
        if subject:
            item["subject"] = subject
        if main is not ...:
            item["main"] = main
        self._save(user, items)
        return item

    def move_subject(self, user, old, new):
        """과목을 지울 때 그 과목의 문제들을 다른 과목(new)으로 옮긴다.

        그 과목을 '주된 과목'으로 가리키던 문제는 주된 과목을 비운다 (다시
        짐작하게). 옮긴 문제 수를 돌려준다.
        """
        items = self._load(user)
        moved = 0
        changed = False
        for item in items:
            if item.get("subject") == old and new:
                item["subject"] = new
                moved += 1
                changed = True
            if item.get("main") == old:   # 지운 과목을 주된 과목으로 가리키지 않게
                item["main"] = None
                changed = True
        if changed:
            self._save(user, items)
        return moved

    def grade(self, user, item_id, given):
        """채점하고 결과를 돌려준다.

        틀리면 오답 노트에 들어가 오늘부터 복습 대상이 되고, 맞힐 때마다 다음
        복습일이 멀어집니다. 마지막 칸까지 맞히면 오답 노트에서 졸업합니다.
        """
        items = self._load(user)
        today = datetime.date.today()
        for item in items:
            if item.get("id") != item_id:
                continue
            correct = same_answer(given, item.get("answer"))
            item["tries"] = item.get("tries", 0) + 1
            item["last_at"] = today.isoformat()
            was_wrong = bool(item.get("wrong"))
            graduated = False

            if not correct:
                item["misses"] = item.get("misses", 0) + 1
                item["wrong"] = True
                item["stage"] = 0                    # 처음으로 돌아간다
                item["due"] = today.isoformat()      # 오늘 다시 볼 수 있다
            elif was_wrong and (item.get("due") or "") > today.isoformat():
                pass   # 복습일 전에 미리 맞힌 것: 칸은 그대로 (같은 날 졸업 막기)
            elif was_wrong:
                stage = item.get("stage", 0) + 1     # 한 칸 나아간다
                if stage >= len(REVIEW_STEPS):
                    item["wrong"] = False            # 졸업
                    item["stage"] = stage
                    item["due"] = None
                    graduated = True
                else:
                    item["stage"] = stage
                    item["due"] = (today + datetime.timedelta(
                        days=REVIEW_STEPS[stage - 1])).isoformat()
            else:
                item["wrong"] = False                # 처음부터 맞힌 문제

            self._save(user, items)
            return {"correct": correct, "answer": item["answer"],
                    "note": item.get("note"), "item": item,
                    "graduated": graduated,
                    "stage": item.get("stage", 0),
                    "steps": len(REVIEW_STEPS),
                    "due": item.get("due")}
        return None


# 과목을 짐작할 때 쓰는 낱말들. 과목 '이름'으로 찾으므로, 사용자가 만든
# 과목(물리학·확률과 통계 …)에도 그대로 적용됩니다. AI를 붙이면 이 자리를
# AI 판단으로 바꾸면 되고, 지금은 낱말만으로 대강 맞힙니다.
SUBJECT_HINTS = {
    "수학": ["방정식", "함수", "미분", "적분", "확률", "통계", "삼각", "소수",
             "분수", "제곱", "약수", "배수", "그래프", "좌표", "행렬", "수열",
             "넓이", "부피", "각도", "계산", "+", "-", "×", "÷", "="],
    "물리학": ["속도", "가속도", "관성", "중력", "마찰", "運動", "운동량", "일률",
               "전류", "전압", "저항", "자기장", "파동", "굴절", "역학", "뉴턴",
               "f=ma", "m/s", "줄", "와트"],
    "화학": ["원소", "분자", "원자", "화학식", "몰", "이온", "산화", "환원",
             "산성", "염기", "중화", "주기율표", "h2o", "co2", "결합", "용액"],
    "생명과학": ["세포", "유전", "dna", "염색체", "광합성", "효소", "호흡",
                 "면역", "생태계", "단백질", "미토콘드리아", "생물"],
    "지구과학": ["지층", "암석", "화석", "지진", "판구조", "태양계", "행성",
                 "별자리", "기단", "전선", "해류", "대기"],
    "과학": ["실험", "관찰", "물질", "에너지", "온도", "열", "빛", "소리",
             "자석", "식물", "동물", "날씨", "지구"],
    "영어": ["영어", "뜻은", "단어", "문장", "과거형", "복수형", "관사",
             "the", "is", "are", "was", "were", "have", "ing"],
    "국어": ["품사", "문법", "맞춤법", "띄어쓰기", "비유", "은유", "시조",
             "소설", "수필", "화자", "주제", "속담", "한자", "훈민정음"],
    "사회": ["헌법", "민주주의", "선거", "국회", "법률", "경제", "수요", "공급",
             "시장", "인구", "도시", "기후", "지도", "인권", "복지"],
    "역사": ["조선", "고려", "신라", "백제", "고구려", "삼국", "임진왜란",
             "독립", "일제", "왕", "혁명", "전쟁", "유적"],
    "한국사": ["조선", "고려", "신라", "백제", "고구려", "삼국", "임진왜란",
               "독립", "일제", "왕조", "실학", "동학"],
}
ETC_NAME = "기타"

# 갈라져 나온 과목들. 하위 과목을 따로 두지 않은 사람은 상위 과목이 받습니다.
# (중학생은 '과학' 하나지만, 고등학생은 물리학·화학으로 나뉘는 식)
SUBJECT_FAMILY = {
    "과학": ["물리학", "화학", "생명과학", "지구과학"],
    "사회": ["역사", "한국사", "지리", "경제", "정치와 법", "윤리"],
}


def hints_for(name, have):
    """이 과목이 맡을 낱말들. 하위 과목이 따로 없으면 그 낱말까지 맡는다."""
    words = list(SUBJECT_HINTS.get(name, []))
    for child in SUBJECT_FAMILY.get(name, []):
        if child not in have:              # 하위 과목이 따로 있으면 그쪽 몫
            words += SUBJECT_HINTS.get(child, [])
    return words


def guess_subject(text, choices):
    """문제 글을 보고 어느 과목인지 짐작한다. 모르면 None.

    1) 과목 이름이 글에 그대로 나오면 그 과목
    2) 아니면 과목별 낱말이 가장 많이 걸린 과목
    """
    low = (text or "").lower()
    if not low.strip():
        return None

    have = {s.get("name") for s in choices}
    best, best_score = None, 0
    for sub in choices:
        name = sub.get("name", "")
        if name == ETC_NAME:
            continue                       # 기타는 짐작 대상이 아니다
        score = 3 if name and name.lower() in low else 0
        for word in hints_for(name, have):
            if word and word.lower() in low:
                score += 1
        if score > best_score:
            best, best_score = sub, score
    return best if best_score > 0 else None


def same_answer(given, answer):
    """띄어쓰기와 대소문자는 무시하고 비교한다."""
    def norm(text):
        if isinstance(text, (int, float)) and not isinstance(text, bool):
            text = str(text)             # 숫자로 보낸 답도 글로 본다
        if not isinstance(text, str):
            text = ""
        return re.sub(r"\s+", "", text).strip().lower()
    return bool(norm(given)) and norm(given) == norm(answer)
