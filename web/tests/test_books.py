# -*- coding: utf-8 -*-
"""공개 문제집 — 올리기·목록·가져가기·내리기"""

import unittest

import helper
from aistudy.stores import books, quiz

H = helper


def add_questions(c, subject="english", n=3):
    for i in range(n):
        c.post("/api/quiz", json={"subject": subject, "question": f"word{i}",
                                  "answer": f"단어{i}", "note": "해설"})


def publish(c, subject="english", title="영어 단어"):
    return c.post("/api/books", json={"subject": subject, "title": title})


class PublishTest(unittest.TestCase):
    def test_any_student_can_publish(self):
        c, user, _ = H.signup()
        add_questions(c)
        r = publish(c)
        self.assertEqual(r.status_code, 201)
        book = r.get_json()["book"]
        self.assertEqual((book["count"], book["owner"], book["mine"]), (3, user, True))
        self.assertEqual(book["subject_name"], "영어")

    def test_snapshot_has_no_personal_record(self):
        c, user, _ = H.signup()
        add_questions(c, n=1)
        qid = quiz.all(user)[0]["id"]
        c.post(f"/api/quiz/{qid}/grade", json={"given": "틀림"})
        book_id = publish(c).get_json()["book"]["id"]
        item = books.find(book_id)["items"][0]
        self.assertEqual(set(item), {"question", "answer", "note"})

    def test_empty_subject_or_title_refused(self):
        c, _, _ = H.signup()
        self.assertEqual(publish(c).status_code, 400)          # 문제가 없음
        add_questions(c)
        self.assertEqual(publish(c, title="  ").status_code, 400)
        self.assertEqual(publish(c, subject="nope").status_code, 400)
        self.assertLess(c.post("/api/books", json=[1]).status_code, 500)

    def test_list_shows_id_not_real_name(self):
        c, user, _ = H.signup()
        add_questions(c)
        publish(c)
        other, _, _ = H.signup()
        listed = [b for b in other.get("/api/books").get_json()["items"]
                  if b["owner"] == user]
        self.assertEqual(len(listed), 1)
        self.assertNotIn("items", listed[0])                    # 문제 내용은 목록에 없음


class TakeTest(unittest.TestCase):
    def setUp(self):
        self.author, self.author_name, _ = H.signup()
        add_questions(self.author)
        self.book_id = publish(self.author).get_json()["book"]["id"]

    def test_take_into_same_name_subject(self):
        c, user, _ = H.signup()
        r = c.post(f"/api/books/{self.book_id}/take", json={})
        data = r.get_json()
        self.assertEqual((r.status_code, data["added"], data["subject"]["name"]),
                         (200, 3, "영어"))
        mine = quiz.all(user)
        self.assertEqual(len(mine), 3)
        self.assertTrue(all(i["tries"] == 0 and not i["wrong"] for i in mine))

    def test_take_twice_skips_duplicates_and_counts_once(self):
        c, _, _ = H.signup()
        c.post(f"/api/books/{self.book_id}/take", json={})
        r = c.post(f"/api/books/{self.book_id}/take", json={}).get_json()
        self.assertEqual((r["added"], r["duplicate"]), (0, 3))
        self.assertEqual(len(books.find(self.book_id)["takers"]), 1)

    def test_take_into_chosen_subject(self):
        c, user, _ = H.signup()
        r = c.post(f"/api/books/{self.book_id}/take", json={"subject": "korean"})
        self.assertEqual(r.get_json()["subject"]["id"], "korean")
        self.assertEqual({i["subject"] for i in quiz.all(user)}, {"korean"})

    def test_taken_copy_is_independent(self):
        c, user, _ = H.signup()
        c.post(f"/api/books/{self.book_id}/take", json={})
        self.author.delete(f"/api/books/{self.book_id}")
        self.assertEqual(len(quiz.all(user)), 3)               # 내린 뒤에도 남음

    def test_cannot_take_own_book(self):
        r = self.author.post(f"/api/books/{self.book_id}/take", json={})
        self.assertEqual(r.status_code, 400)

    def test_no_subject_with_that_name_goes_to_etc(self):
        c, user, _ = H.signup(level="elementary")
        c.delete("/api/subjects/english")
        r = c.post(f"/api/books/{self.book_id}/take", json={})
        self.assertEqual(r.get_json()["subject"]["name"], "기타")


