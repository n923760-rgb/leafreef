"""Database lifecycle and an explicitly experimental PostgreSQL preview adapter."""
from contextlib import contextmanager
import re
import sqlite3


@contextmanager
def sqlite_database(path):
    if (path.parent / 'RESTORE_INCOMPLETE').exists():
        raise RuntimeError('Data restore is incomplete; refusing to open database')
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=15000')
        conn.execute('PRAGMA foreign_keys=ON')
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def parameter_sql(query, parameter_count):
    """Convert this app's simple qmark SQL; values always remain bound parameters.

    Reject unsupported SQL rather than guess about comments, dollar quotes or
    multiple statements. This is not a general SQLite-to-PostgreSQL translator.
    """
    output=[]; quote=None; count=0; index=0
    while index < len(query):
        char=query[index]
        if quote:
            output.append('%%' if char=='%' else char)
            if char==quote:
                if index+1<len(query) and query[index+1]==quote:
                    output.append(quote);index+=1
                else:quote=None
        elif char in ("'",'"'):
            quote=char;output.append(char)
        elif char=='?':
            count+=1;output.append('%s')
        elif char in (';','$','\\') or query[index:index+2] in ('--','/*'):
            raise ValueError('Unsupported SQL template')
        else:output.append('%%' if char=='%' else char)
        index+=1
    if quote or count!=parameter_count:
        raise ValueError('SQL parameter mismatch or unfinished literal')
    return ''.join(output)


class Row(dict):
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key,int) else super().__getitem__(key)


class Cursor:
    def __init__(self, cursor):self.cursor=cursor
    @property
    def rowcount(self):return self.cursor.rowcount
    def fetchone(self):
        row=self.cursor.fetchone()
        return None if row is None else Row(row)
    def fetchall(self):return [Row(row) for row in self.cursor.fetchall()]
    def __iter__(self):
        for row in self.cursor:yield Row(row)


class PostgresConnection:
    def __init__(self, connection):self.connection=connection
    def execute(self, query, parameters=None):
        if parameters is None:
            return Cursor(self.connection.execute(query))
        return Cursor(self.connection.execute(parameter_sql(query,len(parameters)),parameters))


# The three explicit PostgreSQL modes. Only postgres-live may carry a
# payment key or live payments, and even there every other gate still
# applies (LEAFREEF_ALLOW_CHECKOUT, LEAFREEF_ALLOW_LIVE_PAYMENTS for a
# live key, the saved moyasar_active/shop_active config and PUBLIC_URL);
# naming the mode never opens a gate by itself. Preview stays a closed
# rehearsal and manual stays electronic-payment-free.
POSTGRES_BACKENDS = ('postgres-preview', 'postgres-manual', 'postgres-live')
# Modes in which electronic payment is structurally unavailable.
NO_ELECTRONIC_PAYMENT_BACKENDS = ('postgres-preview', 'postgres-manual')


def validate_preview(backend, url, schema, checkout, live_payments, payment_key):
    if backend not in ('sqlite',) + POSTGRES_BACKENDS:
        raise RuntimeError('Unsupported LEAFREEF_DB_BACKEND')
    if backend=='sqlite':
        if url:raise RuntimeError('PostgreSQL URL requires an explicit postgres backend')
        return
    if not url.startswith(('postgresql://','postgres://')):
        raise RuntimeError('Set a PostgreSQL connection URL for the preview')
    if not re.fullmatch(r'leafreef_[a-z][a-z0-9_]{0,53}',schema):
        raise RuntimeError('Use a dedicated lowercase leafreef_ preview schema')
    if backend=='postgres-preview' and (checkout or live_payments or payment_key):
        raise RuntimeError('PostgreSQL preview requires checkout and payments disabled')
    if backend=='postgres-manual' and (live_payments or payment_key):
        raise RuntimeError('Manual PostgreSQL mode forbids payment keys and live payments')
    # postgres-live: keys/checkout are permitted here; the checkout,
    # live-payment, shop and provider-config gates decide at runtime.


validate_backend = validate_preview


def connect_postgres(url):
    import psycopg
    from psycopg.rows import dict_row
    try:
        return psycopg.connect(url,row_factory=dict_row,connect_timeout=5)
    except psycopg.Error:
        # Never expose a DSN, host, credentials or provider diagnostics.
        raise RuntimeError('PostgreSQL preview connection unavailable') from None


# SQLSTATEs that name an explicitly ambiguous commit outcome:
#   08007 transaction_resolution_unknown
#   40003 statement_completion_unknown
UNKNOWN_COMMIT_SQLSTATES = frozenset({'08007', '40003'})


class TransactionOutcomeUnknown(RuntimeError):
    """COMMIT was sent but its outcome was not proven; it may have applied.

    Callers that manage side effects outside the database (for example a media
    file) must keep them: an orphan can be reconciled later, while a database
    row pointing at a deleted file cannot.
    """

    def __init__(self, message='PostgreSQL preview commit outcome unknown', *, sqlstate=None):
        super().__init__(message)
        # The driver SQLSTATE is diagnostic metadata only; it is never placed in
        # the message, so the sanitized text stays free of provider details.
        self.sqlstate = sqlstate

    @property
    def explicitly_ambiguous(self):
        """True when the driver named one of the ambiguous SQLSTATEs."""
        return self.sqlstate in UNKNOWN_COMMIT_SQLSTATES


def commit_outcome_is_unknown(error):
    """True when an exception may hide a commit the server actually applied."""
    return isinstance(error, TransactionOutcomeUnknown)


def _commit(connection):
    """Commit seam kept as one call so a real commit can be exercised in tests."""
    connection.commit()


