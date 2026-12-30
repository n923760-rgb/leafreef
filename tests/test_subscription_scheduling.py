import unittest
from datetime import date
from dataclasses import asdict
import json
from unittest.mock import Mock
from app.subscription_agreements import AgreementTerms
from app.subscription_scheduling import schedule_cycle


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.conn = Mock()
        terms = AgreementTerms("weekly", "Weekly", "weekly", 2, 5000, False, 1000)
        self.row = (json.dumps(asdict(terms)), "2027-01-01", "active")
        self.days = [date(2027, 1, 2), date(2027, 1, 4)]

    def schedule(self):
        return schedule_cycle(self.conn, "contract", 0, self.days, [{"item": "test"}], {"city": "Abha"})

    def test_new(self):
        self.conn.execute.return_value.fetchone.side_effect = [self.row, (0,), None]
        result = self.schedule()
        calls = self.conn.execute.call_args_list
        self.assertEqual(calls[4].args[1], (result, "contract", 0, "2027-01-01", "2027-01-08", 7000))
        self.assertEqual([call.args[1][2] for call in calls[5:]], ["2027-01-02", "2027-01-04"])

    def test_replay(self):
        self.conn.execute.return_value.fetchone.side_effect = [self.row, (0,), ("saved", "2027-01-01", "2027-01-08", 7000)]
        self.conn.execute.return_value.fetchall.return_value = [
            (day.isoformat(), '[{"item": "test"}]', '{"city": "Abha"}') for day in self.days]
        self.assertEqual(self.schedule(), "saved")
        self.assertEqual(self.conn.execute.call_count, 5)

    def test_conflict(self):
        self.conn.execute.return_value.fetchone.side_effect = [self.row, (0,), ("saved", "2027-01-01", "2027-01-08", 7000)]
        self.conn.execute.return_value.fetchall.return_value = []
        with self.assertRaises(ValueError):
            self.schedule()

    def test_paused(self):
        self.conn.execute.return_value.fetchone.return_value = (*self.row[:2], "paused")
        with self.assertRaises(ValueError):
            self.schedule()
        self.assertEqual(self.conn.execute.call_count, 2)

    def test_duplicate_dates(self):
        self.conn.execute.return_value.fetchone.return_value = self.row
        self.days = [self.days[0]] * 2
        with self.assertRaises(ValueError):
            self.schedule()
        self.assertEqual(self.conn.execute.call_count, 2)
