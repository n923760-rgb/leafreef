"""Opt-in backup rehearsal using only a synthetic, network-isolated database."""
import os
from pathlib import Path
import re
import tempfile
import unittest

from app.subscription_schema import DDL
from scripts import prepare_release_backup as backup


@unittest.skipUnless(os.environ.get("LEAFREEF_SUBSCRIPTION_QA_IMAGE"),
                     "Explicit isolated PostgreSQL image required")
class SubscriptionRestoreTests(unittest.TestCase):
    def test_complete_subscription_snapshot_and_restore(self):
        image = os.environ["LEAFREEF_SUBSCRIPTION_QA_IMAGE"]
        self.assertRegex(image, r"^sha256:[a-f0-9]{64}$")
        import uuid
        import time
        token = uuid.uuid4().hex
        schema = "leafreef_qa_" + token
        cid = backup.call(
            "run", "--detach", "--name", "leafreef-sub-backup-" + token[:16],
            "--label", "leafreef.subscription.qa=" + token,
            "--network=none", "--user=postgres", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--memory=512m", "--cpus=0.5", "--pids-limit=128",
            "--tmpfs=/tmp:rw,nosuid,nodev,size=536870912,mode=1777",
            "--tmpfs=/var/lib/postgresql/data:rw,nosuid,nodev,size=16777216,mode=1777",
            "--tmpfs=/var/run/postgresql:rw,nosuid,nodev,size=16777216,mode=1777",
            "--env=PGDATA=/tmp/pgdata",
            "--env=POSTGRES_HOST_AUTH_METHOD=trust",
            "--env=POSTGRES_USER=leafreef_verify",
            "--env=POSTGRES_DB=leafreef_verify",
            image, "postgres", "-c", "listen_addresses=").decode().strip()
        self.assertTrue(re.fullmatch(r"[a-f0-9]{64}", cid))
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    if backup.call("exec", cid, "cat", "/proc/1/comm").strip() != b"postgres":
                        raise backup.BackupError("waiting for postgres")
                    backup.call("exec", cid, "pg_isready", "--username=leafreef_verify",
                                "--dbname=leafreef_verify", timeout=5)
                    break
                except backup.BackupError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.5)
            args = backup.pg_args(cid, "leafreef_verify", "leafreef_verify")
            def sql(statement):
                return backup.call(*args, "--command=" + statement)
            legacy = []
            for table in backup.TABLES:
                columns = {
                    "products": "id TEXT PRIMARY KEY, image TEXT",
                    "config": "key TEXT PRIMARY KEY, value TEXT",
                    "order_events": "id BIGSERIAL PRIMARY KEY",
                    "audit_log": "id BIGSERIAL PRIMARY KEY",
                    "transfer_accounts": "legacy_rowid BIGSERIAL PRIMARY KEY",
                }.get(table, "id TEXT PRIMARY KEY")
                legacy.append(f"CREATE TABLE {table} ({columns})")
            sql(f"CREATE SCHEMA {schema}; SET search_path TO {schema}; " +
                ";".join(legacy + list(DDL)))
            sql(f"SET search_path TO {schema}; " + """
                INSERT INTO order_events DEFAULT VALUES;
                INSERT INTO audit_log DEFAULT VALUES;
                INSERT INTO transfer_accounts DEFAULT VALUES;
                INSERT INTO subscription_customers VALUES ('u','Synthetic','000','2026-01-01');
                INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2026-01-01','active','2026-01-01');
                INSERT INTO subscription_cycles VALUES ('y','c',0,'2026-01-01','2026-02-01',100);
                INSERT INTO subscription_deliveries VALUES ('d','y','2026-01-02','[]','{}','scheduled');
                INSERT INTO subscription_payments VALUES ('p','y','rp',100,'2026-01-01');
                INSERT INTO subscription_events VALUES ('e','c','created','2026-01-01');
            """)
            with tempfile.TemporaryDirectory() as directory:
                dump = Path(directory) / "synthetic.dump"
                expected = backup.dump_snapshot(cid, "leafreef_verify",
                                                "leafreef_verify", schema, dump)
                self.assertEqual(len(expected["tables"]), 17)
                for name in backup.SUBSCRIPTION_TABLES:
                    self.assertEqual(expected["tables"][name]["rows"], 1)
                digest = backup.file_hash(dump)
                report = backup.restore_rehearsal(image, dump, schema, expected, "qa")
                self.assertEqual(report["tables_verified"], 17)
                self.assertTrue(report["content_hashes_match"])
                self.assertTrue(report["identity_sequences_ready"])
                self.assertEqual(backup.file_hash(dump), digest)
        finally:
            info = backup.inspect(cid)
            self.assertEqual(info["Config"]["Labels"]["leafreef.subscription.qa"], token)
            backup.call("rm", "--force", "--volumes", cid)
