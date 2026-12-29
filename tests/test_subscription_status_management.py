import unittest
from unittest.mock import Mock, patch
from app.subscription_status_management import manage_contract_status


class StatusManagementTests(unittest.TestCase):
    @patch("app.subscription_status_management.change_contract_status")
    def test_allowed(self, change):
        for expected, target in [("pending","canceled"),("active","paused"),
                                 ("paused","active"),("active","canceled"),("paused","canceled"),
                                 ("active","completed")]:
            conn = Mock()
            conn.execute.return_value.fetchone.side_effect = [(expected,), None]
            self.assertEqual(manage_contract_status(conn,"c1",expected,target,confirmed=True),target)
            change.assert_called_with(conn,"c1",expected,target)

    @patch("app.subscription_status_management.change_contract_status")
    def test_rejected(self, change):
        for expected,target,rows,confirmed in [
            ("active","paused",[("active",),(1,)],True),
            ("active","canceled",[("paused",)],True),
            ("pending","active",[],True),
            ("active","paused",[],False),
            ("canceled","active",[],True),
            ("pending","completed",[("pending",)],True),
            ("paused","completed",[("paused",)],True),
            ("completed","active",[("completed",)],True),
            ("active","completed",[("active",),(1,)],True),
        ]:
            conn = Mock()
            conn.execute.return_value.fetchone.side_effect = rows
            with self.assertRaises(ValueError):
                manage_contract_status(conn,"c1",expected,target,confirmed=confirmed)
        change.assert_not_called()
