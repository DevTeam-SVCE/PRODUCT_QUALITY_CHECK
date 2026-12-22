"""Authentication: accounts, login sessions and protected routes (partvision_backend/auth.py, api/v1/auth.py).

Runs the real FastAPI app on an in-memory SQLite database (the same harness as test_inspection_submission, whose
fake engine run is reused so a protected POST /inspections can complete)."""
import asyncio
import tempfile
import threading
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.partvision_backend import auth
from backend.partvision_backend.api.v1 import API_V1_PREFIX
from backend.partvision_backend.api.v1 import inspections as inspection_routes
from backend.partvision_backend.db.base import Base
from backend.partvision_backend.db.models import AuthSession, Inspection, User
from backend.partvision_backend.db.session import get_db_session
from backend.partvision_backend.main import app
from backend.partvision_backend.settings import Settings, get_settings
from backend.partvision_backend.storage import FileStorage, get_storage
from backend.tests import test_inspection_submission as harness  # noqa: F401  (registers JSONB -> JSON on SQLite)

PASSWORD = "correct horse battery"


class TestAuthentication(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.storage = FileStorage(root / "storage")
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.settings = Settings(_env_file=None, drawing_library_dir=None, auth_required=False,
                                 auth_allow_registration=False, auth_max_failed_logins=3)

        def db_override():
            session = self.factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db_session] = db_override
        app.dependency_overrides[get_storage] = lambda: self.storage
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.state.inspection_semaphore = threading.BoundedSemaphore(2)
        self.patches = [
            mock.patch.object(inspection_routes, "process_inspection",
                              new=lambda *a, **k: harness.TestInspectionSubmission.fake_process_inspection(None, *a, **k)),
            mock.patch.object(inspection_routes, "get_session_factory", return_value=self.factory),
        ]
        for p in self.patches:
            p.start()
        auth.login_throttle = auth.LoginThrottle()
        from backend.partvision_backend.api.v1 import auth as auth_routes
        auth_routes.login_throttle = auth.login_throttle

    def tearDown(self):
        for p in self.patches:
            p.stop()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmp.cleanup()

    def call(self, method, path, token=None, **kw):
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                return await c.request(method, path, headers=headers, **kw)

        return asyncio.run(go())

    def register(self, email="op@example.com", password=PASSWORD):
        return self.call("POST", f"{API_V1_PREFIX}/auth/register", json={"email": email, "password": password})

    def login(self, email="op@example.com", password=PASSWORD):
        return self.call("POST", f"{API_V1_PREFIX}/auth/login", json={"email": email, "password": password})

    # --- accounts ------------------------------------------------------------------------------------------

    def test_first_account_bootstraps_then_registration_closes(self):
        cfg = self.call("GET", f"{API_V1_PREFIX}/auth/config").json()
        self.assertEqual(cfg, {"auth_required": False, "registration_open": True, "has_users": False})
        r = self.register()
        self.assertEqual(r.status_code, 201, r.text)
        self.assertTrue(r.json()["access_token"])
        self.assertEqual(r.json()["user"]["email"], "op@example.com")
        self.assertFalse(self.call("GET", f"{API_V1_PREFIX}/auth/config").json()["registration_open"])
        second = self.register("other@example.com")
        self.assertEqual((second.status_code, second.json()["error_code"]), (403, "REGISTRATION_CLOSED"))

    def test_open_registration_and_duplicate_email(self):
        self.settings.auth_allow_registration = True
        self.assertEqual(self.register().status_code, 201)
        dup = self.register("OP@example.com ")  # normalised to the same address
        self.assertEqual((dup.status_code, dup.json()["error_code"]), (409, "EMAIL_ALREADY_REGISTERED"))
        self.assertEqual(self.register("b@example.com").status_code, 201)

    def test_password_is_stored_hashed_and_short_passwords_are_refused(self):
        self.assertEqual(self.register(password="short").status_code, 422)
        self.register()
        with self.factory() as s:
            user = s.scalar(select(User))
        self.assertNotIn(PASSWORD, user.password_hash)
        self.assertTrue(user.password_hash.startswith("scrypt$"))
        self.assertTrue(auth.verify_password(PASSWORD, user.password_hash))
        self.assertFalse(auth.verify_password(PASSWORD + "x", user.password_hash))

    def test_invalid_email_is_refused(self):
        self.assertEqual(self.register(email="not-an-email").status_code, 422)

    # --- login / sessions -------------------------------------------------------------------------------------

    def test_login_me_logout(self):
        self.register()
        bad = self.login(password="wrong password")
        self.assertEqual((bad.status_code, bad.json()["error_code"]), (401, "INVALID_CREDENTIALS"))
        unknown = self.login(email="nobody@example.com")
        self.assertEqual(unknown.json()["error_code"], "INVALID_CREDENTIALS")  # same answer: no account probing
        token = self.login().json()["access_token"]
        me = self.call("GET", f"{API_V1_PREFIX}/auth/me", token)
        self.assertEqual(me.json()["email"], "op@example.com")
        with self.factory() as s:
            stored = s.scalar(select(AuthSession).order_by(AuthSession.created_at.desc()))
        self.assertNotEqual(stored.token_hash, token)  # only the hash is stored
        self.assertEqual(self.call("POST", f"{API_V1_PREFIX}/auth/logout", token).status_code, 204)
        again = self.call("GET", f"{API_V1_PREFIX}/auth/me", token)
        self.assertEqual((again.status_code, again.json()["error_code"]), (401, "INVALID_SESSION"))

    def test_repeated_failures_lock_the_account_temporarily(self):
        self.register()
        for _ in range(3):
            self.assertEqual(self.login(password="wrong password").status_code, 401)
        locked = self.login()  # even the right password, while locked
        self.assertEqual((locked.status_code, locked.json()["error_code"]), (429, "TOO_MANY_LOGIN_ATTEMPTS"))

    def test_expired_session_is_refused(self):
        token = self.register().json()["access_token"]
        with self.factory() as s:
            row = s.scalar(select(AuthSession))
            row.expires_at = auth.utc_now() - timedelta(minutes=1)
            s.commit()
        r = self.call("GET", f"{API_V1_PREFIX}/auth/me", token)
        self.assertEqual((r.status_code, r.json()["error_code"]), (401, "INVALID_SESSION"))

    def test_inactive_user_cannot_log_in_or_use_a_session(self):
        token = self.register().json()["access_token"]
        with self.factory() as s:
            s.scalar(select(User)).is_active = False
            s.commit()
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.call("GET", f"{API_V1_PREFIX}/auth/me", token).status_code, 401)

    # --- protected routes -------------------------------------------------------------------------------------

    def test_optional_mode_keeps_routes_open_but_refuses_a_bad_token(self):
        self.assertEqual(self.call("GET", f"{API_V1_PREFIX}/inspections").status_code, 200)
        bad = self.call("GET", f"{API_V1_PREFIX}/inspections", "not-a-real-token")
        self.assertEqual((bad.status_code, bad.json()["error_code"]), (401, "INVALID_SESSION"))

    def test_required_mode_protects_every_api_route_but_not_health_or_auth(self):
        self.settings.auth_required = True
        for method, path in (("GET", "/inspections"), ("GET", "/library/parts"), ("POST", "/capture/sessions"),
                             ("POST", "/inspections")):
            r = self.call(method, API_V1_PREFIX + path)
            self.assertEqual((r.status_code, r.json()["error_code"]), (401, "AUTHENTICATION_REQUIRED"), path)
        self.assertEqual(self.call("GET", "/health/live").status_code, 200)
        self.assertEqual(self.call("GET", f"{API_V1_PREFIX}/auth/config").json()["auth_required"], True)
        token = self.register().json()["access_token"]
        self.assertEqual(self.call("GET", f"{API_V1_PREFIX}/inspections", token).status_code, 200)

    def test_an_authenticated_inspection_records_its_owner(self):
        self.settings.auth_required = True
        token = self.register().json()["access_token"]
        r = self.call("POST", f"{API_V1_PREFIX}/inspections", token,
                      files={"image": ("part.png", harness.PNG_BYTES, "image/png")})
        self.assertEqual(r.status_code, 200, r.text)
        with self.factory() as s:
            user = s.scalar(select(User))
            insp = s.scalar(select(Inspection))
        self.assertEqual(insp.user_id, user.id)


if __name__ == "__main__":
    unittest.main()
