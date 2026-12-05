# -*- coding: utf-8 -*-
"""보안 알림 메일 — 서버장·관리자 계정 로그인을 여러 번 틀리면 메일로 알린다

설정은 web/mail.json 에 있고, 서버장이 서버 PC에서 '계정 설정 → 보안 알림
메일' 로 정합니다.

  {"to": 받을 주소,
   "smtp_host": "smtp.gmail.com", "smtp_port": 587,
   "smtp_user": 보내는 메일 주소, "smtp_password": 앱 비밀번호}

Gmail 은 평소 비밀번호로는 보낼 수 없고 '앱 비밀번호'(16자리)를 만들어
넣어야 합니다. 메일 비밀번호가 들어 있으므로 이 파일은 GitHub에 올리지 않습니다.
"""

import datetime
import re
import smtplib
import sys
import threading
from email.message import EmailMessage

from aistudy.config import APP_NAME, MAIL_PATH
from aistudy.storage import load_json, save_json


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SMTP_TIMEOUT = 15   # 메일 서버가 답이 없으면 이만큼(초) 기다리고 포기한다


def load_mail():
    return load_json(MAIL_PATH, {})


def mail_ready(conf=None):
    """보낼 수 있을 만큼 설정이 다 되었는지."""
    conf = conf if conf is not None else load_mail()
    return all(conf.get(k) for k in ("to", "smtp_host", "smtp_port",
                                     "smtp_user", "smtp_password"))


def mail_public(conf=None):
    """화면에 보여 줄 설정. 메일 비밀번호는 절대 담지 않는다."""
    conf = conf if conf is not None else load_mail()
    return {
        "to": conf.get("to") or "",
        "smtp_host": conf.get("smtp_host") or "smtp.gmail.com",
        "smtp_port": conf.get("smtp_port") or 587,
        "smtp_user": conf.get("smtp_user") or "",
        "has_password": bool(conf.get("smtp_password")),
        "ready": mail_ready(conf),
    }


def save_mail(to, smtp_host, smtp_port, smtp_user, smtp_password=None):
    """설정을 검사해서 저장한다. 비밀번호를 비워 두면 예전 것을 그대로 쓴다."""
    def text(value):                       # 글이 아니면(숫자 등) 빈 글로
        return value.strip() if isinstance(value, str) else ""
    to, smtp_user, smtp_host = text(to), text(smtp_user), text(smtp_host)
    smtp_password = smtp_password if isinstance(smtp_password, str) else ""
    if not EMAIL_RE.match(to):
        raise ValueError("알림 받을 이메일 주소를 확인해 주세요")
    if not EMAIL_RE.match(smtp_user):
        raise ValueError("보내는 메일 주소를 확인해 주세요")
    if not smtp_host:
        raise ValueError("메일 서버 주소를 적어 주세요 (Gmail 은 smtp.gmail.com)")
    try:
        if isinstance(smtp_port, bool):
            raise ValueError
        smtp_port = int(smtp_port)
    except (TypeError, ValueError):
        raise ValueError("메일 서버 포트는 숫자로 적어 주세요") from None
    if not 1 <= smtp_port <= 65535:
        raise ValueError("메일 서버 포트를 확인해 주세요 (Gmail 은 587)")

    conf = load_mail()
    password = (smtp_password or "").replace(" ", "") or conf.get("smtp_password")
    if not password:
        raise ValueError("보내는 메일의 앱 비밀번호를 적어 주세요")
    conf.update(to=to, smtp_host=smtp_host, smtp_port=smtp_port,
                smtp_user=smtp_user, smtp_password=password)
    save_json(MAIL_PATH, conf)
    return conf


def send_mail(subject, text, conf=None):
    """메일을 한 통 보낸다. 실패하면 예외를 그대로 낸다."""
    conf = conf if conf is not None else load_mail()
    if not mail_ready(conf):
        raise RuntimeError("알림 메일 설정이 끝나지 않았습니다")
    msg = EmailMessage()
    msg["Subject"] = f"[{APP_NAME}] {subject}"
    msg["From"] = conf["smtp_user"]
    msg["To"] = conf["to"]
    msg.set_content(text)
    port = int(conf["smtp_port"])
    if port == 465:                                  # 처음부터 암호화하는 방식
        server = smtplib.SMTP_SSL(conf["smtp_host"], port, timeout=SMTP_TIMEOUT)
    else:                                            # 587: 연결한 뒤 암호화
        server = smtplib.SMTP(conf["smtp_host"], port, timeout=SMTP_TIMEOUT)
        server.starttls()
    with server:
        server.login(conf["smtp_user"], conf["smtp_password"])
        server.send_message(msg)


def send_in_background(subject, text):
    """로그인 응답을 늦추지 않게 따로 보낸다. 실패해도 앱은 그대로 돌아간다.

    설정이 안 되어 있으면 조용히 넘어간다 (검은 창에만 남긴다).
    """
    conf = load_mail()
    if not mail_ready(conf):
        print("  [!] Security alert not mailed: mail is not set up.",
              file=sys.stderr, flush=True)
        return

    def run():
        try:
            send_mail(subject, text, conf)
            print("  Security alert mailed.", flush=True)
        except Exception as err:   # 메일이 안 가도 서버는 멈추면 안 된다
            print(f"  [!] Security alert mail failed: {err}",
                  file=sys.stderr, flush=True)

    threading.Thread(target=run, daemon=True).start()


def alert_login_failures(username, role, tries, lock_minutes, address, device):
    """서버장·관리자 계정 로그인을 여러 번 틀렸다고 알린다."""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    text = "\n".join([
        f"서버 PC가 아닌 기기에서 {role} 계정 로그인을 {tries}번 틀렸습니다.",
        "",
        f"  계정     : {username}",
        f"  시각     : {now}",
        f"  접속 주소: {address}",
        f"  기기     : {device or '알 수 없음'}",
        "",
        f"이 계정은 서버 PC가 아닌 기기에서 {lock_minutes}분 동안 로그인할 수 없습니다.",
        "서버 PC에서는 그대로 로그인할 수 있습니다.",
        "",
        "본인이 틀린 것이 아니라면 서버 PC에서 비밀번호와 관리 PIN을 바꿔 주세요.",
    ])
    send_in_background(f"{username} 계정 로그인 {tries}번 실패", text)
