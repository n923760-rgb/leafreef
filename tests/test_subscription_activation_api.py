import unittest
from contextlib import contextmanager
from unittest.mock import Mock, patch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.subscription_activation_api import make_subscription_activation_router


class ActivationAPITests(unittest.TestCase):
    def setUp(self):
        self.enabled = True
        self.authorized = True
        self.cursor = Mock()
        self.db_calls = 0
        @contextmanager
        def db():
            self.db_calls += 1
            yield object()
        def auth():
            if not self.authorized:
                raise HTTPException(401)
        app = FastAPI()
        app.include_router(make_subscription_activation_router(db, auth, lambda: self.enabled))
        self.client = TestClient(app)
        self.base = "/api/admin/subscription-activation"
        self.body = {"dates":["2099-01-01"], "city_id":"abha",
                     "address":"Test address", "confirmed":True}

    def test_auth_and_disabled(self):
        self.authorized = False
        self.assertEqual(self.client.post(self.base+"/c1", json=self.body).status_code, 401)
        self.authorized = True
        self.enabled = False
        self.assertEqual(self.client.post(self.base+"/c1", json=self.body).status_code, 503)
        self.assertEqual(self.client.get(self.base+"/availability").json(), {"ready":False})
        self.assertEqual(self.db_calls, 0)

    @patch("app.subscription_activation_api.activate_first_cycle", return_value="cycle1")
    @patch("app.subscription_activation_api.activation_ready", return_value=True)
    @patch("app.subscription_activation_api.subscription_read_cursor")
    def test_validation_and_activation(self, cursor, ready, activate):
        cursor.return_value.__enter__.return_value = self.cursor
        for extra in ({"confirmed":False}, {"confirmed":1}, {"price":100}):
            self.assertEqual(self.client.post(self.base+"/c1", json={**self.body, **extra}).status_code, 422)
        activate.assert_not_called()
        response = self.client.post(self.base+"/c1", json=self.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"cycle_id":"cycle1"})
        activate.assert_called_once()
        ready.return_value = False
        self.assertEqual(self.client.post(self.base+"/c1", json=self.body).status_code, 503)
        self.assertEqual(activate.call_count, 1)
