"""Registro con correo: reglas, código de confirmación, límites y unión con Google."""

import os
import smtplib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(CEPREMIX_DB=os.path.join(tempfile.mkdtemp(), "test.db"), SMTP_HOST="", REGISTRATION_CODE="")

from fastapi import FastAPI
from fastapi.testclient import TestClient

import accounts
import mailer

GOOD = {"username": "ana", "email": "Ana.P@Gmail.com", "password": "musica88", "display_name": "Ana Pérez"}


class RegisterTests(unittest.TestCase):
    def setUp(self):
        accounts.DB_PATH = os.path.join(tempfile.mkdtemp(), "test.db")
        accounts.init_db()
        accounts.init_db()
        app = FastAPI()
        app.include_router(accounts.router)
        self.client = TestClient(app)
        self.sent = []
        self.on = True
        for target, name, value in (
            (mailer, "enabled", lambda: self.on),
            (mailer, "send_code", lambda to, code, minutes: self.sent.append((to, code))),
        ):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def post(self, path, **body):
        return self.client.post(f"/api/auth/{path}", json=body)

    def register(self, **changes):
        return self.post("register", **{**GOOD, **changes})

    def age(self, seconds):
        with accounts._connect() as c:
            c.execute("UPDATE pending_registrations SET sent_at = sent_at - ?, expires_at = expires_at - ?", (seconds, seconds))

    def google(self, **claims):
        full = {"sub": "77", "email": "ana.p@gmail.com", "email_verified": True, "name": "Ana", **claims}
        with patch.object(accounts, "_google_claims", lambda _c: full):
            return self.post("google", credential="x", code="")

    def test_account_exists_only_after_the_code(self):
        r = self.register()
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("token", r.json())
        to, code = self.sent[0]
        self.assertEqual(to, "ana.p@gmail.com")
        self.assertRegex(code, r"^\d{6}$")
        self.assertEqual(self.post("login", username="ana", password="musica88").status_code, 401)
        pending = r.json()["pending"]
        done = self.post("register/verify", pending=pending, code=f"{code[:3]} {code[3:]}")
        self.assertEqual(done.json()["user"]["display_name"], "Ana Pérez")
        self.assertEqual(self.post("register/verify", pending=pending, code=code).status_code, 410)
        for name in ("ANA", "ana.p@gmail.com", " Ana.P@Gmail.com "):
            self.assertEqual(self.post("login", username=name, password="musica88").status_code, 200)
        self.assertEqual(self.register(username="otra").json()["field"], "email")
        self.assertEqual(self.register(email="b@x.com").json()["field"], "username")

    def test_wrong_codes_expiry_and_resend(self):
        pending = self.register().json()["pending"]
        code = self.sent[0][1]
        bad = "000000" if code != "000000" else "111111"
        statuses = [self.post("register/verify", pending=pending, code=bad).status_code for _ in range(5)]
        self.assertEqual(statuses, [400] * 4 + [429])
        self.assertEqual(self.post("register/verify", pending=pending, code=code).status_code, 429)
        self.assertEqual(self.post("register/resend", pending=pending).status_code, 429)
        self.age(61)
        self.assertEqual(self.post("register/resend", pending=pending).status_code, 200)
        self.age(16 * 60)
        self.assertEqual(self.post("register/verify", pending=pending, code=self.sent[1][1]).status_code, 410)
        self.assertEqual(self.post("register/resend", pending=pending).status_code, 410)

    def test_race_for_the_same_name(self):
        a, b = self.register().json(), self.register(email="b@x.com").json()
        self.assertEqual(self.post("register/verify", pending=a["pending"], code=self.sent[0][1]).status_code, 200)
        self.assertEqual(self.post("register/verify", pending=b["pending"], code=self.sent[1][1]).status_code, 409)

    def test_rules(self):
        for email in ("", "ana", "a@b", "a b@x.com", "a@x.com\nBcc: b@x.com", "a@x.com,b@x.com", "x" * 65 + "@x.com"):
            self.assertEqual(self.register(email=email).json().get("field"), "email", email)
        for password in ("corta1", "sololetras", "1234567890", "Password123", "xana.p12345", "a1" * 37):
            self.assertEqual(self.register(password=password).json().get("field"), "password", password)
        self.assertEqual(self.sent, [])

    def test_mail_limits_and_failures(self):
        codes = [self.register(username=f"ana{i}").status_code for i in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])
        for error, status in ((OSError(), 502), (smtplib.SMTPRecipientsRefused({}), 400)):
            with patch.object(mailer, "send_code", side_effect=error):
                self.assertEqual(self.register(email=f"c{status}@x.com").status_code, status)

    def test_without_smtp_creates_unverified_account(self):
        self.on = False
        self.assertIn("token", self.register().json())
        self.assertFalse(self.client.get("/api/auth/config").json()["email_verification"])
        # Un correo sin verificar no une la cuenta con Google ni bloquea a su dueño
        self.assertNotEqual(self.google().json()["user"]["username"], "ana")

    def test_cloudflare_access_confirms_the_mail(self):
        self.on = False
        who = {"email": "ana.p@gmail.com"}
        cf = {"CF-Connecting-IP": "1.2.3.4"}
        with patch.object(accounts, "REGISTER_WITH_ACCESS", True), patch.object(accounts, "access_identity", lambda _r: who):
            self.assertEqual(self.client.get("/api/auth/config", headers=cf).json()["verification_method"], "cloudflare")
            self.assertIsNone(self.client.get("/api/auth/config").json()["verification_method"])  # red local
            r = self.client.post("/api/auth/register", json=GOOD, headers=cf).json()
            self.assertEqual((r["method"], self.sent), ("cloudflare", []))
            pending = r["pending"]
            # Ni códigos inventados ni reenvíos sirven para saltarse a Cloudflare
            self.assertEqual(self.post("register/verify", pending=pending, code="").status_code, 400)
            self.assertEqual(self.post("register/resend", pending=pending).status_code, 409)
            who["email"] = "otra@gmail.com"
            self.assertEqual(self.post("register/access", pending=pending).json()["reason"], "other_email")
            who["email"] = None
            self.assertEqual(self.post("register/access", pending=pending).status_code, 403)
            who["email"] = "Ana.P@gmail.com"
            self.assertIn("token", self.post("register/access", pending=pending).json())
            self.assertEqual(self.post("register/access", pending=pending).status_code, 410)
        self.assertEqual(self.post("login", username="ana.p@gmail.com", password="musica88").status_code, 200)

    def test_google_joins_only_verified_google_mail(self):
        for i, (email, extra, status) in enumerate((
            ("uno@gmail.com", {}, 200), ("dos@colegio.pe", {"hd": "colegio.pe"}, 200), ("tres@yahoo.com", {}, 409),
        )):
            pending = self.register(username=f"user{i}", email=email).json()["pending"]
            mine = self.post("register/verify", pending=pending, code=self.sent[-1][1]).json()["user"]
            r = self.google(sub=f"g{i}", email=email, **extra)
            self.assertEqual(r.status_code, status)
            if status == 200:
                self.assertEqual(r.json()["user"]["id"], mine["id"])
        self.google(sub="solo", email="solo@gmail.com")
        self.assertIn("Google", self.register(email="solo@gmail.com").json()["error"])


if __name__ == "__main__":
    unittest.main()
