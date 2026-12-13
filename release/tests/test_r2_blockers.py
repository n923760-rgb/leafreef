"""R2 regression vectors for confirmed contract, redaction and evidence defects."""
import hashlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

import support
from artifact_inventory import inspect_frozen
from ci import evidence_bundle as eb
from ci.sanitize_junit import sanitize_tree
from generate_release_manifest import ManifestError, dump_manifest, parse_junit
from schema_contract import schema_violations
from source_fingerprint import FingerprintError, compute_fingerprint
from validate_release_manifest import validate


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = support.make_fixture(Path(self.temp.name) / 'source')

    def test_short_git_ids_rejected_by_generator(self):
        for kwargs in ({'commit': 'c5a09ab5'}, {'tree': '24db73a8'}):
            with self.assertRaises(ManifestError):
                support.manifest_for(self.root, **kwargs)

    def test_short_git_ids_rejected_by_validator(self):
        manifest = support.manifest_for(self.root)
        manifest['source']['commit'] = 'c5a09ab5'
        p = support.write_manifest(self.root, manifest)
        self.assertFalse(validate(p, self.root).ok)

    def test_generator_satisfies_real_draft_2020_schema(self):
        from jsonschema import Draft202012Validator
        from schema_contract import SCHEMA_PATH
        schema = json.loads(SCHEMA_PATH.read_text())
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(support.manifest_for(self.root))

    def test_wrong_nested_type_rejected_without_traceback(self):
        manifest = support.manifest_for(self.root)
        manifest['build']['baseImage'] = []
        p = support.write_manifest(self.root, manifest)
        self.assertFalse(validate(p, self.root).ok)

    def test_false_complete_suite_partition_rejected(self):
        manifest = support.manifest_for(self.root)
        manifest['evidence']['completeness'] = 'complete'
        manifest['evidence']['unverifiedSuites'] = []
        p = support.write_manifest(self.root, manifest)
        self.assertIn('V074', {x['code'] for x in validate(p, self.root).violations})

    def test_forged_result_counts_rejected(self):
        folder = Path(self.temp.name) / 'junit'
        support.junit(folder / 'identity-results.xml', 'identity', 2, failures=1)
        manifest = support.manifest_for(self.root, junit_dirs=(folder,))
        manifest['evidence']['suites'][0]['failures'] = 0
        p = support.write_manifest(self.root, manifest)
        self.assertIn('V071', {x['code'] for x in validate(p, self.root, evidence_root=folder).violations})

    def test_ci_requires_actual_evidence_files(self):
        p = support.write_manifest(self.root, support.manifest_for(self.root))
        self.assertIn('V071', {x['code'] for x in validate(p, self.root, 'ci').violations})

    def test_evidence_filename_traversal_rejected(self):
        folder = Path(self.temp.name) / 'junit'
        support.junit(folder / 'identity-results.xml', 'identity', 2)
        manifest = support.manifest_for(self.root, junit_dirs=(folder,))
        manifest['evidence']['suites'][0]['file'] = '../identity-results.xml'
        p = support.write_manifest(self.root, manifest)
        self.assertIn('V071', {x['code'] for x in validate(p, self.root, evidence_root=folder).violations})


class FrozenTests(unittest.TestCase):
    def test_physical_inventory_matches_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'file.txt'; p.write_text('data')
            self.assertEqual(inspect_frozen(tmp)['physicalFileCount'], 1)

    def test_cache_and_compiled_binary_rejected(self):
        for name in ('__pycache__', '.pytest_cache', 'node_modules', 'a.pyc', 'a.so'):
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / name; p.write_text('data')
                with self.assertRaises(ValueError):
                    inspect_frozen(tmp)

    def test_directory_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            (Path(tmp) / 'link').symlink_to(other, target_is_directory=True)
            with self.assertRaises(FingerprintError):
                compute_fingerprint(tmp)
            with self.assertRaises(ValueError):
                inspect_frozen(tmp)

    def test_evidence_cannot_be_inside_frozen_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'release/evidence').mkdir(parents=True)
            with self.assertRaises(ValueError):
                inspect_frozen(tmp)


