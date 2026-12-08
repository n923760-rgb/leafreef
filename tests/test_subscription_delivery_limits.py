"""Recurring offer writes share the agreement limit without rewriting legacy data."""
import sqlite3
import unittest

from fastapi import HTTPException
from pydantic import ValidationError

from app import config_documents, subscriptions
from app.subscription_agreements import AgreementTerms, recurring_delivery_limit


class SubscriptionDeliveryLimitTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('CREATE TABLE config (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.addCleanup(self.conn.close)
        self.plan = {
            'id': 'monthly', 'name': 'باقة شهرية', 'description': 'خضار مجهزة',
            'cadence': 'monthly', 'deliveries': 28, 'price_halalas': 10000,
            'delivery_included': True, 'enabled': True,
        }

    def save(self, plans, **settings):
        before = subscriptions.read(self.conn)
        offers = subscriptions.Offers.model_validate({
            **before['offers'], 'plans': plans, **settings,
        })
        return subscriptions.update(self.conn, before['revision'], offers, [], set())[1]

    def legacy(self):
        offers = subscriptions.Offers.model_validate({
            'enabled': True, 'plans': [dict(self.plan, deliveries=31)],
        })
        config_documents.write_items(self.conn, subscriptions.KEY, [offers.model_dump()])
        return subscriptions.read(self.conn)

    def test_contract_and_offer_boundaries(self):
        for cadence, limit in [('weekly', 7), ('monthly', 28)]:
            self.assertEqual(recurring_delivery_limit(cadence), limit)
            plan = dict(self.plan, cadence=cadence, deliveries=limit)
            terms = AgreementTerms(plan['id'], plan['name'], cadence, limit,
                                   plan['price_halalas'], True, 0)
            self.assertEqual(terms.deliveries, self.save([plan])['offers']['plans'][0]['deliveries'])
            with self.assertRaises(ValueError):
                AgreementTerms(plan['id'], plan['name'], cadence, limit + 1,
                               plan['price_halalas'], True, 0)
        with self.assertRaises(ValidationError):
            self.save([dict(self.plan, cadence='weekly', deliveries=8)])

    def test_new_unschedulable_plans_rejected_without_writes(self):
        for count in (29, 30, 31):
            for enabled in (False, True):
                before = subscriptions.read(self.conn)
                with self.subTest(count=count, enabled=enabled), self.assertRaises(HTTPException) as error:
                    self.save([dict(self.plan, deliveries=count, enabled=enabled)])
                self.assertEqual(error.exception.status_code, 422)
                self.assertEqual(subscriptions.read(self.conn), before)

    def test_legacy_read_and_unrelated_save_preserve_owner_data(self):
        before = self.legacy()
        legacy = before['offers']['plans'][0]
        visible = subscriptions.public(self.conn, [], [])
        self.assertEqual(visible['mode'], 'inquiry')
        self.assertEqual(visible['plans'][0]['deliveries'], 31)
        saved = self.save([legacy, dict(self.plan, id='valid')], headline='باقات جديدة')
        self.assertEqual(saved['offers']['plans'][0], legacy)
        self.assertEqual(saved['offers']['plans'][1]['deliveries'], 28)

    def test_legacy_edit_requires_correction_but_disabling_is_allowed(self):
        legacy = self.legacy()['offers']['plans'][0]
        before = subscriptions.read(self.conn)
        with self.assertRaises(HTTPException) as error:
            self.save([dict(legacy, price_halalas=12000)])
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(subscriptions.read(self.conn), before)
        disabled = self.save([dict(legacy, enabled=False)], enabled=False)
        self.assertEqual(disabled['offers']['plans'][0]['deliveries'], 31)
        with self.assertRaises(HTTPException):
            self.save([legacy], enabled=True)
        corrected = self.save([dict(legacy, deliveries=28)], enabled=True)
        self.assertEqual(corrected['offers']['plans'][0]['deliveries'], 28)

    def test_stale_revision_does_not_overwrite(self):
        before = self.legacy()
        self.save([before['offers']['plans'][0]], headline='باقة جديدة')
        current = subscriptions.read(self.conn)
        with self.assertRaises(HTTPException) as error:
            subscriptions.update(self.conn, before['revision'], subscriptions.Offers(), [], set())
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(subscriptions.read(self.conn), current)
