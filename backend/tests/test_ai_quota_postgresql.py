import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from importlib import import_module
from threading import Barrier
from unittest.mock import Mock, patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import DateTime, create_engine, inspect, literal, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ai_quota import DailyAIQuota, global_daily_usage, manila_date
from ai_provider import CloudflareAIProvider
from ai_service import AIService
from test_ai_integration import PRODUCTS


@unittest.skipUnless(os.getenv("AI_QUOTA_TEST_DATABASE_URL"), "requires isolated local PostgreSQL")
class PostgreSQLQuotaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(os.environ["AI_QUOTA_TEST_DATABASE_URL"])
        if url.host != "127.0.0.1" or url.port != 55486 or url.database != "ai_quota_test":
            raise ValueError("Quota tests require the isolated loopback database on port 55486.")
        cls.engine = create_engine(url, connect_args={"connect_timeout": 3})
        cls.addClassCleanup(cls.engine.dispose)

        migration = import_module("migrations.versions.8cd6e04de9b2_add_ai_daily_quota")
        with cls.engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id integer PRIMARY KEY)"))
            connection.execute(text("INSERT INTO users (id) VALUES (1), (2), (3)"))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                migration.downgrade()
                migration.upgrade()
            cls.existing_ids = connection.execute(text("SELECT id FROM users ORDER BY id")).scalars().all()
        cls.addClassCleanup(cls.remove_fixture, migration)

    @classmethod
    def remove_fixture(cls, migration):
        with cls.engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                migration.downgrade()
            connection.execute(text("DROP TABLE users"))

    def setUp(self):
        with self.engine.begin() as connection:
            connection.execute(text("TRUNCATE ai_customer_daily_usage, ai_global_daily_usage"))

    def test_midnight_manila_resets_shared_and_customer_daily_limits(self):
        utc_before = datetime(2026, 12, 5, 15, 59, 59, tzinfo=timezone.utc)
        utc_midnight = datetime(2026, 12, 5, 16, 0, 0, tzinfo=timezone.utc)
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 1)
            before = manila_date(literal(utc_before, type_=DateTime(timezone=True)))
            after = manila_date(literal(utc_midnight, type_=DateTime(timezone=True)))
            self.assertEqual(session.execute(select(before, after)).one(), (
                date(2026, 12, 5), date(2026, 12, 6),
            ))
            with patch("ai_quota.manila_date", return_value=before):
                self.assertTrue(quota.reserve(1))
                self.assertFalse(quota.reserve(1))
                self.assertEqual(quota.snapshot(1)["remaining"], 19)
            with patch("ai_quota.manila_date", return_value=after):
                self.assertEqual(quota.snapshot(1)["remaining"], 20)
                self.assertTrue(quota.reserve(1))

    def concurrent_reservations(self, limit, customer_ids):
        start = Barrier(len(customer_ids))

        def reserve(customer_id):
            with Session(self.engine) as session:
                start.wait(timeout=10)
                return DailyAIQuota(session, limit).reserve(customer_id)

        with ThreadPoolExecutor(max_workers=len(customer_ids)) as pool:
            return list(pool.map(reserve, customer_ids))

    def test_concurrent_customer_limit_does_not_consume_extra_global_slots(self):
        self.assertEqual(sum(self.concurrent_reservations(22, [1] * 26)), 20)
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 22)
            self.assertEqual(quota.snapshot(1)["status"], "customer_limit")
            self.assertEqual(quota.snapshot(2)["remaining"], 20)
            self.assertTrue(quota.reserve(2))
            self.assertTrue(quota.reserve(2))
            self.assertFalse(quota.reserve(3))
            self.assertEqual(session.scalar(select(global_daily_usage.c.attempts)), 22)

    def test_global_cap_is_atomic_across_customers_and_persists(self):
        self.assertEqual(sum(self.concurrent_reservations(7, [1, 2, 3] * 8)), 7)
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 7)
            states = [quota.snapshot(customer_id) for customer_id in (1, 2, 3)]
            self.assertEqual(sum(20 - state["remaining"] for state in states), 7)
            self.assertTrue(all(state["status"] == "global_limit" for state in states))
            self.assertFalse(quota.reserve(1))

    def test_zero_global_limit_creates_no_counter_rows(self):
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 0)
            self.assertFalse(quota.reserve(1))
            self.assertEqual(quota.snapshot(1)["status"], "global_limit")
            self.assertIsNone(session.scalar(select(global_daily_usage.c.attempts)))

    def test_migration_preserves_users_and_indexes_both_counter_keys(self):
        self.assertEqual(self.existing_ids, [1, 2, 3])
        inspector = inspect(self.engine)
        global_table = "ai_global_daily_usage"
        customer_table = "ai_customer_daily_usage"
        self.assertEqual(inspector.get_pk_constraint(global_table)["constrained_columns"], ["usage_date"])
        self.assertEqual(
            inspector.get_pk_constraint(customer_table)["constrained_columns"],
            ["customer_id", "usage_date"],
        )
        self.assertEqual(inspector.get_check_constraints(global_table)[0]["name"],
                         "ck_ai_global_attempts_nonnegative")
        self.assertEqual(inspector.get_check_constraints(customer_table)[0]["name"],
                         "ck_ai_customer_attempts_range")
        customer_fk, = inspector.get_foreign_keys(customer_table)
        self.assertEqual(customer_fk["referred_table"], "users")
        self.assertEqual(customer_fk["options"].get("ondelete"), "CASCADE")

    def test_failed_customer_write_rolls_back_the_global_reservation(self):
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 1)
            with self.assertRaises(IntegrityError):
                quota.reserve(999)
            self.assertIsNone(session.scalar(select(global_daily_usage.c.attempts)))
            self.assertTrue(quota.reserve(1))

    def test_provider_timeout_still_consumes_the_committed_slot(self):
        observed = []

        def timed_out(payload):
            with Session(self.engine) as observer:
                observed.append((
                    observer.scalar(select(global_daily_usage.c.attempts)),
                    DailyAIQuota(observer, 1).snapshot(1)["remaining"],
                ))
            raise TimeoutError

        transport = Mock(side_effect=timed_out)
        service = AIService(CloudflareAIProvider(transport))
        with Session(self.engine) as session:
            quota = DailyAIQuota(session, 1)
            for _ in range(2):
                result = service.chat("Show me Hopia Mongo", PRODUCTS, reserve_attempt=lambda: quota.reserve(1))
                self.assertEqual(result["mode"], "fallback")
                self.assertEqual(result["recommendations"][0]["product"]["id"], 1)
        transport.assert_called_once()
        self.assertEqual(observed, [(1, 19)])
