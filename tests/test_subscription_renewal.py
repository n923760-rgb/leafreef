import unittest
from datetime import date
from unittest.mock import Mock, patch
from app.subscription_agreements import AgreementTerms
from app.subscription_snapshots import PlanDraft, canonical_json
from app.subscription_renewal import renewal_preview, renew_cycle


class RenewalTests(unittest.TestCase):
    def setUp(self):
        self.anchor = date(2099, 1, 1)
        self.draft = PlanDraft("a"*64, AgreementTerms("p1", "Plan", "weekly", 2,
                               10000, True, 0), "abha",
                               (canonical_json([{"name":"A"}]), canonical_json([{"name":"B"}])))
        self.address = {"city_id":"abha", "address":"Test destination"}
        self.dates = [date(2099, 1, 8), date(2099, 1, 10)]

    def conn(self, status="active", latest=0, count=1):
        conn = Mock()
        details = ("c1", "{}", "", "", "", "", "{}", "", None, 0, None, 0,
                   None, None, None, None)
        conn.execute.return_value.fetchone.side_effect = [
            (self.draft.serialize(), self.anchor.isoformat(), status), (latest, count),
            details, (0,)]
        return conn

    def test_preview(self):
        result = renewal_preview(self.conn(), "c1", today=self.anchor)
        self.assertEqual((result["index"], result["start_date"], result["end_date"],
                          result["due_halalas"]), (1, "2099-01-08", "2099-01-15", 10000))

    @patch("app.subscription_renewal.schedule_cycle", return_value="cycle1")
    def test_renew_and_retry(self, schedule):
        for latest, count, today in [(0, 1, self.anchor), (1, 2, date(2099, 2, 1))]:
            conn = self.conn(latest=latest, count=count)
            self.assertEqual(renew_cycle(conn, "c1", 1, self.dates, self.address,
                                         confirmed=True, today=today), "cycle1")
            schedule.assert_called_with(conn, "c1", 1, self.dates, None, self.address)

    @patch("app.subscription_renewal.schedule_cycle")
    def test_invalid(self, schedule):
        for conn, index, today in [(self.conn("paused"), 1, self.anchor),
                                   (self.conn(), 2, self.anchor),
                                   (self.conn(latest=2, count=1), 3, self.anchor),
                                   (self.conn(), 1, date(2099, 1, 9))]:
            with self.assertRaises(ValueError):
                renew_cycle(conn, "c1", index, self.dates, self.address, confirmed=True, today=today)
        schedule.assert_not_called()
