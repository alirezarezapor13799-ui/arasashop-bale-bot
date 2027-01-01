
import os
import logging
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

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
            raise
        finally:
            conn.close()

    def init_db(self):
        with self.connection() as conn:
            with conn.cursor() as cur:

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        user_id TEXT PRIMARY KEY,
                        first_name TEXT,
                        username TEXT,
                        phone TEXT,
                        is_member BOOLEAN DEFAULT FALSE,
                        ad_consent BOOLEAN DEFAULT FALSE,
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS orders (
                        id BIGSERIAL PRIMARY KEY,
                        user_id TEXT,
                        order_number TEXT,
                        status TEXT DEFAULT 'pending',
                        payment_status TEXT DEFAULT 'unpaid',
                        amount BIGINT DEFAULT 0,
                        details JSONB DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS tickets (
                        id BIGSERIAL PRIMARY KEY,
                        user_id TEXT,
                        message TEXT,
                        reply TEXT,
                        status TEXT DEFAULT 'open',
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS tracking_requests (
                        id BIGSERIAL PRIMARY KEY,
                        user_id TEXT,
                        order_number TEXT,
                        tracking_code TEXT,
                        status TEXT DEFAULT 'pending',
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS partners (
                        id BIGSERIAL PRIMARY KEY,
                        user_id TEXT UNIQUE,
                        full_name TEXT,
                        phone TEXT,
                        address TEXT,
                        status TEXT DEFAULT 'pending',
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS publish_history (
                        id BIGSERIAL PRIMARY KEY,
                        product_id TEXT UNIQUE,
                        published_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS channel_queue (
                        id BIGSERIAL PRIMARY KEY,
                        product_id TEXT,
                        content JSONB DEFAULT '{}'::jsonb,
                        status TEXT DEFAULT 'pending',
                        created_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                """)

                cur.execute("""
                    CREATE TABLE IF NOT EXISTS conversation_states (
                        user_id TEXT PRIMARY KEY,
                        state TEXT,
                        data JSONB DEFAULT '{}'::jsonb,
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    )
                """)

                # توسعه امن جدول صف انتشار
                cur.execute("""
                    ALTER TABLE channel_queue
                    ADD COLUMN IF NOT EXISTS content_hash TEXT
                """)

                cur.execute("""
                    ALTER TABLE channel_queue
                    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ
                """)

                cur.execute("""
                    ALTER TABLE channel_queue
                    ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ
                """)

                cur.execute("""
                    ALTER TABLE channel_queue
                    ADD COLUMN IF NOT EXISTS channel_message_id TEXT
                """)

                cur.execute("""
                    ALTER TABLE channel_queue
                    ADD COLUMN IF NOT EXISTS error TEXT
                """)

                cur.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_channel_queue_status
                    ON channel_queue(status)
                """)

                cur.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_channel_queue_product
                    ON channel_queue(product_id)
                """)

                cur.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_orders_user
                    ON orders(user_id)
                """)

                cur.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_tickets_status
                    ON tickets(status)
                """)

        logger.info("Database initialized successfully.")

    # -------------------------------------------------
    # USERS
    # -------------------------------------------------

    def save_user(
        self,
        user_id,
        first_name=None,
        username=None,
        phone=None
    ):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO users
                    (user_id, first_name, username, phone)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (user_id)
                    DO UPDATE SET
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
                """, (
                    str(user_id),
                    first_name,
                    username,
                    phone
                ))

    def get_user(self, user_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM users WHERE user_id = %s",
                    (str(user_id),)
                )
                return cur.fetchone()

    def get_all_users(self):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT * FROM users
                    ORDER BY created_at DESC
                """)
                return cur.fetchall()

    def get_user_count(self):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS count FROM users")
                return cur.fetchone()["count"]

    def set_membership(self, user_id, is_member):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE users
                    SET is_member = %s,
                        updated_at = NOW()
                    WHERE user_id = %s
                """, (bool(is_member), str(user_id)))

    def set_ad_consent(self, user_id, consent):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE users
                    SET ad_consent = %s,
                        updated_at = NOW()
                    WHERE user_id = %s
                """, (bool(consent), str(user_id)))

    # -------------------------------------------------
    # CONVERSATION STATES
    # -------------------------------------------------

    def set_state(self, user_id, state, data=None):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO conversation_states
                    (user_id, state, data, updated_at)
                    VALUES (%s, %s, %s, NOW())
                    ON CONFLICT (user_id)
                    DO UPDATE SET
                        state = EXCLUDED.state,
                        data = EXCLUDED.data,
                        updated_at = NOW()
                """, (
                    str(user_id),
                    state,
                    Jsonb(data or {})
                ))

    def get_state(self, user_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT state, data
                    FROM conversation_states
                    WHERE user_id = %s
                """, (str(user_id),))
                return cur.fetchone()

    def clear_state(self, user_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DELETE FROM conversation_states
                    WHERE user_id = %s
                """, (str(user_id),))

    # -------------------------------------------------
    # ORDERS
    # -------------------------------------------------

    def save_order(
        self,
        user_id,
        order_number=None,
        status="pending",
        payment_status="unpaid",
        amount=0,
        details=None
    ):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO orders
                    (user_id, order_number, status,
                     payment_status, amount, details)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (
                    str(user_id),
                    order_number,
                    status,
                    payment_status,
                    amount,
                    Jsonb(details or {})
                ))
                return cur.fetchone()["id"]

    def get_order(self, order_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM orders WHERE id = %s",
                    (order_id,)
                )
                return cur.fetchone()

    def get_user_orders(self, user_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT * FROM orders
                    WHERE user_id = %s
                    ORDER BY created_at DESC
                """, (str(user_id),))
                return cur.fetchall()

    def get_all_orders(self):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT * FROM orders
                    ORDER BY created_at DESC
                """)
                return cur.fetchall()

    def update_order_status(self, order_id, status):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE orders
                    SET status = %s
                    WHERE id = %s
                """, (status, order_id))

    def update_payment(self, order_id, payment_status):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE orders
                    SET payment_status = %s
                    WHERE id = %s
                """, (payment_status, order_id))

    # -------------------------------------------------
    # SUPPORT TICKETS
    # -------------------------------------------------

    def save_ticket(self, user_id, message):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO tickets (user_id, message)
                    VALUES (%s, %s)
                    RETURNING id
                """, (str(user_id), message))
                return cur.fetchone()["id"]

    def get_open_tickets(self):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT * FROM tickets
                    WHERE status = 'open'
                    ORDER BY created_at ASC
                """)
                return cur.fetchall()

    def reply_ticket(self, ticket_id, reply):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE tickets
                    SET reply = %s,
                        status = 'answered'
                    WHERE id = %s
                """, (reply, ticket_id))

    # -------------------------------------------------
    # TRACKING
    # -------------------------------------------------

    def save_tracking_request(self, user_id, order_number):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO tracking_requests
                    (user_id, order_number)
                    VALUES (%s, %s)
                    RETURNING id
                """, (str(user_id), str(order_number)))
                return cur.fetchone()["id"]

    # -------------------------------------------------
    # PARTNERS
    # -------------------------------------------------

    def save_partner(
        self,
        user_id,
        full_name,
        phone,
        address=None
    ):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO partners
                    (user_id, full_name, phone, address)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (user_id)
                    DO UPDATE SET
                        full_name = EXCLUDED.full_name,
                        phone = EXCLUDED.phone,
                        address = EXCLUDED.address
                    RETURNING id
                """, (
                    str(user_id),
                    full_name,
                    phone,
                    address
                ))
                return cur.fetchone()["id"]

    # -------------------------------------------------
    # CHANNEL PUBLISH HISTORY
    # -------------------------------------------------

    def has_published(self, product_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT 1
                    FROM publish_history
                    WHERE product_id = %s
                    LIMIT 1
                """, (str(product_id),))
                return cur.fetchone() is not None

    def mark_published(self, product_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO publish_history (product_id)
                    VALUES (%s)
                    ON CONFLICT (product_id)
                    DO UPDATE SET published_at = NOW()
                """, (str(product_id),))

    # -------------------------------------------------
    # CHANNEL QUEUE
    # -------------------------------------------------

    def add_channel_item(
        self,
        product_id,
        content,
        content_hash=None
    ):
        """
        خروجی:
        - شناسه رکورد جدید یا رکورد ردشده‌ای که محتوایش تغییر کرده
        - None اگر محصول نباید دوباره پیشنهاد شود
        """

        product_id = str(product_id)

        with self.connection() as conn:
            with conn.cursor() as cur:

                # جلوگیری از اجرای هم‌زمان اسکن برای یک محصول
                cur.execute("""
                    SELECT pg_advisory_xact_lock(
                        hashtext(%s)::bigint
                    )
                """, (product_id,))

                # محصولی که قبلاً منتشر شده، دوباره پیشنهاد نمی‌شود
                cur.execute("""
                    SELECT 1
                    FROM publish_history
                    WHERE product_id = %s
                    LIMIT 1
                """, (product_id,))

                if cur.fetchone():
                    return None

                # وضعیت‌های فعال یا منتشرشده
                cur.execute("""
                    SELECT id
                    FROM channel_queue
                    WHERE product_id = %s
                      AND status IN (
                          'pending',
                          'approved',
                          'published'
                      )
                    ORDER BY id DESC
                    LIMIT 1
                """, (product_id,))

                existing = cur.fetchone()

                if existing:
                    return None

                # آخرین پیشنهاد ردشده
                cur.execute("""
                    SELECT id, content_hash
                    FROM channel_queue
                    WHERE product_id = %s
                      AND status = 'rejected'
                    ORDER BY id DESC
                    LIMIT 1
                    FOR UPDATE
                """, (product_id,))

                rejected = cur.fetchone()

                if rejected:
                    old_hash = rejected.get("content_hash")

                    # اگر محتوا تغییر نکرده باشد، پیشنهاد جدید نساز
                    if old_hash == content_hash:
                        return None

                    # محتوای تغییرکرده را روی همان رکورد بازگردان
                    cur.execute("""
                        UPDATE channel_queue
                        SET content = %s,
                            content_hash = %s,
                            status = 'pending',
                            reviewed_at = NULL,
                            published_at = NULL,
                            channel_message_id = NULL,
                            error = NULL,
                            created_at = NOW()
                        WHERE id = %s
                          AND status = 'rejected'
                        RETURNING id
                    """, (
                        Jsonb(content or {}),
                        content_hash,
                        rejected["id"]
                    ))

                    updated = cur.fetchone()
                    return updated["id"] if updated else None

                # اولین پیشنهاد محصول
                cur.execute("""
                    INSERT INTO channel_queue
                    (product_id, content, status, content_hash)
                    VALUES (%s, %s, 'pending', %s)
                    RETURNING id
                """, (
                    product_id,
                    Jsonb(content or {}),
                    content_hash
                ))

                return cur.fetchone()["id"]

    def get_channel_queue(self, limit=50):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT *
                    FROM channel_queue
                    WHERE status = 'pending'
                    ORDER BY created_at ASC
                    LIMIT %s
                """, (limit,))
                return cur.fetchall()

    def get_channel_item(self, item_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT *
                    FROM channel_queue
                    WHERE id = %s
                """, (item_id,))
                return cur.fetchone()

    def approve_channel_item(self, item_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE channel_queue
                    SET status = 'approved',
                        reviewed_at = NOW(),
                        error = NULL
                    WHERE id = %s
                      AND status = 'pending'
                """, (item_id,))
                return cur.rowcount > 0

    def reject_channel_item(self, item_id):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE channel_queue
                    SET status = 'rejected',
                        reviewed_at = NOW()
                    WHERE id = %s
                      AND status = 'pending'
                """, (item_id,))
                return cur.rowcount > 0

    def mark_channel_item_published(
        self,
        item_id,
        message_id=None
    ):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE channel_queue
                    SET status = 'published',
                        published_at = NOW(),
                        channel_message_id = %s,
                        error = NULL
                    WHERE id = %s
                      AND status = 'approved'
                """, (
                    str(message_id) if message_id is not None else None,
                    item_id
                ))
                return cur.rowcount > 0

    def set_channel_item_error(self, item_id, error):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE channel_queue
                    SET error = %s
                    WHERE id = %s
                """, (str(error)[:1000], item_id))

    def update_channel_item(self, item_id, status):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    UPDATE channel_queue
                    SET status = %s
                    WHERE id = %s
                """, (status, item_id))

    # -------------------------------------------------
    # SETTINGS
    # -------------------------------------------------

    def get_setting(self, key, default=None):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT value
                    FROM settings
                    WHERE key = %s
                """, (key,))
                result = cur.fetchone()
                return result["value"] if result else default

    def set_setting(self, key, value):
        with self.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO settings (key, value)
                    VALUES (%s, %s)
                    ON CONFLICT (key)
                    DO UPDATE SET value = EXCLUDED.value
                """, (key, str(value)))
