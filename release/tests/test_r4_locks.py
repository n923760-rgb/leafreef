import base64
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from test_lock import DIRECT, check_npm, check_python


class LockTests(unittest.TestCase):
    def test_verified_python_closures(self):
        self.assertEqual(len(check_python(support.REPO_ROOT,'dev')),8)
        self.assertEqual(len(check_python(support.REPO_ROOT,'test')),35)

    def test_tampered_python_lock_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=support.make_fixture(Path(tmp)/'repo')
            p=root/'release/locks/test-linux-amd64.txt'
            p.write_bytes(p.read_bytes()+b'\n')
            with self.assertRaises(ValueError): check_python(root,'test')

    def test_tampered_python_evidence_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=support.make_fixture(Path(tmp)/'repo')
            p=root/'release/locks/dev-wheel-evidence.json'
            d=json.loads(p.read_text());d['count']=0;p.write_text(json.dumps(d))
            with self.assertRaises(ValueError): check_python(root,'dev')

    def npm_fixture(self, folder):
        shutil.copy(support.REPO_ROOT/'release/locks/npm/package.json', folder/'package.json')
        p=json.loads((folder/'package.json').read_text())
        lock={'name':p['name'],'version':p['version'],'lockfileVersion':3,'packages':{'':{'dependencies':DIRECT}}}
        for name,version in DIRECT.items():
            lock['packages']['node_modules/'+name]={'version':version,'resolved':'https://registry.npmjs.org/'+name+'/-/test.tgz','integrity':'sha512-'+base64.b64encode(b'x'*64).decode()}
        (folder/'package-lock.json').write_text(json.dumps(lock))
        return lock

    def test_npm_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); self.npm_fixture(folder)
            self.assertEqual(check_npm(folder),2)

    def test_npm_rejects_registry_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); lock=self.npm_fixture(folder)
            lock['packages']['node_modules/@electric-sql/pglite']['resolved']='https://evil.example/p.tgz'
            (folder/'package-lock.json').write_text(json.dumps(lock))
            with self.assertRaises(ValueError): check_npm(folder)

    def test_npm_rejects_missing_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); lock=self.npm_fixture(folder)
            del lock['packages']['node_modules/@electric-sql/pglite']['integrity']
            (folder/'package-lock.json').write_text(json.dumps(lock))
            with self.assertRaises(ValueError): check_npm(folder)

    def test_npm_rejects_version_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); lock=self.npm_fixture(folder)
            lock['packages']['node_modules/@electric-sql/pglite']['version']='0.0.1'
            (folder/'package-lock.json').write_text(json.dumps(lock))
            with self.assertRaises(ValueError): check_npm(folder)

    def test_ci_uses_hashed_venv_and_pinned_test_postgres(self):
        for filename in ('qualification.yml','whatsapp-notifications.yml'):
            s=(support.REPO_ROOT/'.github/workflows'/filename).read_text()
            self.assertNotIn('pip install -r requirements',s)
            self.assertIn('--require-hashes -r release/locks/test-linux-amd64.txt',s)
            self.assertIn('image: postgres:17@sha256:e711be2c7ff64c9eb8883fc87571621be6caa2f943d825a49e5d20ac5b0221d7',s)
            self.assertIn('python -m venv',s)
        compose=(support.REPO_ROOT/'compose.postgres.preview.yaml').read_text()
        self.assertIn('image: ${LEAFREEF_PG_TEST_POSTGRES_IMAGE:-postgres:17@sha256:e711be2c7ff64c9eb8883fc87571621be6caa2f943d825a49e5d20ac5b0221d7}',compose)

    def test_metadata_candidate_does_not_claim_complete_install(self):
        doc = json.loads((support.REPO_ROOT/'release/locks/test-lock.json').read_text())
        self.assertEqual(doc['pythonClosure']['status'], 'REGISTRY_METADATA_CANDIDATE')
        doc['complete'] = True
        with self.assertRaises(ValueError):
            check_python(support.REPO_ROOT, 'test', doc)
        doc['complete'] = False
        doc['pythonClosure']['status'] = 'OWNER_REPORTED_HASHED_INSTALL_PASS'
        with self.assertRaises(ValueError):
            check_python(support.REPO_ROOT, 'test', doc)
