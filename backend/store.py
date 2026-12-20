import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .contracts import Profile, Source, Turn


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS turns (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS searches (
                    turn_id TEXT PRIMARY KEY REFERENCES turns(id),
                    query TEXT NOT NULL, sources TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY,
                    turn_id TEXT UNIQUE NOT NULL REFERENCES turns(id),
                    text TEXT NOT NULL, event_date TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS event_links (
                    event_id INTEGER REFERENCES events(id),
                    related_id INTEGER REFERENCES events(id),
                    PRIMARY KEY (event_id, related_id)
                );
                CREATE TABLE IF NOT EXISTS profile (
                    id INTEGER PRIMARY KEY CHECK(id = 1), data TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def turn(self, turn_id: str) -> Turn | None:
        with self.connect() as db:
            row = db.execute("SELECT data FROM turns WHERE id = ?", (turn_id,)).fetchone()
        return Turn.model_validate_json(row["data"]) if row else None

    def turns(self, limit: int = 20) -> list[Turn]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT data FROM turns ORDER BY rowid DESC LIMIT ?", (limit,),
            ).fetchall()
        return [Turn.model_validate_json(row["data"]) for row in reversed(rows)]

    def searches(self, query: str) -> list[dict]:
        terms = query.lower().split()[:8]
        with self.connect() as db:
            rows = db.execute("SELECT * FROM searches ORDER BY rowid DESC").fetchall()
        if terms:
            matches = []
            for row in rows:
                content = (row["query"] + row["sources"]).lower()
                score = sum(term in content for term in terms)
                if score:
                    matches.append((score, row))
            rows = [row for _, row in sorted(matches, key=lambda match: match[0], reverse=True)]
        return [{"query": row["query"], "sources": json.loads(row["sources"])} for row in rows[:15]]

    def events(self) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("""
                SELECT e.id, e.text, e.event_date, t.created_at,
                    GROUP_CONCAT(l.related_id) AS related_ids
                FROM events e JOIN turns t ON t.id = e.turn_id
                LEFT JOIN event_links l ON l.event_id = e.id
                GROUP BY e.id ORDER BY e.id DESC LIMIT 100
            """).fetchall()
        return [
            {**dict(row), "related_ids": [int(item) for item in (row["related_ids"] or "").split(",") if item]}
            for row in rows
        ]

    def profile(self) -> Profile:
        with self.connect() as db:
            row = db.execute("SELECT data FROM profile WHERE id = 1").fetchone()
        if row:
            return Profile.model_validate_json(row["data"])
        return Profile(role="Голосовой помощник по поиску и заметкам", style="Отвечай кратко", priorities=[])

    def set_profile(self, profile: Profile) -> None:
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO profile VALUES (1, ?)", (profile.model_dump_json(),))

    def save(
        self, turn: Turn, search: tuple[str, list[Source]] | None,
        event: tuple[str, str, list[int]] | None,
    ) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO turns VALUES (?, ?, ?)", (turn.id, turn.created_at, turn.model_dump_json()))
            if search:
                query, sources = search
                db.execute(
                    "INSERT INTO searches VALUES (?, ?, ?)",
                    (turn.id, query, json.dumps([source.model_dump() for source in sources], ensure_ascii=False)),
                )
            if event:
                text, date, related = event
                cursor = db.execute(
                    "INSERT INTO events (turn_id, text, event_date) VALUES (?, ?, ?)",
                    (turn.id, text, date),
                )
                db.executemany(
                    "INSERT OR IGNORE INTO event_links SELECT ?, id FROM events WHERE id = ? AND id != ?",
                    [(cursor.lastrowid, item, cursor.lastrowid) for item in related],
                )
