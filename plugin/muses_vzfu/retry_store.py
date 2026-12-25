# SPDX-License-Identifier: GPL-3.0-only
"""Persist retry jobs across QGIS sessions and serialize calculations per site."""
from __future__ import annotations

import errno
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_TIMEOUT = 1.0


class _Claim:
    def __init__(self, stream):
        self._stream = stream

    def release(self) -> None:
        # Closing the descriptor also releases the kernel lock on process exit.
        # Keep the file in place so every claimant locks the same inode.
        self._stream.close()


class Store:
    """A profile-local SQLite queue. Connections live for one operation only."""

    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    def _exists(self) -> bool:
        try:
            self.path.stat()
        except FileNotFoundError:
            return False
        return True

    def _read(self, key: str | None = None) -> dict[str, dict]:
        if not self._exists():
            return {}
        uri = self.path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=_TIMEOUT)) as db:
            # A second instance may be creating the first table, still uncommitted.
            if not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                return {}
            query = "SELECT site, job FROM retry_jobs"
            rows = db.execute(query) if key is None else db.execute(query + " WHERE site = ?", (key,))
            return {site: json.loads(job) for site, job in rows}

    def load(self) -> dict[str, dict]:
        return self._read()

    def get(self, site: Path) -> dict | None:
        key = str(Path(site).resolve())
        return self._read(key).get(key)

    def put(self, site: Path, job: dict) -> None:
        """Replace one entire job, preserving all other sites."""
        self._write(site, job)

    def remove(self, site: Path) -> None:
        self._write(site, None)

    def replace_if(self, site: Path, previous: dict, job: dict | None) -> bool:
        """Replace or delete only if the probe's original job is still pending."""
        return self._write(site, job, previous)

    def _write(self, site: Path, job: dict | None, previous: dict | None = None) -> bool:
        if (job is None or previous is not None) and not self._exists():
            return False
        key = str(Path(site).resolve())
        payload = None if job is None else json.dumps(job, ensure_ascii=False, allow_nan=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=_TIMEOUT)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS retry_jobs (site TEXT PRIMARY KEY, job TEXT NOT NULL)")
            if previous is not None:
                row = db.execute("SELECT job FROM retry_jobs WHERE site = ?", (key,)).fetchone()
                if row is None or json.loads(row[0]) != previous:
                    return False
            if payload is None:
                db.execute("DELETE FROM retry_jobs WHERE site = ?", (key,))
            else:
                db.execute("INSERT OR REPLACE INTO retry_jobs (site, job) VALUES (?, ?)", (key, payload))
        return True

    def claim(self, site: Path) -> _Claim | None:
        """Return a nonblocking, process-owned lock. Keep it until the calculation exits."""
        key = os.path.normcase(str(Path(site).resolve()))
        digest = hashlib.sha256(os.fsencode(key)).hexdigest()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stream = (self.path.parent / f"muses-{digest}.lock").open("a+b")
        try:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            stream.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return None
            raise
        return _Claim(stream)