class VerifyTest(unittest.TestCase):
    def setUp(self):
        self.author, _, _ = H.signup()
        add_questions(self.author)

    def test_publish_returns_what_was_saved(self):
        book = publish(self.author).get_json()["book"]
        self.assertTrue(book["verified"])
        self.assertEqual([i["question"] for i in book["items"]],
                         ["word0", "word1", "word2"])

    def test_preview(self):
        book_id = publish(self.author).get_json()["book"]["id"]
        c, _, _ = H.signup()
        data = c.get(f"/api/books/{book_id}").get_json()
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["items"][0]["answer"], "단어0")

    def test_save_that_comes_back_different_is_cancelled(self):
        from unittest import mock
        real_find = books.find

        def broken_find(book_id):          # 저장 뒤 다시 읽으니 한 글자가 달라졌다
            book = real_find(book_id)
            if book:
                book["items"][0]["answer"] = "깨짐"
            return book
        with mock.patch.object(books, "find", broken_find):
            r = publish(self.author, title="깨질 문제집")
        self.assertEqual(r.status_code, 400)
        self.assertFalse([b for b in books.all() if b["title"] == "깨질 문제집"])

    def test_damaged_book_cannot_be_taken(self):
        book_id = publish(self.author).get_json()["book"]["id"]
        rows = books.all()
        next(b for b in rows if b["id"] == book_id)["items"][0]["answer"] = "변조"
        books._save(rows)
        c, user, _ = H.signup()
        listed = next(b for b in c.get("/api/books").get_json()["items"]
                      if b["id"] == book_id)
        self.assertFalse(listed["verified"])
        r = c.post(f"/api/books/{book_id}/take", json={})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(quiz.all(user), [])

    def test_take_reports_verified(self):
        book_id = publish(self.author).get_json()["book"]["id"]
        c, _, _ = H.signup()
        self.assertTrue(c.post(f"/api/books/{book_id}/take", json={}).get_json()["verified"])


def find_in_list(c, book_id, **params):
    query = "&".join(f"{k}={v}" for k, v in params.items())
    data = c.get(f"/api/books?{query}").get_json()
    return next((b for b in data["items"] if b["id"] == book_id), None), data


