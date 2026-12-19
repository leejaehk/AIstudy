# -*- coding: utf-8 -*-
"""학습 계획·시험 계획·시간 재기·결제"""

import datetime
import unittest

import helper
from aistudy.stores import payments, plans

H = helper
TODAY = datetime.date.today()


def day(n):
    return (TODAY + datetime.timedelta(days=n)).isoformat()


def planned_today(c):
    return c.get("/api/stats").get_json()["today"]["planned"]


class PlanTest(unittest.TestCase):
    def test_patch_time_keeps_end(self):
        c, user, _ = H.signup()
        c.post("/api/plans", json={"text": "숙제", "time": "08:00", "end": "09:00"})
        pid = plans.all(user)["items"][0]["id"]
        c.patch(f"/api/plans/{pid}", json={"time": "07:00"})
        item = plans.all(user)["items"][0]
        self.assertEqual((item["time"], item["end"]), ("07:00", "09:00"))

    def test_toggle_counts_once_per_new_done(self):
        c, user, _ = H.signup()
        c.post("/api/plans", json={"text": "숙제"})
        pid = plans.all(user)["items"][0]["id"]
        for done in (True, True, False, True):
            c.patch(f"/api/plans/{pid}", json={"done": done})
        self.assertEqual(planned_today(c), 2)

    def test_wrong_types_never_crash(self):
        c, _, _ = H.signup()
        cases = [
            ("POST", "/api/plans", {"text": 123}),
            ("POST", "/api/plans", {"text": "a", "time": 930}),
            ("POST", "/api/plans", {"text": "a", "repeat": ["daily"]}),
            ("POST", "/api/plans", [1]),
            ("PUT", "/api/exam", {"title": 5, "date": "2027-01-01"}),
            ("PUT", "/api/exam", {"date": 20270101}),
        ]
        for method, path, body in cases:
            with self.subTest(path=path, body=body):
                self.assertLess(c.open(path, method=method, json=body).status_code, 500)


class BankTest(unittest.TestCase):
    def test_student_sees_bank_and_order_code(self):
        c, user, _ = H.signup()
        b = c.get("/api/billing").get_json()
        self.assertEqual(b["bank"]["number"], "000-0000-0000")
        order = c.post("/api/billing/checkout", json={"plan": "m1"}).get_json()["order"]
        self.assertEqual(len(order["code"]), 6)
        self.assertIsNone(H.owner_client().get("/api/billing").get_json()["bank"])  # 관리자는 안 봄

    def test_admin_home_counts_pending_orders(self):
        c, _, _ = H.signup()
        owner = H.owner_client()
        before = owner.get("/api/usage").get_json()["pending_orders"]
        c.post("/api/billing/checkout", json={"plan": "m1"})
        self.assertEqual(owner.get("/api/usage").get_json()["pending_orders"], before + 1)
        self.assertNotIn("pending_orders", c.get("/api/usage").get_json())   # 학생은 없음

    def test_only_owner_on_pc_with_pin_can_change_bank(self):
        from aistudy.data.bank import load_bank
        owner = H.owner_client()
        body = {"bank": "새은행", "number": "111-222-333", "holder": "주인", "current_pin": H.OWNER_PIN}
        self.assertEqual(owner.put("/api/owner/bank", environ_base=H.PHONE, json=body).status_code, 403)
        self.assertEqual(owner.put("/api/owner/bank", environ_base=H.PC,
                                   json={**body, "current_pin": "000000"}).status_code, 400)
        self.assertEqual(owner.put("/api/owner/bank", environ_base=H.PC,
                                   json={**body, "number": "abc"}).status_code, 400)
        student, _, _ = H.signup()
        self.assertEqual(student.get("/api/owner/bank").status_code, 403)
        self.assertEqual(owner.put("/api/owner/bank", environ_base=H.PC, json=body).status_code, 200)
        self.assertEqual(load_bank()["number"], "111-222-333")
        owner.put("/api/owner/bank", environ_base=H.PC,       # 다른 시험을 위해 되돌린다
                  json={"bank": "시험은행", "number": "000-0000-0000", "holder": "시험",
                        "current_pin": H.OWNER_PIN})

    def test_no_bank_means_no_orders(self):
        import os
        from aistudy.config import BANK_PATH
        from aistudy.data.bank import save_bank
        os.remove(BANK_PATH)
        self.addCleanup(save_bank, "시험은행", "000-0000-0000", "시험")
        c, user, _ = H.signup()
        r = c.post("/api/billing/checkout", json={"plan": "m1"})
        self.assertEqual(r.status_code, 400)
        self.assertIsNone(c.get("/api/billing").get_json()["bank"])


