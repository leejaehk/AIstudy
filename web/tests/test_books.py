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


if __name__ == "__main__":
    unittest.main()
