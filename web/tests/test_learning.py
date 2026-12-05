# -*- coding: utf-8 -*-
"""공부 기능 — 문제 풀기·채점·복습·하루 한도·과목·여러 문제 넣기·찾기"""

import datetime
import io
import unittest

import helper
from aistudy.stores import quiz

H = helper


def add_question(c, subject="korean", question="q", answer="a"):
    return c.post("/api/quiz", json={"subject": subject, "question": question,
                                     "answer": answer})


class GradeTest(unittest.TestCase):
    def test_ignores_spaces_and_case(self):
        c, user, _ = H.signup()
        add_question(c, answer="Hello World")
        qid = quiz.all(user)[0]["id"]
        r = c.post(f"/api/quiz/{qid}/grade", json={"given": " helloworld "})
        self.assertTrue(r.get_json()["correct"])

    def test_number_answer_does_not_crash(self):
        c, user, _ = H.signup()
        add_question(c, answer="9")
        qid = quiz.all(user)[0]["id"]
        r = c.post(f"/api/quiz/{qid}/grade", json={"given": 9})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["correct"])


class DailyLimitTest(unittest.TestCase):
    def test_guest_gets_five_per_subject(self):
        c, user, _ = H.signup()
        for i in range(6):
            add_question(c, question=f"q{i}")
        ids = [q["id"] for q in quiz.all(user)]
        codes = [c.post(f"/api/quiz/{ids[i]}/grade", json={"given": "a"}).status_code
                 for i in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])

    def test_no_way_to_reset_own_limit(self):
        c, _, _ = H.signup()
        self.assertEqual(c.post("/api/reset-usage").status_code, 404)

    def test_review_is_free(self):
        c, user, _ = H.signup()
        for i in range(6):
            add_question(c, question=f"q{i}")
        ids = [q["id"] for q in quiz.all(user)]
        c.post(f"/api/quiz/{ids[0]}/grade", json={"given": "wrong"})  # 오답 노트로
        for i in range(1, 5):
            c.post(f"/api/quiz/{ids[i]}/grade", json={"given": "a"})   # 오늘 몫을 다 씀
        r = c.post(f"/api/quiz/{ids[0]}/grade", json={"given": "a"})   # 복습
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["review"])


class ReviewScheduleTest(unittest.TestCase):
    def test_wrong_then_steps(self):
        c, user, _ = H.signup()
        add_question(c, subject="science")
        qid = quiz.all(user)[0]["id"]
        c.post(f"/api/quiz/{qid}/grade", json={"given": "x"})
        item = quiz.find(user, qid)
        self.assertTrue(item["wrong"])
        self.assertEqual(item["due"], datetime.date.today().isoformat())

        c.post(f"/api/quiz/{qid}/grade", json={"given": "a"})   # 오늘이 복습일
        item = quiz.find(user, qid)
        self.assertEqual(item["stage"], 1)
        tomorrow = datetime.date.today() + datetime.timedelta(days=1)
        self.assertEqual(item["due"], tomorrow.isoformat())

    def test_cannot_graduate_on_the_same_day(self):
        c, user, _ = H.signup()
        add_question(c, subject="science")
        qid = quiz.all(user)[0]["id"]
        c.post(f"/api/quiz/{qid}/grade", json={"given": "x"})
        for _ in range(4):
            c.post(f"/api/quiz/{qid}/grade", json={"given": "a"})
        item = quiz.find(user, qid)
        self.assertTrue(item["wrong"])
        self.assertEqual(item["stage"], 1)