def _sqlstate(error):
    """Return the PostgreSQL SQLSTATE when the driver exposes one, else None."""
    try:
        return getattr(error, 'sqlstate', None)
    except Exception:
        return None


@contextmanager
def postgres_database(url, schema, *, read_only=False):
    # read_only ends the transaction with ROLLBACK instead of COMMIT. The
    # caller must not write; this is for pure candidate/read sweeps (for
    # example reservation-expiry selection) so they neither publish a
    # commit boundary nor take the ambiguous-commit path.
    import psycopg
    connection=connect_postgres(url)
    try:
        try:
            connection.execute("SET LOCAL lock_timeout='5s'")
            connection.execute("SET LOCAL statement_timeout='15s'")
            connection.execute("SET LOCAL idle_in_transaction_session_timeout='30s'")
            # Preview only: serialize every transaction, including admin reads/writes.
            # This deliberately preserves the current coarse SQLite write model.
            connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_database() || %s,0))",('.'+schema,))
            connection.execute("SELECT set_config('search_path',%s,true)",('"'+schema+'",pg_catalog',))
            yield PostgresConnection(connection)
        except BaseException as error:
            # The body raised before COMMIT was sent, so the transaction is
            # definitively not applied; PostgreSQL aborts an open transaction on
            # disconnect. A failed rollback is harmless for the same reason.
            try:
                connection.rollback()
            except Exception:
                pass
            if isinstance(error, psycopg.Error):
                raise RuntimeError('PostgreSQL preview operation failed; transaction rolled back') from None
            raise
        if read_only:
            try:
                connection.rollback()
            except Exception:
                pass
            return
        # The body completed; COMMIT is the only remaining step. Any failure at
        # this point leaves the outcome unproven: the server may have committed
        # before the acknowledgement was lost. A SQLSTATE alone does not prove a
        # rollback, and 08007/40003 name the ambiguity explicitly; connection
        # failures, interruptions and unexpected exceptions are treated the same
        # conservative way. A proven rollback exists only when the body fails
        # before COMMIT is sent (handled above).
        try:
            _commit(connection)
        except BaseException as error:
            raise TransactionOutcomeUnknown(
                'PostgreSQL preview commit outcome unknown',
                sqlstate=_sqlstate(error),
            ) from None
    finally:
        # Cleanup must never replace a committed or unknown outcome with its own
        # error: a commit that already succeeded must stay successful.
        try:
            connection.close()
        except BaseException:
            pass


def begin_write(conn):
    if not isinstance(conn,PostgresConnection):conn.execute('BEGIN IMMEDIATE')


def account_order(conn):
    return 'legacy_rowid' if isinstance(conn,PostgresConnection) else 'rowid'


def verify_preview_schema(conn, *, require_closed=True, backend=None):
    # Imported schema only: no automatic creation, migration or sample reseeding.
    for table in ('categories','products','zones','config','orders','order_events','audit_log',
                  'stock_reservations','transfer_accounts','product_create_requests','checkout_requests','admin_users'):
        conn.execute('SELECT * FROM '+table+' LIMIT 0')
    # Fail loudly at startup, before the first request, when the schema has
    # not run the numbered migrations that add the reservation/payment and
    # delivery-schedule columns this code writes on every order (003/004).
    from .pg_migrations import ADMIN_USER_COLUMNS, CRITICAL_ORDER_COLUMNS
    present={row['column_name'] for row in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=current_schema() AND table_name='orders'").fetchall()}
    missing=[c for c in CRITICAL_ORDER_COLUMNS if c not in present]
    if missing:
        raise RuntimeError(
            'PostgreSQL schema is missing critical orders columns: '
            +', '.join(missing)
            +'; run scripts/pg_migrate.py for this schema before starting')
    # Migration 007: individual admin accounts + actor/ip columns. Auth
    # reads admin_users on every session login, so refuse to start
    # half-migrated instead of failing the first login.
    admin_present={row['column_name'] for row in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=current_schema() AND table_name='admin_users'").fetchall()}
    admin_missing=[c for c in ADMIN_USER_COLUMNS if c not in admin_present]
    actor_present={row['column_name'] for row in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema=current_schema() AND table_name='audit_log'").fetchall()}
    if admin_missing or not {'actor','ip'} <= actor_present:
        raise RuntimeError(
            'PostgreSQL schema is missing admin account columns (migration 007): '
            +', '.join(admin_missing or ['audit_log.actor/ip'])
            +'; run scripts/pg_migrate.py for this schema before starting')
    identity=conn.execute("SELECT is_identity FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='transfer_accounts' AND column_name='legacy_rowid'").fetchone()
    if not identity or identity['is_identity']!='YES':
        raise RuntimeError('Re-export with the current migration tool before PostgreSQL preview')
    if backend is not None:
        # Explicit mode wins: preview must be closed, manual must keep
        # electronic payments off, live may open either behind its gates.
        require_closed = backend == 'postgres-preview'
        forbid_electronic = backend == 'postgres-manual'
    else:
        # Legacy callers: require_closed=False meant the manual runtime.
        forbid_electronic = not require_closed
    active=conn.execute("SELECT value FROM config WHERE key='shop_active'").fetchone()
    if not active or active['value'] not in ('0','1') or (require_closed and active['value']!='0'):
        raise RuntimeError('PostgreSQL preview requires a closed imported store')

    if forbid_electronic:
        electronic=conn.execute("SELECT value FROM config WHERE key='moyasar_active'").fetchone()
        if not electronic or electronic['value']!='0':
            raise RuntimeError('Manual PostgreSQL mode requires electronic payments disabled')
