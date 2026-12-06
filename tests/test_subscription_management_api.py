import unittest
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.subscription_collection_api import make_subscription_collection_router
from app.subscription_renewal_api import make_subscription_renewal_router
from app.subscription_status_api import make_subscription_status_router


class ManagementAPITests(unittest.TestCase):
    def setUp(self):
        self.enabled = False
        self.authorized = True
        self.db_calls = 0

        @contextmanager
        def db():
            self.db_calls += 1
            yield object()

        def auth():
            if not self.authorized:
                raise HTTPException(401)

        app = FastAPI()
        for factory in (make_subscription_collection_router, make_subscription_renewal_router,
                        make_subscription_status_router):
            app.include_router(factory(db, auth, lambda: self.enabled))
        self.client = TestClient(app)
        self.requests = [
            ("/api/admin/subscription-collection/c1/cycle1",
             {"request_id":"r1","amount_halalas":100,"receipt_verified":True},"receipt_verified"),
            ("/api/admin/subscription-renewal/c1",
             {"index":1,"dates":["2099-01-01"],"city_id":"abha","address":"Test address","confirmed":True},"confirmed"),
            ("/api/admin/subscription-status/c1",
             {"expected":"active","target":"paused","confirmed":True},"confirmed"),
        ]

    def test_unauthorized_and_disabled(self):
        for url, body, _ in self.requests:
            self.authorized = False
            self.assertEqual(self.client.post(url,json=body).status_code,401)
            self.authorized = True
            self.assertEqual(self.client.post(url,json=body).status_code,503)
        self.assertEqual(self.db_calls,0)

    def test_strict_confirmation_and_extra_fields(self):
        self.enabled = True
        for url, body, key in self.requests:
            for invalid in (False,1,"true"):
                self.assertEqual(self.client.post(url,json={**body,key:invalid}).status_code,422)
            self.assertEqual(self.client.post(url,json={**body,"unexpected":1}).status_code,422)
        self.assertEqual(self.db_calls,0)
