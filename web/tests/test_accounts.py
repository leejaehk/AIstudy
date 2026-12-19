# -*- coding: utf-8 -*-
"""계정·보안 — 가입·로그인 잠금·비밀번호 규칙·임시 비밀번호·PIN·서버장·관리자"""

import datetime
import os
import subprocess
import sys
import unittest

import helper
from aistudy.stores import users

H = helper


class SignupTest(unittest.TestCase):
    def test_password_rule(self):
        for pw in ("abc123", "abcdefgh", "12345678"):
            with self.subTest(pw=pw):
                r = H.client().post("/api/signup", environ_base=H.PHONE, json={
                    "username": H.new_name(), "password": pw, "password2": pw,
                    "name": "a", "birth": "2010-01-01", "level": "middle", "grade": 1})
                self.assertEqual(r.status_code, 400)
        _, _, r = H.signup()
        self.assertEqual(r.status_code, 201)

    def test_compact_birth_is_saved_normally(self):
        from aistudy.stores import users
        name = H.new_name()
        r = H.client().post("/api/signup", environ_base=H.PHONE, json={
            "username": name, "password": H.PASSWORD, "password2": H.PASSWORD,
            "name": "a", "birth": "20100506", "level": "middle", "grade": 1})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(users.get(name)["birth"], "2010-05-06")
        r = H.client().post("/api/reset-password", environ_base=H.PHONE,
                            json={"username": name, "birth": "2010-05-06"})
        self.assertEqual(r.status_code, 200)

    def test_owner_name_only_from_server_pc(self):
        from aistudy.config import SERVER_OWNERS
        name = H.new_name("owner")
        SERVER_OWNERS.add(name)                       # 잠깐 서버장 명단에 넣는다
        self.addCleanup(SERVER_OWNERS.discard, name)
        _, _, r = H.signup(name, ip=H.PHONE)
        self.assertEqual(r.status_code, 403)
        _, _, r = H.signup(name, ip=H.PC)
        self.assertEqual(r.status_code, 201)

    def test_wrong_types_never_crash(self):
        cases = [("/api/signup", [1]), ("/api/login", [1]), ("/api/reset-password", [1]),
                 ("/api/signup", {"username": 1}),
                 ("/api/signup", {"username": "zz1", "password": H.PASSWORD,
                                  "birth": 20100101, "name": "a", "level": "middle", "grade": 1}),
                 ("/api/signup", {"username": "zz2", "password": H.PASSWORD,
                                  "birth": "2010-01-01", "name": 5, "level": "middle", "grade": 1}),
                 ("/api/signup", {"username": "zz3", "password": H.PASSWORD,
                                  "birth": "2010-01-01", "name": "a", "level": ["x"], "grade": 1}),
                 ("/api/login", {"username": "nobody", "password": 123})]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                r = H.client().post(path, environ_base=H.PHONE, json=body)
                self.assertLess(r.status_code, 500)


class SettingsTest(unittest.TestCase):
    def test_theme_and_dark(self):
        c, _, _ = H.signup()
        self.assertEqual(c.put("/api/theme", json={"color": "#2563EB"}).get_json()["theme"],
                         "#2563eb")
        self.assertEqual(c.put("/api/dark", json={"mode": "on"}).get_json()["dark"], "on")

    def test_wrong_types_never_crash(self):
        c, _, _ = H.signup()
        for path, body in [("/api/theme", {"color": 5}), ("/api/theme", {"color": ["#ffffff"]}),
                           ("/api/theme", [1]), ("/api/dark", {"mode": [1]}),
                           ("/api/dark", {"mode": 3}), ("/api/dark", "x")]:
            with self.subTest(path=path, body=body):
                self.assertEqual(c.put(path, json=body).status_code, 400)


class LoginLockTest(unittest.TestCase):
    def test_five_wrong_locks(self):
        _, user, _ = H.signup()
        c = H.client()
        codes = [c.post("/api/login", environ_base=H.PHONE,
                        json={"username": user, "password": "nope"}).status_code
                 for _ in range(5)]
        self.assertEqual(codes[-1], 429)
        _, r = H.login(user)                      # 맞는 비밀번호도 잠긴 동안은 안 됨
        self.assertEqual(r.status_code, 429)