class RedactionTests(unittest.TestCase):
    def test_free_form_output_never_uploaded(self):
        root = ET.fromstring('''<testsuites weird="secret-attribute"><testsuite name="اختبار عربي" tests="1">
        <system-out>unknown-secret-here</system-out><properties><property name="x" value="arbitrary-value"/></properties>
        <testcase name="test_quote" classname="tests.example" arbitrary="arbitrary-attribute">
        <failure message="private-message">raw customer text<details>private nested value</details>private tail</failure>
        <system-err>arbitrary-stderr</system-err></testcase></testsuite></testsuites>''')
        t = ET.ElementTree(root); sanitize_tree(t, Path('/workspace'))
        out = ET.tostring(root, encoding='unicode')
        for value in ('secret-attribute','unknown-secret-here','arbitrary-value','arbitrary-attribute','private-message','raw customer text','private nested value','private tail','arbitrary-stderr'):
            self.assertNotIn(value, out)
        self.assertIn('اختبار عربي', out)
        self.assertIn('test_quote', out)
        self.assertEqual(len(root.findall('.//failure')), 1)
        sanitize_tree(t, Path('/workspace'))
        self.assertEqual(ET.tostring(root, encoding='unicode'), out)

    def test_secret_patterns_preserve_hash(self):
        from redaction import redact
        h = 'a' * 64
        values = ['ADMIN_PASSWORD="secret value"', 'Authorization: Basic dGVzdDpzZWNyZXQ=',
                  'postgresql://alice:mysecret@db/db', 'github_pat_' + 'A'*30,
                  '-----BEGIN PRIVATE KEY-----\nABCDEF123\n-----END PRIVATE KEY-----',
                  'someone@example.com', '0501234567']
        for value in values:
            self.assertEqual(redact(value), '<redacted>')
        self.assertEqual(redact(h), h)


    def test_node_junit_top_level_cases_preserve_outcomes(self):
        tree = ET.ElementTree(ET.fromstring(
            '<testsuites>'
            '<testcase name="plain-pass"/>'
            '<testcase name="plain-failure">'
            '<failure>private-data</failure>'
            '</testcase>'
            '<testcase name="plain-skip"><skipped/></testcase>'
            '<testsuite name="nested">'
            '<testcase name="nested-pass"/>'
            '</testsuite>'
            '<system-out>private-output</system-out>'
            '</testsuites>'
        ))

        sanitize_tree(tree, Path("/workspace"))

        cases = list(tree.iter("testcase"))

        self.assertEqual(len(cases), 4)
        self.assertEqual(
            sum(c.find("failure") is not None for c in cases), 1
        )
        self.assertEqual(
            sum(c.find("skipped") is not None for c in cases), 1
        )

        output = ET.tostring(tree.getroot())

        self.assertNotIn(b"private-data", output)
        self.assertNotIn(b"private-output", output)

        sanitize_tree(tree, Path("/workspace"))

        self.assertEqual(
            ET.tostring(tree.getroot()), output
        )

    def test_unknown_wrapper_cannot_hide_test_case(self):
        tree = ET.ElementTree(ET.fromstring('<testsuite><wrapper><testcase><failure/></testcase></wrapper></testsuite>'))
        with self.assertRaises(ValueError):
            sanitize_tree(tree, Path('/workspace'))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.source = {'commit': 'a'*40, 'tree': 'b'*40, 'fingerprint': 'c'*64, 'fileCount': 234}
        self.run = {'id': 1, 'path': eb.QUAL, 'head_repository': {'full_name': eb.REPOSITORY},
                    'repository': {'full_name': eb.REPOSITORY}, 'head_sha': self.source['commit'],
                    'head_branch': 'main', 'event': 'push', 'status': 'completed', 'conclusion': 'success', 'run_attempt': 2}

    def test_pull_request_or_wrong_attempt_rejected(self):
        self.assertEqual(eb.verified_run(self.run, eb.QUAL, self.source, 1), self.run)
        for key, val in [('event','pull_request'), ('head_sha','d'*40), ('conclusion','failure')]:
            with self.assertRaises(ValueError):
                eb.verified_run(dict(self.run, **{key:val}), eb.QUAL, self.source, 1)
        meta = dict(version=1, repository=eb.REPOSITORY, workflow=eb.QUAL, job='native-postgres',
                    runId=1, runAttempt=1, event='push', source=self.source,
                    results=[{'file':'native-results.xml'}])
        with self.assertRaises(ValueError):
            eb.validate_origin(meta, 'native-postgres', self.source, self.run)
        meta['runAttempt'] = 2
        eb.validate_origin(meta, 'native-postgres', self.source, self.run)

    def test_archive_digest_and_traversal(self):
        for name in ('../native-results.xml','native-results.xml'):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                z.writestr(name, '<testsuite/>'); z.writestr(eb.META,'{}')
            raw = buf.getvalue()
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    eb.extract_artifact(raw, 'sha256:'+'a'*64, 'native-postgres', Path(tmp))
                if name.startswith('..'):
                    with self.assertRaises(ValueError):
                        eb.extract_artifact(raw, 'sha256:'+hashlib.sha256(raw).hexdigest(), 'native-postgres', Path(tmp))
                else:
                    eb.extract_artifact(raw, 'sha256:'+hashlib.sha256(raw).hexdigest(), 'native-postgres', Path(tmp))

    def test_mandatory_count_and_actual_failure(self):
        from ci.sanitize_junit import sanitize_file
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp); name = 'native-results.xml'
            for count, fails, skips in ((74,0,0),(77,0,0),(79,0,0),(78,1,0),(78,0,1),(78,0,0)):
                support.junit(folder/name,'native-postgres',count,failures=fails,skipped=skips)
                sanitize_file(folder/name, folder)
                if count != 78 or fails or skips:
                    with self.assertRaises(ValueError):
                        eb.read_results(folder,(name,),require_green=True)
                else:
                    self.assertEqual(eb.read_results(folder,(name,),require_green=True)[0]['cases'],78)

    def test_raw_unsanitized_junit_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'native-results.xml'
            p.write_text('<testsuite><testcase name="test"/><system-out>private</system-out></testsuite>')
            with self.assertRaises(ValueError):
                eb.read_results(Path(tmp),(p.name,))

    def test_owner_side_full_aggregation_synthetic(self):
        from ci.sanitize_junit import sanitize_file
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); root = support.make_fixture(base/'source')
            (root/'Dockerfile.postgres-preview').write_text(support.DOCKERFILE)
            subprocess.run(['git','init','-q',str(root)], check=True)
            subprocess.run(['git','-C',str(root),'add','.'], check=True)
            subprocess.run(['git','-C',str(root),'-c','user.name=QA','-c','user.email=qa@example.invalid','commit','-qm','synthetic'], check=True)
            source = eb.source_identity(root)
            runs = {}; artifacts = {}; raw_by_id = {}
            for workflow, rid in ((eb.QUAL,1),(eb.NOTIFY,2)):
                runs[rid] = dict(self.run, id=rid, path=workflow, head_sha=source['commit'])
                artifacts[rid] = []
            for i,(job,(workflow,artifact,names)) in enumerate(eb.JOBS.items(),10):
                rid = 1 if workflow == eb.QUAL else 2
                folder=base/job; folder.mkdir()
                for name in names:
                    from generate_release_manifest import JUNIT_TO_SUITE
                    from validate_release_manifest import SUITE_CASE_GATES
                    suite=JUNIT_TO_SUITE[name]
                    support.junit(folder/name,suite,SUITE_CASE_GATES.get(suite,2))
                    sanitize_file(folder/name,folder)
                meta = dict(version=1,repository=eb.REPOSITORY,workflow=workflow,job=job,runId=rid,runAttempt=2,event='push',source=source,results=eb.read_results(folder,names))
                if job == 'container-preview':
                    report=dict(imageId='sha256:'+'d'*64,platform='linux/amd64',commit=source['commit'],tree=source['tree'],dockerfile='Dockerfile.postgres-preview',dockerfileSha256=eb.sha((root/'Dockerfile.postgres-preview').read_bytes()),packagedFileCount=1,nonRoot=True,packages=[dict(name=k,version=v) for k,v in __import__('runtime_lock').expected_packages(root).items()])
                    (folder/eb.IMAGE_REPORT).write_text(json.dumps(report))
                    meta['imageReportSha256']=eb.sha((folder/eb.IMAGE_REPORT).read_bytes())
                (folder/eb.META).write_text(json.dumps(meta))
                buf=io.BytesIO()
                with zipfile.ZipFile(buf,'w') as z:
                    for p in folder.iterdir(): z.write(p,p.name)
                raw=buf.getvalue();raw_by_id[i]=raw
                artifacts[rid].append(dict(name=artifact,id=i,expired=False,size_in_bytes=len(raw),digest='sha256:'+eb.sha(raw)))
            def fake_api(path):
                tail=path.split('/runs/')[1];rid=int(tail.split('/')[0])
                return {'total_count':len(artifacts[rid]),'artifacts':artifacts[rid]} if '/artifacts' in tail else runs[rid]
            real_execute=eb.execute
            def fake_execute(args,root=None):
                if args[0]=='gh': return raw_by_id[int(args[-1].split('/')[-2])]
                return real_execute(args,root)
            with patch.object(eb,'api',side_effect=fake_api),patch.object(eb,'execute',side_effect=fake_execute):
                report=eb.collect(root,base/'collected',1,2)
                self.assertFalse(report['releaseQualified'])
                self.assertEqual(len(report['artifacts']),5)
                m=json.loads((base/'collected/release-manifest.json').read_text())
                self.assertEqual(m['evidence']['completeness'],'complete')
                self.assertEqual(len(m['evidence']['suites']),10)
                self.assertFalse(validate(base/'collected/release-manifest.json',root,'release',base/'collected/junit').ok)
                artifacts[1][0]['digest']='sha256:'+'0'*64
                with self.assertRaises(ValueError): eb.collect(root,base/'tampered',1,2)