class SubjectTest(unittest.TestCase):
    def subject_id(self, data, name):
        return next(s["id"] for s in data["items"] if s["name"] == name)

    def test_delete_moves_questions_to_etc(self):
        c, user, _ = H.signup()
        add_question(c, subject="math")
        r = c.delete("/api/subjects/math")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["moved"], 1)
        self.assertEqual(quiz.all(user)[0]["subject"], "etc")

    def test_delete_empty_etc(self):
        c, _, _ = H.signup()
        self.assertEqual(c.delete("/api/subjects/etc").status_code, 200)

    def test_etc_with_questions_is_kept(self):
        c, _, _ = H.signup()
        add_question(c, subject="etc")
        self.assertEqual(c.delete("/api/subjects/etc").status_code, 400)

    def test_unknown_subject(self):
        c, _, _ = H.signup()
        self.assertEqual(c.delete("/api/subjects/nope").status_code, 404)

    def test_deleted_subject_is_not_left_as_main(self):
        c, user, _ = H.signup()
        add_question(c, subject="etc", question="방정식 x+1=3의 해는?", answer="2")
        c.delete("/api/subjects/math")
        self.assertNotEqual(quiz.all(user)[0].get("main"), "math")


class BulkTest(unittest.TestCase):
    def test_slashes_inside_are_kept(self):
        c, user, _ = H.signup()
        text = ("1/2 + 1/2 = ? / 1\n속도의 단위는? / m/s\n3의 제곱은?/9\n"
                "2+2 , 4\n# 주석\n\n물의 화학식은? / H2O / 수소 둘에 산소 하나")
        r = c.post("/api/quiz/bulk", json={"subject": "korean", "text": text})
        self.assertIn(r.status_code, (200, 201))
        got = {(i["question"], i["answer"], i["note"]) for i in quiz.all(user)}
        self.assertLessEqual({("1/2 + 1/2 = ?", "1", None), ("속도의 단위는?", "m/s", None),
                              ("3의 제곱은?", "9", None), ("2+2", "4", None),
                              ("물의 화학식은?", "H2O", "수소 둘에 산소 하나")}, got)


class SearchTest(unittest.TestCase):
    def test_compact_date(self):
        c, user, _ = H.signup()
        add_question(c)
        qid = quiz.all(user)[0]["id"]
        c.post(f"/api/quiz/{qid}/grade", json={"given": "a"})
        today = datetime.date.today()
        a = c.get(f"/api/quiz/search?day={today:%Y%m%d}").get_json()["total"]
        b = c.get(f"/api/quiz/search?day={today.isoformat()}").get_json()["total"]
        self.assertEqual((a, b), (1, 1))


class BrokenFileTest(unittest.TestCase):
    def test_damaged_file_is_not_overwritten(self):
        c1, user1, _ = H.signup()
        add_question(c1)
        c2, _, _ = H.signup()
        with io.open(quiz.path, encoding="utf-8") as f:
            good = f.read()
        try:
            with io.open(quiz.path, "a", encoding="utf-8") as f:
                f.write("}")                      # 파일을 망가뜨린다
            r = add_question(c2)
            self.assertEqual(r.status_code, 500)  # 저장하지 않고 알린다
            with io.open(quiz.path, encoding="utf-8") as f:
                self.assertIn(user1, f.read())    # 다른 사람 기록이 남아 있다
        finally:
            with io.open(quiz.path, "w", encoding="utf-8") as f:
                f.write(good)
        self.assertIn(add_question(c2).status_code, (200, 201))   # 고치면 다시 된다


class BadInputTest(unittest.TestCase):
    def test_wrong_types_never_crash(self):
        c, user, _ = H.signup()
        add_question(c)
        qid = quiz.all(user)[0]["id"]
        cases = [
            ("POST", f"/api/quiz/{qid}/grade", [1]),
            ("POST", "/api/quiz", {"question": 123, "answer": "a", "subject": "korean"}),
            ("POST", "/api/quiz/bulk", {"text": ["a/b"], "subject": "korean"}),
            ("POST", "/api/asks", {"text": 5}),
            ("POST", "/api/asks", [1]),
            ("POST", "/api/subjects", {"name": 5}),
            ("PATCH", "/api/subjects/korean", {"name": 5}),
        ]
        for method, path, body in cases:
            with self.subTest(path=path, body=body):
                r = c.open(path, method=method, json=body)
                self.assertLess(r.status_code, 500)


if __name__ == "__main__":
    unittest.main()
