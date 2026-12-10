import sqlite3
import time


class Database:
    def __init__(self, path: str):
        import os
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id        INTEGER PRIMARY KEY,
                username       TEXT,
                premium_until  INTEGER DEFAULT 0,
                joined_at      INTEGER
            );
            CREATE TABLE IF NOT EXISTS watches (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id       INTEGER NOT NULL,
                username      TEXT NOT NULL,
                status        TEXT DEFAULT 'unknown',
                last_checked  INTEGER DEFAULT 0,
                created_at    INTEGER,
                UNIQUE(user_id, username)
            );
            CREATE INDEX IF NOT EXISTS idx_watches_due ON watches(last_checked);
            """
        )
        self.conn.commit()

    def ensure_user(self, user_id: int, username: str | None = None):
        self.conn.execute(
            "INSERT OR IGNORE INTO users(user_id, username, joined_at) VALUES(?,?,?)",
            (user_id, username, int(time.time())),
        )
        if username:
            self.conn.execute("UPDATE users SET username=? WHERE user_id=?", (username, user_id))
        self.conn.commit()

    def is_premium(self, user_id: int) -> bool:
        row = self.conn.execute(
            "SELECT premium_until FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        return bool(row and row["premium_until"] > time.time())

    def set_premium(self, user_id: int, days: int) -> int:
        row = self.conn.execute(
            "SELECT premium_until FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        base = max(int(time.time()), row["premium_until"] if row else 0)
        until = base + days * 86400
        self.conn.execute(
            "INSERT INTO users(user_id, premium_until, joined_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET premium_until=?",
            (user_id, until, int(time.time()), until),
        )
        self.conn.commit()
        return until

    def add_watch(self, user_id: int, username: str) -> bool:
        try:
            self.conn.execute(
                "INSERT INTO watches(user_id, username, created_at) VALUES(?,?,?)",
                (user_id, username.lower(), int(time.time())),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def remove_watch(self, user_id: int, username: str):
        self.conn.execute(
            "DELETE FROM watches WHERE user_id=? AND username=?", (user_id, username)
        )
        self.conn.commit()

    def count_watches(self, user_id: int) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) c FROM watches WHERE user_id=?", (user_id,)
        ).fetchone()["c"]

    def list_watches(self, user_id: int):
        return self.conn.execute(
            "SELECT * FROM watches WHERE user_id=? ORDER BY created_at", (user_id,)
        ).fetchall()

    def get_watch(self, user_id: int, username: str):
        return self.conn.execute(
            "SELECT * FROM watches WHERE user_id=? AND username=?",
            (user_id, username),
        ).fetchone()

    def set_watch_state(self, watch_id: int, status: str):
        self.conn.execute(
            "UPDATE watches SET status=?, last_checked=? WHERE id=?",
            (status, int(time.time()), watch_id),
        )
        self.conn.commit()

    def due_watches(self, limit: int):
        now = int(time.time())
        import config
        return self.conn.execute(
            """
            SELECT w.*, u.premium_until FROM watches w
            JOIN users u ON u.user_id = w.user_id
            WHERE w.last_checked + CASE WHEN u.premium_until > ?
                    THEN ? ELSE ? END <= ?
            ORDER BY (u.premium_until > ?) DESC, w.last_checked ASC
            LIMIT ?
            """,
            (now, config.PREMIUM_INTERVAL, config.FREE_INTERVAL, now, now, limit),
        ).fetchall()

    def stats(self):
        c = self.conn
        users = c.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        premium = c.execute(
            "SELECT COUNT(*) c FROM users WHERE premium_until > ?", (time.time(),)
        ).fetchone()["c"]
        watches = c.execute("SELECT COUNT(*) c FROM watches").fetchone()["c"]
        return users, premium, watches
