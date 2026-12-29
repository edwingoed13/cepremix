"""Acceso con Google: solo valen tokens firmados por Google, para esta app y vigentes."""

import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CEPREMIX_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["SMTP_HOST"] = ""  # nunca mandar correos reales desde las pruebas

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

import accounts

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key=KEY, **changes):
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com", "aud": accounts.GOOGLE_CLIENT_ID, "sub": "1001",
        "email": "ana.perez@example.com", "email_verified": True, "name": "Ana Pérez",
        "iat": now, "exp": now + 3600, **changes,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test"})


class GoogleLoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        accounts.init_db()
        accounts.init_db()  # la migración se puede repetir
        app = FastAPI()
        app.include_router(accounts.router)
        cls.client = TestClient(app)

    def setUp(self):
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=KEY.public_key()))
        patcher = patch.object(accounts, "_google_keys", keys)
        patcher.start()
        self.addCleanup(patcher.stop)

    def enter(self, credential, **extra):
        return self.client.post("/api/auth/google", json={"credential": credential, **extra})

    def test_first_login_creates_account_and_second_reuses_it(self):
        first, second = self.enter(token()), self.enter(token(name="Otro nombre"))
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json()["user"]["id"], second.json()["user"]["id"])
        self.assertEqual(second.json()["user"]["display_name"], "Ana Pérez")
        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {first.json()['token']}"})
        self.assertEqual(me.json()["user"]["username"], "ana.perez")

    def test_rejects_forged_foreign_and_expired_tokens(self):
        past = int(time.time()) - 7200
        for bad in (
            token(key=OTHER_KEY), token(aud="otra-app"), token(iss="https://evil.example"),
            token(iat=past, exp=past + 60), "no-es-un-token",
            jwt.encode({"sub": "1001"}, None, algorithm="none"),
        ):
            self.assertEqual(self.enter(bad).status_code, 401)
        self.assertEqual(self.enter(token(email_verified=False)).status_code, 403)

    def test_does_not_take_over_password_account(self):
        old = self.client.post("/api/auth/register", json={"username": "luis", "email": "luis@example.com", "password": "secreta1"}).json()
        new = self.enter(token(sub="2002", email="luis@example.com")).json()
        self.assertNotEqual(old["user"]["id"], new["user"]["id"])
        self.assertTrue(new["user"]["username"].startswith("luis-"))
        for password in ("", "x"):
            r = self.client.post("/api/auth/login", json={"username": new["user"]["username"], "password": password})
            self.assertEqual(r.status_code, 401)

    def test_domain_and_registration_code_limits(self):
        with patch.object(accounts, "GOOGLE_ALLOWED_DOMAINS", {"cepreuna.info"}):
            self.assertEqual(self.enter(token(sub="3", email="tres@example.com")).status_code, 403)
            self.assertEqual(self.enter(token(sub="3", email="x@cepreuna.info")).status_code, 200)
        with patch.object(accounts, "REGISTRATION_CODE", "clave"):
            self.assertEqual(self.enter(token(sub="4", email="cuatro@example.com")).status_code, 403)
            self.assertEqual(self.enter(token(sub="4", email="cuatro@example.com"), code="clave").status_code, 200)


if __name__ == "__main__":
    unittest.main()
