from sqlalchemy import Date, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from extensions import db


CUSTOMER_DAILY_LIMIT = 20
DEFAULT_GLOBAL_DAILY_LIMIT = 100
QUOTA_TIMEZONE = "Asia/Manila"

global_daily_usage = db.Table(
    "ai_global_daily_usage",
    db.Column("usage_date", db.Date, primary_key=True),
    db.Column("attempts", db.Integer, nullable=False),
    db.CheckConstraint("attempts >= 0", name="ck_ai_global_attempts_nonnegative"),
)
customer_daily_usage = db.Table(
    "ai_customer_daily_usage",
    db.Column(
        "customer_id", db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column("usage_date", db.Date, primary_key=True),
    db.Column("attempts", db.Integer, nullable=False),
    db.CheckConstraint(
        f"attempts BETWEEN 0 AND {CUSTOMER_DAILY_LIMIT}",
        name="ck_ai_customer_attempts_range",
    ),
)


def manila_date(timestamp=None):
    if timestamp is None:
        timestamp = func.statement_timestamp()
    return cast(func.timezone(QUOTA_TIMEZONE, timestamp), Date)


class DailyAIQuota:
    def __init__(self, session, global_limit):
        self.session = session
        self.global_limit = global_limit

    def _increment(self, table, limit, **key):
        statement = insert(table).values(attempts=1, **key)
        statement = statement.on_conflict_do_update(
            index_elements=list(table.primary_key.columns),
            set_={"attempts": table.c.attempts + 1},
            where=table.c.attempts < limit,
        ).returning(table.c.attempts)
        return self.session.scalar(statement) is not None

    def reserve(self, customer_id):
        if self.global_limit == 0:
            return False

        try:
            day = self.session.scalar(select(manila_date()))
            # Every worker locks the shared row first. If either cap is reached,
            # roll back both increments. Commit before any provider I/O.
            if (
                self._increment(global_daily_usage, self.global_limit, usage_date=day)
                and self._increment(
                    customer_daily_usage, CUSTOMER_DAILY_LIMIT, usage_date=day, customer_id=customer_id,
                )
            ):
                self.session.commit()
                return True
            self.session.rollback()
            return False
        except SQLAlchemyError:
            self.session.rollback()
            raise

    def snapshot(self, customer_id):
        day = manila_date()
        global_attempts = select(global_daily_usage.c.attempts).where(
            global_daily_usage.c.usage_date == day,
        ).scalar_subquery()
        customer_attempts = select(customer_daily_usage.c.attempts).where(
            customer_daily_usage.c.usage_date == day,
            customer_daily_usage.c.customer_id == customer_id,
        ).scalar_subquery()
        try:
            total, used = self.session.execute(select(
                func.coalesce(global_attempts, 0), func.coalesce(customer_attempts, 0),
            )).one()
        except SQLAlchemyError:
            self.session.rollback()
            raise

        remaining = max(0, CUSTOMER_DAILY_LIMIT - used)
        status = "available"
        if remaining == 0:
            status = "customer_limit"
        elif total >= self.global_limit:
            status = "global_limit"
        return quota_status(status, remaining)


def quota_status(status, remaining=None):
    return {
        "status": status,
        "remaining": remaining,
        "daily_limit": CUSTOMER_DAILY_LIMIT,
        "timezone": QUOTA_TIMEZONE,
    }