class FixedBugsTest(unittest.TestCase):
    def test_auto_plan_near_limit_keeps_old_plans(self):
        c, user, _ = H.signup()
        c.put("/api/exam", json={"title": "기말", "date": day(30)})
        c.post("/api/plans/auto", json={"minutes": 60, "start": "19:00", "repeat": "daily"})
        before = len(plans.all(user, every=True)["items"])
        row = plans._load(user)
        while len(row["items"]) < plans.MAX_ITEMS:          # 계획을 한도까지 채운다
            row["items"].append({"id": f"x{len(row['items'])}", "text": "채움", "repeat": "",
                                 "done_days": None, "done_at": None, "auto": False})
        plans._save(user, row)
        r = c.post("/api/plans/auto", json={"minutes": 120, "start": "18:00", "repeat": "daily"})
        self.assertEqual(r.status_code, 400)
        autos = [i for i in plans.all(user, every=True)["items"] if i.get("auto")]
        self.assertTrue(autos)                               # 예전 자동 계획이 남아 있다
        self.assertGreaterEqual(before, 1)

    def test_midnight_exactly_refused(self):
        c, _, _ = H.signup()
        c.put("/api/exam", json={"title": "기말", "date": day(30)})
        r = c.post("/api/plans/auto", json={"minutes": 20, "start": "23:40", "repeat": "daily"})
        self.assertEqual(r.status_code, 400)

    def test_untick_does_not_happen_when_repeat_stays_off(self):
        c, user, _ = H.signup()
        c.post("/api/plans", json={"text": "숙제"})
        pid = plans.all(user)["items"][0]["id"]
        c.patch(f"/api/plans/{pid}", json={"done": True})
        c.patch(f"/api/plans/{pid}", json={"text": "숙제2", "repeat": ""})
        self.assertTrue(plans.all(user)["items"][0]["done_at"])

    def test_auto_renew_text_false_refused(self):
        c, user, _ = H.signup()
        self.assertEqual(c.post("/api/billing/auto-renew", json={"on": "false"}).status_code, 400)
        from aistudy.stores import users
        self.assertFalse(users.get(user).get("auto_renew"))

    def test_home_goal_uses_real_limit(self):
        c, _, _ = H.signup()
        c.patch("/api/subjects/korean", json={"limit": 999})
        data = c.get("/api/usage").get_json()
        self.assertEqual(data["goal"], sum(s["limit"] for s in data["subjects"]))


class ExamPlanTest(unittest.TestCase):
    def setUp(self):
        self.c, self.user, _ = H.signup()
        self.c.put("/api/exam", json={"title": "기말", "date": day(30)})

    def auto_items(self):
        return [i for i in plans.all(self.user, every=True)["items"] if i.get("auto")]

    def test_timer_counts_planned_once(self):
        self.c.post("/api/plans/auto", json={"minutes": 60, "start": "19:00",
                                              "repeat": "daily"})
        first = self.auto_items()[0]
        for minutes in (first["minutes"], 5, 5):
            self.c.post(f"/api/plans/{first['id']}/spend", json={"minutes": minutes})
        self.assertEqual(planned_today(self.c), 1)

    def test_moving_exam_moves_auto_plans(self):
        self.c.post("/api/plans/auto", json={"minutes": 60, "start": "19:00",
                                              "repeat": "daily"})
        self.c.put("/api/exam", json={"title": "기말", "date": day(5)})
        self.assertEqual({i["until"] for i in self.auto_items()}, {day(5)})

    def test_past_midnight_refused(self):
        r = self.c.post("/api/plans/auto", json={"minutes": 60, "start": "23:30",
                                                  "repeat": "daily"})
        self.assertEqual(r.status_code, 400)

    def test_manual_plans_survive_regenerate(self):
        self.c.post("/api/plans", json={"text": "직접 적은 계획"})
        for _ in range(2):
            self.c.post("/api/plans/auto", json={"minutes": 60, "start": "19:00",
                                                  "repeat": "daily"})
        texts = [i["text"] for i in plans.all(self.user, every=True)["items"]]
        self.assertIn("직접 적은 계획", texts)


class BillingTest(unittest.TestCase):
    def test_others_cannot_wipe_my_order(self):
        victim, vuser, _ = H.signup()
        victim.post("/api/billing/checkout", json={"plan": "m12"})
        order = payments.pending(vuser)[0]["id"]
        attacker, _, _ = H.signup()
        codes = [attacker.post("/api/billing/checkout", json={"plan": "m1"}).status_code
                 for _ in range(10)]
        self.assertEqual(codes.count(201), payments.PENDING_MAX)
        self.assertIsNotNone(payments.find(order))

    def test_cancel_only_own_order(self):
        a, auser, _ = H.signup()
        a.post("/api/billing/checkout", json={"plan": "m1"})
        order = payments.pending(auser)[0]["id"]
        b, _, _ = H.signup()
        self.assertEqual(b.post(f"/api/billing/cancel/{order}").status_code, 404)

    def test_never_member_gets_no_auto_order(self):
        c, user, _ = H.signup()
        c.post("/api/billing/auto-renew", json={"on": True})
        c.get("/api/billing")
        self.assertFalse([o for o in payments.all(user) if o.get("auto")])

    def test_admin_confirm_extends_once(self):
        c, user, _ = H.signup()
        c.post("/api/billing/checkout", json={"plan": "m1"})
        order = payments.pending(user)[0]["id"]
        owner = H.owner_client()
        self.assertEqual(owner.post(f"/api/admin/payments/{order}/confirm").status_code, 200)
        self.assertEqual(owner.post(f"/api/admin/payments/{order}/confirm").status_code, 400)
        me = c.get("/api/me").get_json()
        self.assertTrue(me["member"])
        self.assertEqual(me["member_until"], day(29))   # 오늘부터 30일 (오늘 포함)

    def test_wrong_types_never_crash(self):
        c, _, _ = H.signup()
        for path, body in [("/api/billing/checkout", [1]),
                           ("/api/billing/checkout", {"plan": ["m1"]}),
                           ("/api/billing/auto-renew", "x"),
                           ("/api/billing/auto-renew", {"plan": ["m1"]})]:
            with self.subTest(path=path, body=body):
                self.assertLess(c.post(path, json=body).status_code, 500)


if __name__ == "__main__":
    unittest.main()