class SearchTest(unittest.TestCase):
    def test_search_filter_sort_and_paging(self):
        c, user, _ = H.signup(level="high")
        add_questions(c, subject="math", n=2)
        word = H.new_name("미분적분")
        book_id = publish(c, subject="math", title=f"{word} 연습").get_json()["book"]["id"]
        other, _, _ = H.signup()
        self.assertIsNotNone(find_in_list(other, book_id, q=word)[0])
        self.assertIsNotNone(find_in_list(other, book_id, q=user)[0])     # 아이디로도
        self.assertIsNone(find_in_list(other, book_id, q=word + "없음")[0])
        self.assertIsNotNone(find_in_list(other, book_id, q=word, level="high")[0])
        self.assertIsNone(find_in_list(other, book_id, q=word, level="middle")[0])
        self.assertIsNotNone(find_in_list(other, book_id, q=word, subject="수학")[0])
        _, data = find_in_list(other, book_id)
        self.assertIn("수학", data["subjects"])
        self.assertLessEqual(len(data["items"]), 20)
        mine, _ = find_in_list(c, book_id, view="mine")
        self.assertIsNotNone(mine)

    def test_popular_first(self):
        a, _, _ = H.signup()
        add_questions(a, subject="science", n=1)
        tag = H.new_name("인기")
        popular = publish(a, subject="science", title=f"{tag} 많이").get_json()["book"]["id"]
        b, _, _ = H.signup()
        add_questions(b, subject="science", n=1)
        b.post("/api/quiz", json={"subject": "science", "question": "다른", "answer": "답"})
        publish(b, subject="science", title=f"{tag} 적게")
        for _ in range(2):
            t, _, _ = H.signup()
            t.post(f"/api/books/{popular}/take", json={})
        items = a.get(f"/api/books?q={tag}&sort=popular").get_json()["items"]
        self.assertEqual(items[0]["id"], popular)

    def test_paging(self):
        tag = H.new_name("페이지")
        for who in range(2):                # 한 사람은 20개까지라 두 사람이 올린다
            c, _, _ = H.signup()
            for i in range(11):
                c.post("/api/quiz", json={"subject": "korean", "question": f"p{i}",
                                          "answer": "a"})
                publish(c, subject="korean", title=f"{tag} {who}-{i}")
        first = c.get(f"/api/books?q={tag}").get_json()
        self.assertEqual((len(first["items"]), first["total"], first["has_more"]), (20, 22, True))
        second = c.get(f"/api/books?q={tag}&offset=20").get_json()
        self.assertEqual((len(second["items"]), second["has_more"]), (2, False))

    def test_limit_per_user(self):
        c, _, _ = H.signup()
        for i in range(books.MAX_PER_USER):
            c.post("/api/quiz", json={"subject": "korean", "question": f"x{i}", "answer": "a"})
            self.assertEqual(publish(c, subject="korean", title=f"b{i}").status_code, 201)
        c.post("/api/quiz", json={"subject": "korean", "question": "extra", "answer": "a"})
        self.assertEqual(publish(c, subject="korean", title="넘침").status_code, 400)


class OwnerAndTeacherTest(unittest.TestCase):
    def test_owner_filter_shows_only_that_person(self):
        a, auser, _ = H.signup()
        add_questions(a, n=1)
        a_book = publish(a, title=H.new_name("가")).get_json()["book"]["id"]
        b, _, _ = H.signup()
        add_questions(b, n=2)
        publish(b, title=H.new_name("나"))
        viewer, _, _ = H.signup()
        data = viewer.get(f"/api/books?owner={auser}").get_json()
        self.assertEqual([x["id"] for x in data["items"]], [a_book])
        self.assertEqual(data["owner"], auser)

    def test_teacher_books_marked_and_filtered(self):
        owner = H.owner_client()
        owner.post("/api/quiz", json={"subject": "math", "question": H.new_name("t"),
                                      "answer": "1"})
        t_book = publish(owner, subject="math", title=H.new_name("선생님")).get_json()
        t_book_id = t_book["book"]["id"]
        self.assertTrue(t_book["book"]["by_teacher"])
        student, _, _ = H.signup()
        add_questions(student, n=1)
        s_book = publish(student, title=H.new_name("학생")).get_json()["book"]
        self.assertFalse(s_book["by_teacher"])
        viewer, _, _ = H.signup()
        ids = [x["id"] for x in viewer.get("/api/books?view=teacher").get_json()["items"]]
        self.assertIn(t_book_id, ids)
        self.assertNotIn(s_book["id"], ids)


