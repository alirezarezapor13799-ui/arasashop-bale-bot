
import os
import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone


class Database:
    def __init__(self, database_path=None):
        self.database_path = database_path or os.getenv(
            "DATABASE_PATH",
            "data/arasa_shop.db"
        )

        Path(self.database_path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.create_tables()

    def connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=30
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def create_tables(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode = WAL")

            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    first_name TEXT,
                    username TEXT,
                    phone TEXT,
                    joined_channel INTEGER DEFAULT 0,
                    ad_consent INTEGER DEFAULT 0,
                    created_at TEXT,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    product_name TEXT,
                    variant TEXT,
                    quantity INTEGER DEFAULT 1,
                    unit_price INTEGER DEFAULT 0,
                    total_price INTEGER DEFAULT 0,
                    buyer_name TEXT,
                    phone TEXT,
                    address TEXT,
                    postal_code TEXT,
                    status TEXT DEFAULT 'pending_payment',
                    payment_status TEXT DEFAULT 'unpaid',
                    payment_reference TEXT,
                    created_at TEXT,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    message TEXT,
                    reply TEXT,
                    status TEXT DEFAULT 'open',
                    created_at TEXT,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS tracking_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    order_number TEXT,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT
                );

                CREATE TABLE IF NOT EXISTS partners (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    name TEXT,
                    phone TEXT,
                    address TEXT,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT
                );

                CREATE TABLE IF NOT EXISTS publish_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT NOT NULL,
                    channel_id TEXT,
                    published_at TEXT
                );

                CREATE TABLE IF NOT EXISTS channel_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id TEXT NOT NULL,
                    product_data TEXT,
                    status TEXT DEFAULT 'pending',
                    scheduled_at TEXT,
                    created_at TEXT
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
            """)

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    def save_user(
        self,
        user_id,
        first_name=None,
        username=None,
        phone=None
    ):
        now = self.now()

        with self.connect() as db:
            db.execute("""
                INSERT INTO users (
                    user_id, first_name, username,
                    phone, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    first_name = COALESCE(
                        excluded.first_name, users.first_name
                    ),
                    username = COALESCE(
                        excluded.username, users.username
                    ),
                    phone = COALESCE(
                        excluded.phone, users.phone
                    ),
                    updated_at = excluded.updated_at
            """, (
                str(user_id),
                first_name,
                username,
                phone,
                now,
                now
            ))

    def get_user(self, user_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM users WHERE user_id = ?",
                (str(user_id),)
            ).fetchone()

            return dict(row) if row else None

    def set_membership(self, user_id, joined):
        with self.connect() as db:
            db.execute("""
                UPDATE users
                SET joined_channel = ?, updated_at = ?
                WHERE user_id = ?
            """, (
                1 if joined else 0,
                self.now(),
                str(user_id)
            ))

    def set_ad_consent(self, user_id, consent):
        with self.connect() as db:
            db.execute("""
                UPDATE users
                SET ad_consent = ?, updated_at = ?
                WHERE user_id = ?
            """, (
                1 if consent else 0,
                self.now(),
                str(user_id)
            ))

    def save_order(self, order):
        now = self.now()

        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO orders (
                    user_id, product_id, product_name,
                    variant, quantity, unit_price,
                    total_price, buyer_name, phone,
                    address, postal_code, status,
                    payment_status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(order["user_id"]),
                str(order["product_id"]),
                order.get("product_name"),
                order.get("variant"),
                int(order.get("quantity", 1)),
                int(order.get("unit_price", 0)),
                int(order.get("total_price", 0)),
                order.get("buyer_name"),
                order.get("phone"),
                order.get("address"),
                order.get("postal_code"),
                order.get("status", "pending_payment"),
                order.get("payment_status", "unpaid"),
                now,
                now
            ))

            return cursor.lastrowid

    def get_order(self, order_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM orders WHERE id = ?",
                (int(order_id),)
            ).fetchone()

            return dict(row) if row else None

    def get_user_orders(self, user_id):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM orders
                WHERE user_id = ?
                ORDER BY id DESC
            """, (str(user_id),)).fetchall()

            return [dict(row) for row in rows]

    def get_all_orders(self, limit=100):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM orders
                ORDER BY id DESC
                LIMIT ?
            """, (int(limit),)).fetchall()

            return [dict(row) for row in rows]

    def update_order_status(self, order_id, status):
        with self.connect() as db:
            db.execute("""
                UPDATE orders
                SET status = ?, updated_at = ?
                WHERE id = ?
            """, (
                status,
                self.now(),
                int(order_id)
            ))

    def update_payment(
        self,
        order_id,
        payment_status,
        reference=None
    ):
        with self.connect() as db:
            db.execute("""
                UPDATE orders
                SET payment_status = ?,
                    payment_reference = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                payment_status,
                reference,
                self.now(),
                int(order_id)
            ))

    def save_ticket(self, user_id, message):
        now = self.now()

        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO tickets (
                    user_id, message, created_at, updated_at
                )
                VALUES (?, ?, ?, ?)
            """, (
                str(user_id),
                message,
                now,
                now
            ))

            return cursor.lastrowid

    def get_open_tickets(self):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM tickets
                WHERE status = 'open'
                ORDER BY id DESC
            """).fetchall()

            return [dict(row) for row in rows]

    def reply_ticket(self, ticket_id, reply):
        with self.connect() as db:
            db.execute("""
                UPDATE tickets
                SET reply = ?, status = 'answered',
                    updated_at = ?
                WHERE id = ?
            """, (
                reply,
                self.now(),
                int(ticket_id)
            ))

    def save_tracking_request(self, user_id, order_number):
        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO tracking_requests (
                    user_id, order_number, created_at
                )
                VALUES (?, ?, ?)
            """, (
                str(user_id),
                str(order_number),
                self.now()
            ))

            return cursor.lastrowid

    def save_partner(self, user_id, data):
        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO partners (
                    user_id, name, phone, address, created_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                str(user_id),
                data.get("name"),
                data.get("phone"),
                data.get("address"),
                self.now()
            ))

            return cursor.lastrowid

    def has_published(self, product_id):
        with self.connect() as db:
            row = db.execute("""
                SELECT id FROM publish_history
                WHERE product_id = ?
                LIMIT 1
            """, (str(product_id),)).fetchone()

            return row is not None

    def mark_published(self, product_id, channel_id=None):
        with self.connect() as db:
            db.execute("""
                INSERT INTO publish_history (
                    product_id, channel_id, published_at
                )
                VALUES (?, ?, ?)
            """, (
                str(product_id),
                str(channel_id) if channel_id else None,
                self.now()
            ))

    def add_to_channel_queue(self, product_id, product_data=None):
        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO channel_queue (
                    product_id, product_data, created_at
                )
                VALUES (?, ?, ?)
            """, (
                str(product_id),
                json.dumps(
                    product_data or {},
                    ensure_ascii=False
                ),
                self.now()
            ))

            return cursor.lastrowid

    def get_pending_channel_posts(self, limit=50):
        with self.connect() as db:
            rows = db.execute("""
                SELECT * FROM channel_queue
                WHERE status = 'pending'
                ORDER BY id ASC
                LIMIT ?
            """, (int(limit),)).fetchall()

            result = []

            for row in rows:
                item = dict(row)
                try:
                    item["product_data"] = json.loads(
                        item["product_data"] or "{}"
                    )
                except (ValueError, TypeError):
                    item["product_data"] = {}

                result.append(item)

            return result

    def update_channel_post(self, post_id, status):
        with self.connect() as db:
            db.execute("""
                UPDATE channel_queue
                SET status = ?
                WHERE id = ?
            """, (
                status,
                int(post_id)
            ))

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute("""
                INSERT INTO settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value
            """, (
                str(key),
                str(value)
            ))

    def get_setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM settings WHERE key = ?",
                (str(key),)
            ).fetchone()

            return row["value"] if row else default