class LockFileTest(unittest.TestCase):
    def test_lock_survives_server_restart(self):
        _, user, _ = H.signup()
        c = H.client()
        for _ in range(5):
            c.post("/api/login", environ_base=H.PHONE,
                   json={"username": user, "password": "nope"})
        # 서버를 새로 켠 것처럼 다른 프로그램에서 같은 자료 폴더로 로그인해 본다
        code = ("import app; c = app.app.test_client(); "
                f"r = c.post('/api/login', environ_base={{'REMOTE_ADDR': '192.168.0.10'}}, "
                f"json={{'username': '{user}', 'password': '{H.PASSWORD}'}}); "
                "print(r.status_code)")
        out = subprocess.run([sys.executable, "-c", code], cwd=H.WEB_DIR,
                             env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "429", out.stderr[-500:])

    def test_old_records_are_cleaned(self):
        import time
        from aistudy.data.locks import FailBook
        book = FailBook("find")
        book["old-address"] = (3, time.time() - 1)     # 이미 풀린 기록
        book["new-address"] = (1, time.time() + 60)
        self.assertEqual(book.get("old-address"), (0, 0))
        self.assertEqual(book.get("new-address")[0], 1)
        book.clear()


class LockRecordSizeTest(unittest.TestCase):
    def test_long_fake_username_is_cut(self):
        import io as _io
        from aistudy.config import LOCKS_PATH
        long_name = "가" * 100000                      # 아주 긴 가짜 아이디
        c = H.client()
        for path in ("/api/login", "/api/reset-password"):
            c.post(path, environ_base=H.PHONE,
                   json={"username": long_name, "password": "x", "birth": "2000-01-01"})
        with _io.open(LOCKS_PATH, encoding="utf-8") as f:
            self.assertLess(len(f.read()), 5000)          # 기록이 커지지 않는다

    def test_deleted_account_lock_not_inherited(self):
        me, user, _ = H.signup()
        c = H.client()
        for _ in range(5):
            c.post("/api/login", environ_base=H.PHONE, json={"username": user, "password": "no"})
        _, r = H.login(user)
        self.assertEqual(r.status_code, 429)
        me.delete("/api/me", json={"password": H.PASSWORD})
        H.signup(user)
        _, r = H.login(user)
        self.assertEqual(r.status_code, 200)


class SessionTest(unittest.TestCase):
    def test_password_change_logs_out_other_devices(self):
        me, user, _ = H.signup()
        other, _ = H.login(user)
        me.post("/api/password", json={"current": H.PASSWORD, "new": "newpass99",
                                       "new2": "newpass99"})
        self.assertIsNone(other.get("/api/me").get_json()["user"])
        self.assertEqual(me.get("/api/me").get_json()["user"], user)

    def test_recreated_account_rejects_old_cookie(self):
        first, user, _ = H.signup()
        old, _ = H.login(user)
        first.delete("/api/me", json={"password": H.PASSWORD})
        H.signup(user)
        self.assertIsNone(old.get("/api/me").get_json()["user"])


