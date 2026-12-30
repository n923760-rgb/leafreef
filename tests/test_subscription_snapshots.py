import unittest
from dataclasses import asdict, replace
from datetime import date
import json
from unittest.mock import Mock
from app.subscription_agreements import AgreementTerms
from app.subscription_snapshots import PlanDraft, canonical_json, decode_agreement
from app.subscription_contracts import create_contract
from app.subscription_scheduling import schedule_cycle


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.terms = AgreementTerms("weekly", "Weekly", "weekly", 2, 5000, False, 1000)
        self.menus = tuple(canonical_json([{"product_id": item, "quantity": 1}]) for item in ("a", "b"))
        self.draft = PlanDraft("a"*64, self.terms, "abha", self.menus)
        self.anchor = date(2027, 1, 1)
        self.days = [date(2027, 1, 4), date(2027, 1, 2)]
        self.conn = Mock()

    def test_roundtrip_and_legacy(self):
        self.assertEqual(decode_agreement(self.draft.serialize()), self.draft)
        self.assertEqual(decode_agreement(json.dumps(asdict(self.terms))), self.terms)
        with self.assertRaises(ValueError):
            decode_agreement('{"version":2}')

    def test_fingerprint(self):
        fingerprint = self.draft.fingerprint(self.anchor)
        for changed in (replace(self.draft, city_id="other"),
                        replace(self.draft, delivery_snapshots=self.menus[::-1]),
                        replace(self.draft, terms=replace(self.terms, price_halalas=6000))):
            self.assertNotEqual(changed.fingerprint(self.anchor), fingerprint)
        self.assertNotEqual(self.draft.fingerprint(self.days[0]), fingerprint)

    def test_acceptance_and_creation(self):
        with self.assertRaises(ValueError):
            create_contract(self.conn, "customer", "request", self.draft, self.anchor,
                            accepted_fingerprint="wrong")
        self.conn.execute.assert_not_called()
        self.conn.execute.return_value.fetchone.side_effect = [None, ("customer",)]
        create_contract(self.conn, "customer", "request", self.draft, self.anchor,
                        accepted_fingerprint=self.draft.fingerprint(self.anchor))
        saved = self.conn.execute.call_args_list[3].args[1][3]
        self.assertEqual(decode_agreement(saved), self.draft)

    def test_schedule_from_saved_menus(self):
        self.conn.execute.return_value.fetchone.side_effect = [
            (self.draft.serialize(), self.anchor.isoformat(), "active"), (0,), None]
        schedule_cycle(self.conn, "contract", 0, self.days, None, {"city_id": "abha"})
        rows = [call.args[1] for call in self.conn.execute.call_args_list[5:]]
        self.assertEqual([(r[2], r[3]) for r in rows],
                         [("2027-01-02", self.menus[0]), ("2027-01-04", self.menus[1])])

    def test_cannot_override_saved_menu_or_city(self):
        for contents, city in (([{"product_id": "extra"}], "abha"), (None, "other")):
            conn = Mock()
            conn.execute.return_value.fetchone.return_value = (
                self.draft.serialize(), self.anchor.isoformat(), "active")
            with self.assertRaises(ValueError):
                schedule_cycle(conn, "contract", 0, self.days, contents, {"city_id": city})
            self.assertEqual(conn.execute.call_count, 2)

    def test_invalid_menu_count(self):
        with self.assertRaises(ValueError):
            replace(self.draft, delivery_snapshots=(self.menus[0],))
