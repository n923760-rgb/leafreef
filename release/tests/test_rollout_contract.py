"""Fail-closed image-only Compose configuration tests."""
import copy
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deploy import rollout


class RolloutContractTests(unittest.TestCase):
    def test_only_app_image_may_change(self):
        before = {'name': 'leafreef-test', 'services': {
            'leafreef': {'image': 'old', 'environment': {'CHECKOUT': '0'}},
            'postgres': {'image': 'db'}}, 'volumes': {'data': {}}}
        after = copy.deepcopy(before)
        after['services']['leafreef']['image'] = 'new'
        rollout.assert_image_only(before, after, 'new')
        for path, value in (('postgres', {'image': 'other'}), ('leafreef', {'image': 'new', 'environment': {'CHECKOUT': '1'}})):
            changed = copy.deepcopy(after)
            changed['services'][path] = value
            with self.assertRaises(RuntimeError):
                rollout.assert_image_only(before, changed, 'new')
        after['volumes'] = {}
        with self.assertRaises(RuntimeError):
            rollout.assert_image_only(before, after, 'new')
