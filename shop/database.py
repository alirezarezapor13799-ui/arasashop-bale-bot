
import os
import json
import logging
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

logger = logging.getLogger(__name__)


class Database:

    def __init__(self):
        self.database_url = os.getenv("DATABASE_URL")

        if not self.database_url:
            raise RuntimeError("DATABASE_URL تنظیم نشده است.")

        self.init_db()

    @contextmanager
    def connection(self):
        conn = psycopg.connect(
            self.database_url,
            row_factory=dict_row,
            connect_timeout=15
        )

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception("Database operation failed")
            raise
        finally:
            conn.close()

    # -------------------------------------------------
    # ساخت جداول
    # -------------------------------------------------

    def init_db(self):
        statements = [
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                phone TEXT,
                is_member BOOLEAN DEFAULT FALSE,
                ad_consent BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS orders (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT,
                order_number TEXT,
                status TEXT DEFAULT 'pending',
                payment_status TEXT DEFAULT 'pending',
                amount BIGINT DEFAULT 0,
                details JSONB DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS tickets (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT,
                message TEXT,
                reply TEXT,
                status TEXT DEFAULT 'open',
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS tracking_requests (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT,
                order_number TEXT,
                tracking_code TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS partners (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT UNIQUE,
                full_name TEXT,
                phone TEXT,
                address TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS publish_history (
                id BIGSERIAL PRIMARY KEY,
                product_id TEXT UNIQUE,
                published_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS channel_queue (
                id BIGSERIAL PRIMARY KEY,
                product_id TEXT,
                content JSONB DEFAULT '{}'::jsonb,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """,

            """
            CREATE TABLE IF NOT EXISTS conversation_states (
                user_id BIGINT PRIMARY KEY,
                state TEXT,
                data JSONB DEFAULT '{}'::jsonb,
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
            """
        ]

        with self.connection() as conn:
            for statement in statements:
                conn.execute(statement)

        logger.info("Arasa Shop database initialized")

    # -------------------------------------------------
    # کاربران
    # -------------------------------------------------

    def save_user(
        self,
        user_id,
        first_name=None,
        username=None,
        phone=None
    ):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO users
                    (user_id, first_name, username, phone)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    first_name = COALESCE(
                        EXCLUDED.first_name, users.first_name
                    ),
                    username = COALESCE(
                        EXCLUDED.username, users.username
                    ),
                    phone = COALESCE(
                        EXCLUDED.phone, users.phone
                    ),
                    updated_at = NOW()
                """,
                (user_id, first_name, username, phone)
            )

    def get_user(self, user_id):
        with self.connection() as conn:
            return conn.execute(
                "SELECT * FROM users WHERE user_id = %s",
                (user_id,)
            ).fetchone()

    def get_all_users(self, limit=100):
        limit = max(1, min(int(limit), 1000))

        with self.connection() as conn:
            return conn.execute(
                """
                SELECT * FROM users
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,)
            ).fetchall()

    def get_user_count(self):
        with self.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM users"
            ).fetchone()
            return row["total"] if row else 0

    def set_membership(self, user_id, is_member):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, is_member)
                VALUES (%s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    is_member = EXCLUDED.is_member,
                    updated_at = NOW()
                """,
                (user_id, is_member)
            )

    def set_ad_consent(self, user_id, consent):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, ad_consent)
                VALUES (%s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    ad_consent = EXCLUDED.ad_consent,
                    updated_at = NOW()
                """,
                (user_id, consent)
            )

    # -------------------------------------------------
    # وضعیت مکالمه کاربران
    # -------------------------------------------------

    def set_conversation_state(self, user_id, state, data=None):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO conversation_states
                    (user_id, state, data, updated_at)
                VALUES (%s, %s, %s, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    state = EXCLUDED.state,
                    data = EXCLUDED.data,
                    updated_at = NOW()
                """,
                (
                    user_id,
                    state,
                    json.dumps(data or {}, ensure_ascii=False)
                )
            )

    def get_conversation_state(self, user_id):
        with self.connection() as conn:
            return conn.execute(
                """
                SELECT state, data
                FROM conversation_states
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchone()

    def clear_conversation_state(self, user_id):
        with self.connection() as conn:
            conn.execute(
                """
                DELETE FROM conversation_states
                WHERE user_id = %s
                """,
                (user_id,)
            )

    # -------------------------------------------------
    # سفارش‌ها
    # -------------------------------------------------

    def save_order(
        self,
        user_id,
        order_number,
        amount=0,
        details=None
    ):
        with self.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO orders
                    (user_id, order_number, amount, details)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (
                    user_id,
                    str(order_number),
                    amount,
                    json.dumps(details or {}, ensure_ascii=False)
                )
            ).fetchone()
            return row["id"]

    def get_order(self, order_id):
        with self.connection() as conn:
            return conn.execute(
                "SELECT * FROM orders WHERE id = %s",
                (order_id,)
            ).fetchone()

    def get_user_orders(self, user_id):
        with self.connection() as conn:
            return conn.execute(
                """
                SELECT * FROM orders
                WHERE user_id = %s
                ORDER BY created_at DESC
                """,
                (user_id,)
            ).fetchall()

    def get_all_orders(self, limit=20):
        limit = max(1, min(int(limit), 100))

        with self.connection() as conn:
            return conn.execute(
                """
                SELECT * FROM orders
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,)
            ).fetchall()

    def update_order_status(self, order_id, status):
        with self.connection() as conn:
            conn.execute(
                "UPDATE orders SET status = %s WHERE id = %s",
                (status, order_id)
            )

    def update_payment(self, order_id, payment_status):
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE orders
                SET payment_status = %s
                WHERE id = %s
                """,
                (payment_status, order_id)
            )

    # -------------------------------------------------
    # پشتیبانی
    # -------------------------------------------------

    def save_ticket(self, user_id, message):
        with self.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO tickets (user_id, message)
                VALUES (%s, %s)
                RETURNING id
                """,
                (user_id, message)
            ).fetchone()
            return row["id"]

    def get_open_tickets(self):
        with self.connection() as conn:
            return conn.execute(
                """
                SELECT * FROM tickets
                WHERE status = 'open'
                ORDER BY created_at DESC
                """
            ).fetchall()

    def reply_ticket(self, ticket_id, reply):
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE tickets
                SET reply = %s, status = 'answered'
                WHERE id = %s
                """,
                (reply, ticket_id)
            )

    # -------------------------------------------------
    # درخواست کد رهگیری
    # -------------------------------------------------

    def save_tracking_request(self, user_id, order_number):
        with self.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO tracking_requests
                    (user_id, order_number)
                VALUES (%s, %s)
                RETURNING id
                """,
                (user_id, str(order_number))
            ).fetchone()
            return row["id"]

    # -------------------------------------------------
    # ثبت‌نام همکاران
    # -------------------------------------------------

    def save_partner(
        self,
        user_id,
        full_name,
        phone,
        address=None
    ):
        with self.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO partners
                    (user_id, full_name, phone, address)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    phone = EXCLUDED.phone,
                    address = EXCLUDED.address
                RETURNING id
                """,
                (user_id, full_name, phone, address)
            ).fetchone()
            return row["id"]

    # -------------------------------------------------
    # انتشار محصولات در کانال
    # -------------------------------------------------

    def has_published(self, product_id):
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM publish_history
                WHERE product_id = %s
                """,
                (str(product_id),)
            ).fetchone()
            return row is not None

    def mark_published(self, product_id):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO publish_history (product_id)
                VALUES (%s)
                ON CONFLICT (product_id) DO UPDATE SET
                    published_at = NOW()
                """,
                (str(product_id),)
            )

    def add_channel_item(self, product_id, content):
        with self.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO channel_queue (product_id, content)
                VALUES (%s, %s)
                RETURNING id
                """,
                (
                    str(product_id),
                    json.dumps(content or {}, ensure_ascii=False)
                )
            ).fetchone()
            return row["id"]

    def get_channel_queue(self):
        with self.connection() as conn:
            return conn.execute(
                """
                SELECT * FROM channel_queue
                WHERE status = 'pending'
                ORDER BY created_at ASC
                """
            ).fetchall()

    def update_channel_item(self, item_id, status):
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE channel_queue
                SET status = %s
                WHERE id = %s
                """,
                (status, item_id)
            )

    # -------------------------------------------------
    # تنظیمات
    # -------------------------------------------------

    def get_setting(self, key, default=None):
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT value FROM settings
                WHERE key = %s
                """,
                (key,)
            ).fetchone()
            return row["value"] if row else default

    def set_setting(self, key, value):
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value)
                VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value
                """,
                (key, str(value))
            )