class PublishFromRecordTest(unittest.TestCase):
    """문제 기록에서 지금 보고 있는 목록(문제 아이디들)을 올리기"""

    def test_mixed_subjects_and_refresh(self):
        c, user, _ = H.signup()
        add_questions(c, subject="english", n=2)
        c.post("/api/quiz", json={"subject": "math", "question": "1+1", "answer": "2"})
        picked = [q["id"] for q in quiz.all(user)][:3]
        r = c.post("/api/books", json={"items": picked, "title": "섞인 목록"})
        self.assertEqual(r.status_code, 201)
        book = r.get_json()["book"]
        self.assertEqual((book["count"], book["subject_name"], book["verified"]),
                         (3, "여러 과목", True))
        # 고른 문제 하나를 지우고 새 문제로 바꾸기 → 남은 문제들로 바뀐다
        c.delete(f"/api/quiz/{picked[0]}")
        r = c.post(f"/api/books/{book['id']}/refresh")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["book"]["count"], 2)
        # 고른 문제가 모두 지워지면 알려 준다
        for qid in picked[1:]:
            c.delete(f"/api/quiz/{qid}")
        self.assertEqual(c.post(f"/api/books/{book['id']}/refresh").status_code, 400)

    def test_one_subject_keeps_its_name(self):
        c, user, _ = H.signup()
        add_questions(c, subject="english", n=2)
        ids = [q["id"] for q in quiz.all(user)]
        book = c.post("/api/books", json={"items": ids, "title": "영어만"}).get_json()["book"]
        self.assertEqual(book["subject_name"], "영어")

    def test_other_peoples_questions_are_ignored(self):
        a, auser, _ = H.signup()
        add_questions(a, n=2)
        b, _, _ = H.signup()
        ids = [q["id"] for q in quiz.all(auser)]
        r = b.post("/api/books", json={"items": ids, "title": "남의 것"})
        self.assertEqual(r.status_code, 400)               # 내 문제가 아니면 올릴 게 없다

    def test_bad_lists_refused(self):
        c, _, _ = H.signup()
        for body in ({"items": "abc", "title": "x"}, {"items": [1, 2], "title": "x"},
                     {"items": [f"id{i}" for i in range(101)], "title": "x"}):
            with self.subTest(body=str(body)[:40]):
                self.assertEqual(c.post("/api/books", json=body).status_code, 400)


