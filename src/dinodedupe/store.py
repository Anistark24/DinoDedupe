"""The SQLite database that holds everything DinoDedupe knows about one photo folder.

Tables
------
images         one row per photo ever found: relative path, size, mtime, whether it
               is still present, and its embedding with the settings key it was made with
groups         one row per group: its number (group 1, 2, ...) and its anchor photo
group_members  which group each photo belongs to (a photo is in at most one group)
decisions      Keep / Remove per photo, and when a Remove was applied
meta           key/value pairs: schema version, settings the current groups were built with

Changes are made inside transactions, so an interrupted run never leaves the
database half-written.
"""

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
"""

_CLEAR_EMBEDDING = "embedding = NULL, embedding_key = NULL, embedded_at = NULL"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class SyncResult:
    """What changed in the folder since the last scan (relative paths)."""
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)    # size or mtime differ, so embedded again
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
        self.conn.row_factory = sqlite3.Row                # rows can be read by column name
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")     # the review page can read while process writes
        self.conn.executescript(_SCHEMA)

        version = self.get_meta("schema_version")
        if version is None:
            self.set_meta("schema_version", SCHEMA_VERSION)
        elif int(version) > SCHEMA_VERSION:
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

    # ----------------------------------------------------------------------- meta

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value) -> None:
        with self.transaction() as c:
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(value)))

    # ----------------------------------------------------------------------- scanning

    def sync_scan(self, files: dict[str, FileInfo]) -> SyncResult:
        """Bring the images table in line with a fresh scan of the folder.

        New photos are added. A photo whose size or mtime changed loses its embedding.
        Photos that are gone are marked missing; their rows are kept for history.
        """
        result = SyncResult()
        known = {row["rel_path"]: row for row in self.conn.execute(
            "SELECT id, rel_path, size, mtime_ns, present FROM images")}

        with self.transaction() as c:
            for rel, info in files.items():
                row = known.get(rel)
                if row is None:
                    c.execute("INSERT INTO images (rel_path, size, mtime_ns) VALUES (?, ?, ?)",
                              (rel, info.size, info.mtime_ns))
                    result.new.append(rel)
                    continue

                was_missing = not row["present"]
                modified = (row["size"], row["mtime_ns"]) != (info.size, info.mtime_ns)
                if modified:
                    c.execute(f"UPDATE images SET size = ?, mtime_ns = ?, present = 1, {_CLEAR_EMBEDDING} "
                              "WHERE id = ?", (info.size, info.mtime_ns, row["id"]))
                elif was_missing:
                    c.execute("UPDATE images SET present = 1 WHERE id = ?", (row["id"],))

                if was_missing:
                    result.returned.append(rel)
                elif modified:
                    result.changed.append(rel)
                else:
                    result.unchanged += 1

            gone = [row for rel, row in known.items() if row["present"] and rel not in files]
            c.executemany("UPDATE images SET present = 0 WHERE id = ?", [(row["id"],) for row in gone])
            result.missing = [row["rel_path"] for row in gone]
        return result

    # ----------------------------------------------------------------------- embeddings

    def needing_embedding(self, embedding_key: str) -> list[tuple[int, str]]:
        """(id, rel_path) of present photos with no embedding, or one made with other settings."""
        rows = self.conn.execute(
            "SELECT id, rel_path FROM images WHERE present = 1 AND "
            "(embedding IS NULL OR embedding_key IS NOT ?) ORDER BY rel_path", (embedding_key,))
        return [(row["id"], row["rel_path"]) for row in rows]

    def save_embeddings(self, items, embedding_key: str) -> None:
        """Store embeddings for [(image_id, vector), ...] in one transaction."""
        now = _now()
        rows = [(np.asarray(v, dtype=np.float32).tobytes(), embedding_key, now, int(i)) for i, v in items]
        with self.transaction() as c:
            c.executemany("UPDATE images SET embedding = ?, embedding_key = ?, embedded_at = ? WHERE id = ?",
                          rows)

    def load_embeddings(self, embedding_key: str, present_only: bool = True) -> Embeddings:
        """Embeddings made with `embedding_key`, in sorted path order."""
        sql = "SELECT id, rel_path, embedding FROM images WHERE embedding_key = ? AND embedding IS NOT NULL"
        if present_only:
            sql += " AND present = 1"
        rows = self.conn.execute(sql + " ORDER BY rel_path", (embedding_key,)).fetchall()
        if not rows:
            return Embeddings(np.zeros(0, dtype=np.int64), [], np.zeros((0, 0), dtype=np.float32))
        ids = np.array([row["id"] for row in rows], dtype=np.int64)
        vectors = np.stack([np.frombuffer(row["embedding"], dtype=np.float32) for row in rows])
        return Embeddings(ids, [row["rel_path"] for row in rows], vectors)

    def clear_embeddings(self) -> int:
        with self.transaction() as c:
            return c.execute(f"UPDATE images SET {_CLEAR_EMBEDDING} WHERE embedding IS NOT NULL").rowcount

    # ----------------------------------------------------------------------- decisions

    def clear_decisions(self) -> int:
        with self.transaction() as c:
            return c.execute("DELETE FROM decisions").rowcount

    # ----------------------------------------------------------------------- counts

    def _count(self, sql: str) -> int:
        return self.conn.execute(sql).fetchone()[0]

    def counts(self) -> dict[str, int]:
        return {
            "present": self._count("SELECT COUNT(*) FROM images WHERE present = 1"),
            "missing": self._count("SELECT COUNT(*) FROM images WHERE present = 0"),
            "embedded": self._count("SELECT COUNT(*) FROM images WHERE present = 1 AND embedding IS NOT NULL"),
            "groups": self._count("SELECT COUNT(*) FROM groups"),
            "decided": self._count("SELECT COUNT(*) FROM decisions"),
            "to_remove": self._count(
                "SELECT COUNT(*) FROM decisions d JOIN images i ON i.id = d.image_id "
                "WHERE d.decision = 'Remove' AND d.applied_at IS NULL AND i.present = 1"),
        }