class TempPasswordTest(unittest.TestCase):
    def reset(self, user):
        return H.client().post("/api/reset-password", environ_base=H.PHONE,
                               json={"username": user, "birth": "2010-05-06"})

    def test_flow(self):
        _, user, _ = H.signup()
        self.assertEqual(self.reset(user).status_code, 200)
        _, r = H.login(user)                                  # 예전 비밀번호
        self.assertEqual(r.status_code, 401)
        c, r = H.login(user, "123456")
        self.assertTrue(r.get_json()["pw_temp"])
        self.assertEqual(c.get("/api/quiz").status_code, 403)  # 바꾸기 전엔 막힘
        r = c.post("/api/password", json={"current": "123456", "new": "fresh123",
                                          "new2": "fresh123"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.get("/api/quiz").status_code, 200)

    def test_expired_temp_password(self):
        _, user, _ = H.signup()
        self.reset(user)
        c, _ = H.login(user, "123456")
        data = users.all()
        data[user]["pw_temp_until"] = (datetime.datetime.now()
                                       - datetime.timedelta(minutes=1)).isoformat()
        users._save(data)
        r = c.post("/api/password", json={"current": "123456", "new": "fresh123",
                                          "new2": "fresh123"})
        self.assertEqual(r.status_code, 401)
        _, r = H.login(user, "123456")
        self.assertEqual(r.status_code, 401)


class PinChangeTest(unittest.TestCase):
    def setUp(self):
        owner = H.owner_client()
        _, self.user, _ = H.signup()
        owner.post(f"/api/owner/accounts/{self.user}/admin", json={"admin": True})
        self.c, _ = H.login(self.user, ip=H.PC, pin="123456")
        from aistudy.api import account
        self.addCleanup(account._login_fails.clear)

    def change(self, current, new="246810", ip=H.PC):
        return self.c.put("/api/pin", environ_base=ip, json={
            "current_pin": current, "pin": new, "pin2": new})

    def test_needs_current_pin_not_password(self):
        r = self.c.put("/api/pin", environ_base=H.PC, json={
            "password": H.PASSWORD, "pin": "246810", "pin2": "246810"})
        self.assertEqual(r.status_code, 400)               # 비밀번호로는 안 됨
        self.assertEqual(self.change("123456").status_code, 200)
        self.assertEqual(self.change("123456", "135790").status_code, 400)   # 옛 PIN
        self.assertEqual(self.change("246810", "135790").status_code, 200)

    def test_wrong_current_pin_locks(self):
        codes = [self.change("000000").status_code for _ in range(3)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(self.change("123456").status_code, 429)   # 맞아도 잠긴 동안은 안 됨

    def test_only_on_server_pc(self):
        self.assertEqual(self.change("123456", ip=H.PHONE).status_code, 403)


class OwnerAndAdminTest(unittest.TestCase):
    def test_owner_needs_pin_and_default_pin_is_pc_only(self):
        owner = H.owner_client()                       # 계정 준비 (PIN 바꿔 둠)
        self.assertTrue(owner.get("/api/me").get_json()["owner"])
        _, r = H.login(H.OWNER, ip=H.PHONE)
        self.assertTrue(r.get_json().get("need_pin"))
        _, r = H.login(H.OWNER, ip=H.PHONE, pin=H.OWNER_PIN)
        self.assertEqual(r.status_code, 200)

        c, user, _ = H.signup()                        # 새 관리자는 처음 PIN
        owner.post(f"/api/owner/accounts/{user}/admin", json={"admin": True})
        _, r = H.login(user, ip=H.PHONE, pin="123456")
        self.assertEqual(r.status_code, 403)
        _, r = H.login(user, ip=H.PC, pin="123456")
        self.assertEqual(r.status_code, 200)

    def test_only_owner_controls_server_and_admins(self):
        owner = H.owner_client()
        _, admin_user, _ = H.signup()
        owner.post(f"/api/owner/accounts/{admin_user}/admin", json={"admin": True})
        admin, r = H.login(admin_user, ip=H.PC, pin="123456")
        student, student_user, _ = H.signup()
        for c in (admin, student):
            with self.subTest(who="admin" if c is admin else "student"):
                self.assertEqual(c.post("/api/shutdown").status_code, 403)
                self.assertEqual(c.post("/api/restart").status_code, 403)
                self.assertEqual(c.post(f"/api/owner/accounts/{student_user}/admin",
                                        json={"admin": True}).status_code, 403)
        self.assertEqual(admin.delete(f"/api/admin/users/{H.OWNER}").status_code, 400)
        self.assertEqual(admin.patch(f"/api/admin/users/{H.OWNER}",
                                     json={"member": False}).status_code, 400)

    def test_text_false_is_not_yes(self):
        owner = H.owner_client()
        _, user, _ = H.signup()
        self.assertEqual(owner.post(f"/api/owner/accounts/{user}/admin",
                                    json={"admin": "false"}).status_code, 400)
        self.assertFalse(users.is_admin(user))
        self.assertEqual(owner.patch(f"/api/admin/users/{user}",
                                     json={"member": "no"}).status_code, 400)
        self.assertFalse(users.is_member(user))

    def test_owner_lock_is_separate_for_pc(self):
        from aistudy.api import account
        H.owner_client()
        self.addCleanup(account._login_fails.clear)    # 다른 시험에 영향 없게
        for _ in range(3):
            H.login(H.OWNER, password="wrong", ip=H.PHONE)
        _, r = H.login(H.OWNER, ip=H.PHONE, pin=H.OWNER_PIN)
        self.assertEqual(r.status_code, 429)
        _, r = H.login(H.OWNER, ip=H.PC, pin=H.OWNER_PIN)
        self.assertEqual(r.status_code, 200)


class MailTestDoesNotBlockTest(unittest.TestCase):
    def test_others_are_served_while_mail_is_slow(self):
        import threading
        import time
        from unittest import mock
        from aistudy.api import owner as owner_api
        owner = H.owner_client()

        def slow_send(*args, **kwargs):              # 메일 서버가 아주 느린 경우
            time.sleep(2)
        took = {}

        def ping():
            start = time.time()
            H.client().get("/api/ping")
            took["ping"] = time.time() - start
        with mock.patch.object(owner_api, "send_mail", slow_send):
            mail = threading.Thread(
                target=lambda: owner.post("/api/owner/mail/test", environ_base=H.PC))
            mail.start()
            time.sleep(0.3)                          # 메일을 보내는 중에
            ping()                                   # 다른 사람이 요청한다
            mail.join()
        self.assertLess(took["ping"], 1.0)


class BrokenDateTest(unittest.TestCase):
    def test_server_starts_with_bad_date(self):
        _, user, _ = H.signup()
        data = users.all()
        data[user]["member"] = True
        data[user]["member_until"] = "2026/12/31"     # 망가진 날짜
        users._save(data)
        out = subprocess.run([sys.executable, "-c", "import app"], cwd=H.WEB_DIR,
                             env=dict(os.environ), capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