class DuplicateAndRefreshTest(unittest.TestCase):
    def test_same_content_twice_refused(self):
        c, _, _ = H.signup()
        add_questions(c)
        self.assertEqual(publish(c, title="첫 번째").status_code, 201)
        r = publish(c, title="두 번째")
        self.assertEqual(r.status_code, 400)
        self.assertIn("첫 번째", r.get_json()["error"])

    def test_refresh_keeps_takers(self):
        c, user, _ = H.signup()
        add_questions(c, n=2)
        book_id = publish(c).get_json()["book"]["id"]
        t, _, _ = H.signup()
        t.post(f"/api/books/{book_id}/take", json={})
        self.assertEqual(c.post(f"/api/books/{book_id}/refresh").status_code, 400)  # 바뀐 것 없음
        c.post("/api/quiz", json={"subject": "english", "question": "new", "answer": "새"})
        r = c.post(f"/api/books/{book_id}/refresh")
        self.assertEqual(r.status_code, 200)
        book = r.get_json()["book"]
        self.assertEqual((book["count"], book["taken"], book["verified"]), (3, 1, True))
        self.assertIsNotNone(book["updated_at"])

    def test_refresh_cannot_copy_my_other_book(self):
        c, user, _ = H.signup()
        add_questions(c, subject="english", n=2)
        e_id = publish(c, subject="english", title="영어").get_json()["book"]["id"]
        c.post("/api/quiz", json={"subject": "korean", "question": "k0", "answer": "가"})
        publish(c, subject="korean", title="국어")
        for q in [q for q in quiz.all(user) if q["subject"] == "english"]:
            c.delete(f"/api/quiz/{q['id']}")
        c.post("/api/quiz", json={"subject": "english", "question": "k0", "answer": "가"})
        r = c.post(f"/api/books/{e_id}/refresh")
        self.assertEqual(r.status_code, 400)
        self.assertIn("국어", r.get_json()["error"])

    def test_only_owner_refreshes(self):
        c, _, _ = H.signup()
        add_questions(c)
        book_id = publish(c).get_json()["book"]["id"]
        other, _, _ = H.signup()
        self.assertEqual(other.post(f"/api/books/{book_id}/refresh").status_code, 404)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.author, _, _ = H.signup()
        add_questions(self.author)
        self.book_id = publish(self.author, title=H.new_name("신고될")).get_json()["book"]["id"]

    def report(self, reason="이상해요"):
        c, _, _ = H.signup()
        return c, c.post(f"/api/books/{self.book_id}/report", json={"reason": reason})

    def test_once_per_person_and_not_own(self):
        c, r = self.report()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.post(f"/api/books/{self.book_id}/report", json={}).status_code, 400)
        self.assertEqual(self.author.post(f"/api/books/{self.book_id}/report",
                                          json={}).status_code, 400)

    def test_hidden_after_three_reports(self):
        for _ in range(books.HIDE_AFTER_REPORTS - 1):
            self.report()
        viewer, _, _ = H.signup()
        self.assertIsNotNone(find_in_list(viewer, self.book_id)[0])
        _, r = self.report()
        self.assertTrue(r.get_json()["hidden"])
        # 다른 학생에게는 목록·미리 보기·가져오기 모두 안 됨
        self.assertIsNone(find_in_list(viewer, self.book_id)[0])
        self.assertEqual(viewer.get(f"/api/books/{self.book_id}").status_code, 404)
        self.assertEqual(viewer.post(f"/api/books/{self.book_id}/take",
                                     json={}).status_code, 404)
        # 올린 사람은 자기 것이 숨겨진 것을 보고, 신고 수도 본다
        mine, _ = find_in_list(self.author, self.book_id)
        self.assertTrue(mine["hidden"])
        self.assertEqual(mine["reports"], books.HIDE_AFTER_REPORTS)

    def test_hidden_book_delete_does_not_reveal_it(self):
        for _ in range(books.HIDE_AFTER_REPORTS):
            self.report()
        student, _, _ = H.signup()
        self.assertEqual(student.delete(f"/api/books/{self.book_id}").status_code, 404)
        self.assertIsNotNone(books.find(self.book_id))

    def test_reporters_are_not_shown(self):
        self.report("욕이 있어요")
        mine, _ = find_in_list(self.author, self.book_id)
        self.assertEqual(mine["report_reasons"], ["욕이 있어요"])
        self.assertNotIn("reporters", mine)
        viewer, _, _ = H.signup()
        theirs, _ = find_in_list(viewer, self.book_id)
        self.assertNotIn("reports", theirs)                 # 다른 학생은 신고 수를 모름

    def test_admin_reviews(self):
        for _ in range(books.HIDE_AFTER_REPORTS):
            self.report()
        student, _, _ = H.signup()
        self.assertEqual(student.get("/api/books?view=reported").status_code, 403)
        self.assertEqual(student.post(f"/api/books/{self.book_id}/clear-reports").status_code, 403)
        owner = H.owner_client()
        listed, _ = find_in_list(owner, self.book_id, view="reported")
        self.assertIsNotNone(listed)
        self.assertEqual(owner.post(f"/api/books/{self.book_id}/clear-reports").status_code, 200)
        self.assertIsNotNone(find_in_list(student, self.book_id)[0])   # 다시 보인다


class RemoveTest(unittest.TestCase):
    def setUp(self):
        self.author, _, _ = H.signup()
        add_questions(self.author)
        self.book_id = publish(self.author).get_json()["book"]["id"]

    def test_other_student_cannot_remove(self):
        c, _, _ = H.signup()
        self.assertEqual(c.delete(f"/api/books/{self.book_id}").status_code, 403)
        self.assertIsNotNone(books.find(self.book_id))

    def test_owner_and_admin_can_remove(self):
        owner = H.owner_client()
        self.assertEqual(owner.delete(f"/api/books/{self.book_id}").status_code, 200)
        self.assertIsNone(books.find(self.book_id))

    def test_deleting_account_removes_books(self):
        self.author.delete("/api/me", json={"password": H.PASSWORD})
        self.assertIsNone(books.find(self.book_id))

    def test_deleting_account_clears_taker_record(self):
        c, user, _ = H.signup()
        c.post(f"/api/books/{self.book_id}/take", json={})
        self.assertIn(user, books.find(self.book_id)["takers"])
        c.delete("/api/me", json={"password": H.PASSWORD})
        self.assertNotIn(user, books.find(self.book_id)["takers"])


if __name__ == "__main__":
    unittest.main()
