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
                referrer_id    INTEGER,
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
            CREATE TABLE IF NOT EXISTS events (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                username   TEXT NOT NULL,
                freed_at   INTEGER NOT NULL
            );
            """
        )
        # миграция старых баз: колонки referrer_id и muted
        cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(users)")]
        for col, decl in (("referrer_id", "INTEGER"), ("muted", "INTEGER DEFAULT 0")):
            if col not in cols:
                try:
                    self.conn.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
                    self.conn.commit()
                except sqlite3.OperationalError:
                    pass

    # ---------- users ----------
    def ensure_user(self, user_id: int, username: str | None = None) -> bool:
        """True — новый пользователь."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO users(user_id, username, joined_at) VALUES(?,?,?)",
            (user_id, username, int(time.time())),
        )
        if username:
            self.conn.execute("UPDATE users SET username=? WHERE user_id=?", (username, user_id))
        self.conn.commit()
        return cur.rowcount > 0

    def set_referrer(self, user_id: int, referrer_id: int) -> bool:
        """Ставит реферера только если он ещё не задан."""
        self.conn.execute(
            "UPDATE users SET referrer_id=? WHERE user_id=? AND referrer_id IS NULL",
            (referrer_id, user_id),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT referrer_id FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        return bool(row and row["referrer_id"] == referrer_id)

    def count_refs(self, user_id: int) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) c FROM users WHERE referrer_id=?", (user_id,)
        ).fetchone()["c"]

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

    def toggle_mute(self, user_id: int) -> bool:
        """Вкл/выкл «тишину» (алерты освобождений не приходят). Возвращает новое состояние."""
        row = self.conn.execute(
            "SELECT muted FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        val = 0 if (row and row["muted"]) else 1
        self.conn.execute(
            "INSERT INTO users(user_id, muted, joined_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET muted=?",
            (user_id, val, int(time.time()), val),
        )
        self.conn.commit()
        return bool(val)

    def get_muted(self, user_id: int) -> bool:
        row = self.conn.execute(
            "SELECT muted FROM users WHERE user_id=?", (user_id,)
        ).fetchone()
        return bool(row and row["muted"])

    # ---------- watches ----------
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

    # ---------- events (лента освобождений) ----------
    def add_event(self, username: str):
        self.conn.execute(
            "INSERT INTO events(username, freed_at) VALUES(?,?)",
            (username, int(time.time())),
        )
        self.conn.commit()

    def recent_events(self, hours: int = 48, limit: int = 10):
        return self.conn.execute(
            "SELECT * FROM events WHERE freed_at > ? ORDER BY freed_at DESC LIMIT ?",
            (int(time.time()) - hours * 3600, limit),
        ).fetchall()

    def stats(self):
        c = self.conn
        users = c.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        premium = c.execute(
            "SELECT COUNT(*) c FROM users WHERE premium_until > ?", (time.time(),)
        ).fetchone()["c"]
        watches = c.execute("SELECT COUNT(*) c FROM watches").fetchone()["c"]
        freed = c.execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
        return users, premium, watches, freed
