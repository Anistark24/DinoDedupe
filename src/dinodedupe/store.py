"""The SQLite database that holds everything DinoDedupe knows about one photo folder.

Tables
------
images         one row per photo ever found: relative path, size, mtime, whether it
               is still present, and its embedding with the key of the settings it
               was made with
groups         one row per group: its number (group 1, 2, ...) and its anchor photo
group_members  which group each photo belongs to (a photo is in at most one group)
decisions      Keep / Remove per photo, and when a Remove was applied
runs           settings and results of each process / regroup run
meta           schema version

Every change is made inside a transaction, so an interrupted run can never leave
the database half-written: the last unfinished transaction is simply discarded.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from dinodedupe.scanner import FileInfo

SCHEMA_VERSION = 1
KEEP, REMOVE = "Keep", "Remove"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS images (
    id            INTEGER PRIMARY KEY,
    rel_path      TEXT    NOT NULL UNIQUE,
    size          INTEGER NOT NULL,
    mtime_ns      INTEGER NOT NULL,
    present       INTEGER NOT NULL DEFAULT 1,
    embedding_key TEXT,
    embedding     BLOB,
    embedded_at   TEXT
);
CREATE TABLE IF NOT EXISTS groups (
    id         INTEGER PRIMARY KEY,
    number     INTEGER NOT NULL UNIQUE,
    anchor_id  INTEGER NOT NULL REFERENCES images(id),
    created_at TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS group_members (
    image_id INTEGER PRIMARY KEY REFERENCES images(id),
    group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_members_group ON group_members(group_id);
CREATE TABLE IF NOT EXISTS decisions (
    image_id   INTEGER PRIMARY KEY REFERENCES images(id),
    decision   TEXT NOT NULL CHECK (decision IN ('Keep', 'Remove')),
    decided_at TEXT NOT NULL,
    applied_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL,
    started_at TEXT NOT NULL,
    settings   TEXT NOT NULL,
    summary    TEXT
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class SyncResult:
    """What changed in the folder since the last scan (relative paths)."""
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)    # size or mtime differ: embedding cleared
    returned: list[str] = field(default_factory=list)   # missing before, found again
    missing: list[str] = field(default_factory=list)    # present before, not found now
    unchanged: int = 0


@dataclass(frozen=True)
class Embeddings:
    ids: np.ndarray          # image ids, shape (n,)
    rel_paths: list[str]
    vectors: np.ndarray      # float32, shape (n, dim)

    def __len__(self) -> int:
        return len(self.ids)


class Store:
    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")   # the review page can read while process writes
        self.conn.executescript(_SCHEMA)
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None:
            with self.conn:
                self.conn.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        elif int(row[0]) > SCHEMA_VERSION:
            self.conn.close()
            raise RuntimeError(f"{self.path} was made by a newer DinoDedupe version. Please update DinoDedupe.")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @contextmanager
    def transaction(self):
        """Commit everything inside the block together, or nothing if it fails."""
        with self.conn:
            yield self.conn

    # ----------------------------------------------------------------------- scanning

    def sync_scan(self, files: dict[str, FileInfo]) -> SyncResult:
        """Bring the images table in line with a fresh scan of the folder.

        New photos are added. A photo whose size or mtime changed loses its embedding,
        so it is embedded again. Photos that are gone are marked missing (their rows,
        embeddings and decisions are kept, e.g. for anchors and history).
        """
        result = SyncResult()
        known = {r[0]: r[1:] for r in self.conn.execute(
            "SELECT rel_path, id, size, mtime_ns, present FROM images")}
        with self.transaction() as c:
            for rel, info in files.items():
                row = known.get(rel)
                if row is None:
                    c.execute("INSERT INTO images (rel_path, size, mtime_ns) VALUES (?, ?, ?)",
                              (rel, info.size, info.mtime_ns))
                    result.new.append(rel)
                    continue
                image_id, size, mtime_ns, present = row
                modified = (size, mtime_ns) != (info.size, info.mtime_ns)
                if modified:
                    c.execute("UPDATE images SET size = ?, mtime_ns = ?, present = 1, embedding = NULL, "
                              "embedding_key = NULL, embedded_at = NULL WHERE id = ?",
                              (info.size, info.mtime_ns, image_id))
                elif not present:
                    c.execute("UPDATE images SET present = 1 WHERE id = ?", (image_id,))
                if not present:
                    result.returned.append(rel)
                elif modified:
                    result.changed.append(rel)
                else:
                    result.unchanged += 1
            gone = [(rel, row[0]) for rel, row in known.items() if row[3] and rel not in files]
            c.executemany("UPDATE images SET present = 0 WHERE id = ?", [(i,) for _, i in gone])
            result.missing = [rel for rel, _ in gone]
        return result

    # ----------------------------------------------------------------------- embeddings

    def needing_embedding(self, embedding_key: str) -> list[tuple[int, str]]:
        """(id, rel_path) of present photos with no embedding, or one made with other settings."""
        return self.conn.execute(
            "SELECT id, rel_path FROM images WHERE present = 1 AND "
            "(embedding IS NULL OR embedding_key IS NOT ?) ORDER BY rel_path",
            (embedding_key,)).fetchall()

    def save_embeddings(self, items, embedding_key: str) -> None:
        """Store embeddings for [(image_id, vector), ...] in one transaction."""
        now = _now()
        rows = [(np.asarray(v, dtype=np.float32).tobytes(), embedding_key, now, int(i)) for i, v in items]
        with self.transaction() as c:
            c.executemany("UPDATE images SET embedding = ?, embedding_key = ?, embedded_at = ? WHERE id = ?",
                          rows)

    def load_embeddings(self, embedding_key: str, present_only: bool = True) -> Embeddings:
        """Embeddings made with `embedding_key`, in sorted path order."""
        sql = ("SELECT id, rel_path, embedding FROM images WHERE embedding IS NOT NULL "
               "AND embedding_key = ?" + (" AND present = 1" if present_only else "") + " ORDER BY rel_path")
        rows = self.conn.execute(sql, (embedding_key,)).fetchall()
        if not rows:
            return Embeddings(np.zeros(0, dtype=np.int64), [], np.zeros((0, 0), dtype=np.float32))
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        vectors = np.stack([np.frombuffer(r[2], dtype=np.float32) for r in rows])
        return Embeddings(ids, [r[1] for r in rows], vectors)

    def clear_embeddings(self) -> int:
        with self.transaction() as c:
            return c.execute("UPDATE images SET embedding = NULL, embedding_key = NULL, embedded_at = NULL "
                             "WHERE embedding IS NOT NULL").rowcount

    # ----------------------------------------------------------------------- decisions

    def clear_decisions(self) -> int:
        with self.transaction() as c:
            return c.execute("DELETE FROM decisions").rowcount

    # ----------------------------------------------------------------------- runs

    def log_run(self, kind: str, settings: dict, summary: dict | None = None) -> int:
        with self.transaction() as c:
            return c.execute("INSERT INTO runs (kind, started_at, settings, summary) VALUES (?, ?, ?, ?)",
                             (kind, _now(), json.dumps(settings),
                              json.dumps(summary) if summary is not None else None)).lastrowid

    # ----------------------------------------------------------------------- counts

    def counts(self) -> dict[str, int]:
        q = lambda sql: self.conn.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "present": q("SELECT COUNT(*) FROM images WHERE present = 1"),
            "missing": q("SELECT COUNT(*) FROM images WHERE present = 0"),
            "embedded": q("SELECT COUNT(*) FROM images WHERE present = 1 AND embedding IS NOT NULL"),
            "groups": q("SELECT COUNT(*) FROM groups"),
            "decided": q("SELECT COUNT(*) FROM decisions"),
            "to_remove": q("SELECT COUNT(*) FROM decisions d JOIN images i ON i.id = d.image_id "
                           "WHERE d.decision = 'Remove' AND d.applied_at IS NULL AND i.present = 1"),
        }
