# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the profile queue and real operating-system locks without QGIS."""
import multiprocessing
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from plugin.muses_vzfu.retry_store import Store


def _race(path, site, other, start):
    queue = Store(path)
    start.wait(timeout=15)
    won = queue.replace_if(site, {"run": 0}, {"winner": other.name})
    queue.put(other, {"won": won})


def _crash_with_lock(path, busy, free):
    queue = Store(path)
    if queue.claim(busy) is not None:
        raise AssertionError("Another QGIS instance already owns this calculation")
    claim = queue.claim(free)
    if claim is None:
        raise AssertionError("Unrelated sites must not block one another")
    os._exit(23)  # Simulate a crash without releasing the lock or running Python cleanup.


class RetryStoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.path = root / "Profil Žilina #1" / "retry.sqlite"
        self.site = root / "Krasňany" / "ku_828459.yaml"
        self.other = root / "Druhé územie" / "ku_828459.yaml"
        self.store = Store(self.path)

    def test_missing_queue_is_empty_without_creating_files(self):
        self.assertEqual(self.store.load(), {})
        self.assertIsNone(self.store.get(self.site))
        self.store.remove(self.site)
        self.assertFalse(self.store.replace_if(self.site, {}, {"attempt": 2}))
        self.assertFalse(self.path.parent.exists())

    def test_independent_replacement_persistence_and_removal(self):
        alias = self.site.parent / "data" / ".." / self.site.name
        job = {"source": "VÚPOP", "steps": ["príprava", "mapy"], "retry": 5, "extra": None}
        self.store.put(alias, job)
        another = Store(self.path)
        self.assertEqual(another.get(self.site), job)
        another.put(self.other, {"source": "ZBGIS"})
        self.store.put(self.site, {"retry": 6})
        self.assertEqual(another.load(), {
            str(self.site): {"retry": 6}, str(self.other): {"source": "ZBGIS"},
        })
        another.remove(alias)
        self.store.remove(self.site)
        self.assertEqual(Store(self.path).load(), {str(self.other): {"source": "ZBGIS"}})

    def test_late_probe_cannot_erase_or_resurrect_a_newer_job(self):
        current = {"run": 9, "wait": True}
        self.store.put(self.site, current)
        self.assertTrue(self.store.replace_if(self.site, {"wait": True, "run": 9}, {"run": 10}))
        self.assertFalse(self.store.replace_if(self.site, current, None))
        self.assertFalse(self.store.replace_if(self.site, current, {"run": 11}))
        self.assertEqual(self.store.get(self.site), {"run": 10})
        self.assertTrue(self.store.replace_if(self.site, {"run": 10}, None))
        self.assertFalse(self.store.replace_if(self.site, {"run": 10}, current))
        self.assertIsNone(self.store.get(self.site))

    def test_uncommitted_work_is_invisible_and_busy_writes_raise(self):
        self.store.put(self.site, {"run": 1})
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("DELETE FROM retry_jobs")
            self.assertEqual(self.store.get(self.site), {"run": 1})
            with self.assertRaises(sqlite3.OperationalError):
                self.store.put(self.other, {"run": 2})
        self.assertEqual(self.store.load(), {str(self.site): {"run": 1}})

    def test_io_and_database_errors_are_visible(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b"Corrupt database")
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.load()
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.put(self.site, {"run": 1})
        with self.assertRaises(OSError):
            Store(self.path / "child.sqlite").claim(self.site)
        self.assertEqual(self.path.read_bytes(), b"Corrupt database")

    def test_invalid_json_does_not_replace_a_job(self):
        self.store.put(self.site, {"run": 1})
        with self.assertRaises(TypeError):
            self.store.replace_if(self.site, {"run": 1}, {"bad": object()})
        self.assertEqual(self.store.get(self.site), {"run": 1})

    @staticmethod
    def stop_child(child):
        if child.is_alive():
            child.terminate()
            child.join(timeout=5)
        child.close()

    def test_separate_instances_can_write_but_only_one_probe_wins(self):
        ctx = multiprocessing.get_context("spawn")
        start = ctx.Barrier(2)
        self.store.put(self.site, {"run": 0})
        sites = [self.path.parent / "first", self.path.parent / "second"]
        workers = [ctx.Process(target=_race, args=(self.path, self.site, site, start)) for site in sites]
        for worker in workers:
            worker.start()
            self.addCleanup(self.stop_child, worker)
        for worker in workers:
            worker.join(timeout=25)
            self.assertEqual(worker.exitcode, 0)
        winner = self.store.get(self.site)["winner"]
        self.assertIn(winner, {site.name for site in sites})
        for site in sites:
            self.assertEqual(self.store.get(site), {"won": site.name == winner})

    def test_claim_excludes_same_site_and_recovers_after_crash(self):
        claim = self.store.claim(self.site)
        self.assertIsNotNone(claim)
        self.addCleanup(claim.release)
        self.assertIsNone(Store(self.path).claim(self.site))
        ctx = multiprocessing.get_context("spawn")
        worker = ctx.Process(target=_crash_with_lock, args=(self.path, self.site, self.other))
        worker.start()
        self.addCleanup(self.stop_child, worker)
        worker.join(timeout=15)
        self.assertEqual(worker.exitcode, 23)
        recovered = self.store.claim(self.other)
        self.assertIsNotNone(recovered)
        recovered.release()
        self.assertIsNone(self.store.claim(self.site))
        claim.release()
        next_claim = self.store.claim(self.site)
        self.assertIsNotNone(next_claim)
        next_claim.release()
