#!/usr/bin/env python3
"""Commit-outcome classification tests for the PostgreSQL adapter.

Standard-library only: a small fake ``psycopg`` module exercises the real
``database.postgres_database`` control flow. The key property is conservative:
only a body error before COMMIT is a proven rollback; every commit-time failure
(SQLSTATE, 08007, 40003, connection loss, interruption, unexpected) is unknown.
"""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database  # noqa: E402


class FakeConnection:
    def __init__(self, commit_error=None, close_error=None):
        self.closed = False
        self.committed = False
        self.rolled_back = False
        self.commit_called = False
        self.close_called = False
        self.commit_error = commit_error
        self.close_error = close_error

    def execute(self, *args, **kwargs):
        return self

    def commit(self):
        self.commit_called = True
        if self.commit_error is not None:
            raise self.commit_error
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.close_called = True
        if self.close_error is not None:
            raise self.close_error
        self.closed = True


def install(monkeypatch):
    module = types.ModuleType("psycopg")

    class Error(Exception):
        def __init__(self, message="driver error", sqlstate=None):
            super().__init__(message)
            self.sqlstate = sqlstate

    class OperationalError(Error):
        pass

    class InterfaceError(Error):
        pass

    module.Error = Error
    module.OperationalError = OperationalError
    module.InterfaceError = InterfaceError
    monkeypatch.setitem(sys.modules, "psycopg", module)
    return module


def run(monkeypatch, connection):
    monkeypatch.setattr(database, "connect_postgres", lambda url: connection)
    return database.postgres_database("postgresql://user@localhost/db", "leafreef_test")


def test_body_error_is_a_proven_rollback(monkeypatch):
    psycopg = install(monkeypatch)
    connection = FakeConnection()
    with pytest.raises(RuntimeError, match="transaction rolled back"):
        with run(monkeypatch, connection):
            raise psycopg.Error("statement failed")
    assert connection.rolled_back is True
    assert connection.committed is False
    assert connection.closed is True


def test_non_driver_body_error_is_re_raised(monkeypatch):
    install(monkeypatch)
    connection = FakeConnection()
    with pytest.raises(ValueError, match="domain failure"):
        with run(monkeypatch, connection):
            raise ValueError("domain failure")
    assert connection.rolled_back is True
    assert connection.closed is True


@pytest.mark.parametrize("sqlstate", ["08007", "40003", "23505", "XX000", None])
def test_any_commit_error_is_not_a_confirmed_rollback(monkeypatch, sqlstate):
    # A SQLSTATE (even a "definite" one) plus an open connection is not proof of
    # rollback, so every commit error is treated conservatively as unknown.
    psycopg = install(monkeypatch)
    connection = FakeConnection(commit_error=psycopg.Error("commit failed", sqlstate=sqlstate))
    with pytest.raises(database.TransactionOutcomeUnknown) as raised:
        with run(monkeypatch, connection):
            pass
    assert raised.value.sqlstate == sqlstate
    assert raised.value.explicitly_ambiguous is (sqlstate in database.UNKNOWN_COMMIT_SQLSTATES)
    assert connection.commit_called is True
    assert connection.committed is False
    assert connection.closed is True


def test_connection_failure_at_commit_is_unknown(monkeypatch):
    psycopg = install(monkeypatch)
    connection = FakeConnection(commit_error=psycopg.OperationalError("connection lost"))
    with pytest.raises(database.TransactionOutcomeUnknown):
        with run(monkeypatch, connection):
            pass


def test_unexpected_commit_exception_is_unknown(monkeypatch):
    install(monkeypatch)
    connection = FakeConnection(commit_error=RuntimeError("unexpected commit failure"))
    with pytest.raises(database.TransactionOutcomeUnknown):
        with run(monkeypatch, connection):
            pass


def test_interrupt_during_commit_is_unknown(monkeypatch):
    install(monkeypatch)
    connection = FakeConnection(commit_error=KeyboardInterrupt())
    with pytest.raises(database.TransactionOutcomeUnknown):
        with run(monkeypatch, connection):
            pass


def test_close_failure_cannot_mask_a_committed_outcome(monkeypatch):
    install(monkeypatch)
    connection = FakeConnection(close_error=RuntimeError("close failed"))
    with run(monkeypatch, connection):
        pass  # a committed transaction must not be reported as failed
    assert connection.committed is True
    assert connection.close_called is True


def test_close_failure_cannot_mask_an_unknown_outcome(monkeypatch):
    psycopg = install(monkeypatch)
    connection = FakeConnection(
        commit_error=psycopg.OperationalError("lost ack"),
        close_error=RuntimeError("close failed"),
    )
    with pytest.raises(database.TransactionOutcomeUnknown):
        with run(monkeypatch, connection):
            pass


def test_successful_commit_is_not_unknown(monkeypatch):
    install(monkeypatch)
    connection = FakeConnection()
    with run(monkeypatch, connection):
        pass
    assert connection.committed is True
    assert connection.closed is True
    assert not database.commit_outcome_is_unknown(RuntimeError("x"))


def test_read_only_sweep_rolls_back_instead_of_committing(monkeypatch):
    # Reservation-expiry candidate selection runs ahead of checkout on
    # PostgreSQL; it must not publish a COMMIT boundary of its own.
    install(monkeypatch)
    connection = FakeConnection()
    monkeypatch.setattr(database, "connect_postgres", lambda url: connection)
    with database.postgres_database(
            "postgresql://user@localhost/db", "leafreef_test", read_only=True):
        pass
    assert not connection.commit_called
    assert connection.rolled_back and connection.closed


def test_setup_error_is_sanitized_and_never_commits(monkeypatch):
    psycopg = install(monkeypatch)
    connection = FakeConnection()

    def fail_setup(*args, **kwargs):
        raise psycopg.Error("synthetic private driver diagnostic")

    connection.execute = fail_setup
    with pytest.raises(RuntimeError, match="transaction rolled back") as raised:
        with run(monkeypatch, connection):
            pytest.fail("body must not run after setup failure")
    assert "synthetic private driver diagnostic" not in str(raised.value)
    assert not connection.commit_called
    assert connection.rolled_back and connection.closed
