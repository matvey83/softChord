"""Tests for per-song history in version 2 songbooks (softchord_versions.py).

Every songbook here is a synthetic SQLite file created in a temp directory.
No repository .songbook is opened.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import uuid as uuid_module

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtCore, QtWidgets

# Keep app settings out of the user's home directory.
QtCore.QSettings.setPath(
    QtCore.QSettings.Format.IniFormat,
    QtCore.QSettings.Scope.UserScope,
    tempfile.mkdtemp(prefix="softchord-versions-qsettings-"))

import softchord_versions as versions
from softchord_store import SongbookStore, create_schema, enable_foreign_keys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tables(conn):
    return sorted(row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"))


def file_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


class StoreCase(unittest.TestCase):

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="softchord-versions-")
        self.path = os.path.join(self.td, "synthetic.songbook")
        conn = SongbookStore.create_file(self.path)
        conn.close()
        self.store = self.open_store(self.path)
        self.store.history_device = "device-a"
        self.clock = 1_800_000_000

    def tearDown(self):
        try:
            self.store.connection.close()
        except sqlite3.Error:
            pass
        shutil.rmtree(self.td, ignore_errors=True)

    def open_store(self, path):
        conn = sqlite3.connect(path)
        enable_foreign_keys(conn)
        store = SongbookStore(conn)
        store.path = path
        return store

    @property
    def conn(self):
        return self.store.connection

    def add_song(self, song_id=0, title="Title", text="Hello world",
                 chords=((0, "C"), (6, "G")), number=1, subtitle="Sub"):
        uuid = self.store.insert_song(song_id, number, title, subtitle, text)
        for character_num, chord in chords:
            self.store.insert_chord(song_id, character_num, chord)
        self.store.commit()
        return uuid

    def save(self, song_id, title=None, subtitle=None, text=None, number=None,
             chords=None):
        """Overwrite a song the way the editor saves it, and commit."""
        row = self.conn.execute(
            "SELECT number, title, subtitle, text FROM songs WHERE id=?",
            (song_id,)).fetchone()
        self.store.update_song(
            song_id,
            row[0] if number is None else number,
            row[1] if title is None else title,
            row[2] if subtitle is None else subtitle,
            row[3] if text is None else text)
        if chords is not None:
            for position in self.store.chord_positions(song_id):
                self.store.delete_chord(song_id, position)
            for character_num, chord in chords:
                self.store.insert_chord(song_id, character_num, chord)
        self.store.commit()

    def history(self, song_uuid):
        return self.store.list_song_versions(song_uuid)

    def rows(self):
        if "song_versions" not in tables(self.conn):
            return []
        return list(self.conn.execute(
            "SELECT song_uuid, saved_at, source, kind, device, label, title "
            "FROM song_versions ORDER BY id"))

    def set_saved_at(self, version_uuid, saved_at):
        self.conn.execute(
            "UPDATE song_versions SET saved_at=? WHERE version_uuid=?",
            (saved_at, version_uuid))
        self.conn.commit()


class TestSchemaAndLazyCreation(StoreCase):

    def test_new_songbook_has_no_history_tables(self):
        self.assertEqual(tables(self.conn),
                         ["deleted_songs", "meta", "song_chord_link", "songs"])

    def test_open_and_reads_create_nothing_and_leave_bytes_unchanged(self):
        uuid = self.add_song()
        self.store.connection.close()
        before = file_bytes(self.path)
        for uri in (self.path, "file:%s?mode=ro" % self.path):
            conn = sqlite3.connect(uri, uri=uri.startswith("file:"))
            store = SongbookStore(conn)
            store.load_song(0)
            self.assertEqual(store.list_song_versions(uuid), [])
            self.assertEqual(store.list_deleted_song_versions(), [])
            self.assertEqual(versions.list_deleted_versions(conn), [])
            self.assertIsNone(versions.get_version(conn, "missing"))
            self.assertFalse(store.set_song_version_label("missing", "x"))
            self.assertFalse(store.delete_song_version("missing"))
            conn.close()
            self.assertEqual(file_bytes(self.path), before)
            self.assertFalse(os.path.exists(self.path + "-journal"))

    def test_first_history_write_creates_table_and_keeps_version_2(self):
        uuid = self.add_song()
        self.save(0, title="Changed")
        names = tables(self.conn)
        self.assertIn("song_versions", names)
        self.assertNotIn("deleted_versions", names)
        self.assertEqual(
            self.conn.execute("PRAGMA user_version").fetchone()[0], 2)
        self.assertEqual(self.conn.execute(
            "SELECT value FROM meta WHERE key='format_version'").fetchone()[0],
            "2")
        index = [row[0] for row in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='song_versions'")]
        self.assertIn("idx_song_versions_song", index)
        columns = [row[1] for row in self.conn.execute(
            "PRAGMA table_info(song_versions)")]
        self.assertEqual(columns, [
            "id", "version_uuid", "song_uuid", "saved_at", "source", "kind",
            "device", "label", "number", "title", "subtitle", "text",
            "chords_json"])
        self.assertEqual(
            list(self.conn.execute("PRAGMA foreign_key_list(song_versions)")),
            [])
        self.assertEqual(len(self.history(uuid)), 1)

    def test_history_survives_delete_and_undo_delete(self):
        uuid = self.add_song()
        self.save(0, title="Second")
        self.store.delete_song(0)
        self.store.commit()
        kinds = [v.kind for v in self.history(uuid)]
        self.assertEqual(sorted(kinds), ["delete", "overwrite"])
        # Undo delete: same uuid back, tombstone gone, history kept.
        self.store.insert_song(0, 1, "Second", "Sub", "Hello world", uuid)
        for character_num, chord in ((0, "C"), (6, "G")):
            self.store.insert_chord(0, character_num, chord)
        self.store.commit()
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM deleted_songs").fetchone()[0], 0)
        self.assertEqual(sorted(v.kind for v in self.history(uuid)),
                         ["delete", "overwrite"])
        self.assertEqual(
            list(self.conn.execute("PRAGMA foreign_key_check")), [])

    def test_song_versions_has_no_foreign_key_in_sql(self):
        self.assertNotIn("REFERENCES", versions.SONG_VERSIONS_TABLE_SQL)


class TestSnapshots(StoreCase):

    def test_previous_state_is_snapshotted(self):
        uuid = self.add_song(title="One", text="First text")
        self.save(0, title="Two", text="Second text")
        [version] = self.history(uuid)
        self.assertEqual(version.title, "One")
        self.assertEqual(version.subtitle, "Sub")
        self.assertEqual(version.text, "First text")
        self.assertEqual(version.chords, [(0, "C"), (6, "G")])
        self.assertEqual(version.number, 1)
        self.assertEqual(version.kind, "overwrite")
        self.assertEqual(version.source, "desktop")
        self.assertEqual(version.device, "device-a")
        self.assertIsNone(version.label)
        parsed = uuid_module.UUID(version.version_uuid)
        self.assertEqual(parsed.version, 4)
        self.assertEqual(version.version_uuid, version.version_uuid.lower())
        stored_updated = self.conn.execute(
            "SELECT updated_at FROM songs WHERE id=0").fetchone()[0]
        self.assertLessEqual(abs(version.saved_at - stored_updated), 2)

    def test_noop_save_makes_no_snapshot_and_no_table(self):
        uuid = self.add_song()
        self.save(0)
        self.save(0, chords=[(6, "G"), (0, "C")])
        self.assertEqual(self.history(uuid), [])
        self.assertNotIn("song_versions", tables(self.conn))

    def test_rolled_back_change_makes_no_snapshot(self):
        uuid = self.add_song()
        self.store.update_song(0, 1, "Changed", "Sub", "Hello world")
        self.conn.rollback()
        self.save(0)
        self.assertEqual(self.history(uuid), [])
        self.assertNotIn("song_versions", tables(self.conn))

    def test_renumber_only_makes_no_snapshot(self):
        uuid = self.add_song()
        self.store.update_song_number(0, 7)
        self.store.commit()
        self.save(0, number=9)
        self.assertEqual(self.history(uuid), [])
        self.assertNotIn("song_versions", tables(self.conn))
        # A save that changes the number and the title snapshots the old state.
        self.save(0, number=10, title="Renamed")
        [version] = self.history(uuid)
        self.assertEqual(version.number, 9)
        self.assertEqual(version.title, "Title")

    def test_chord_only_change_snapshots(self):
        uuid = self.add_song()
        self.save(0, chords=[(0, "D"), (6, "G")])
        [version] = self.history(uuid)
        self.assertEqual(version.chords, [(0, "C"), (6, "G")])

    def test_delete_snapshots_with_kind_delete(self):
        uuid = self.add_song(title="Gone")
        self.store.delete_song(0)
        self.store.commit()
        [version] = self.history(uuid)
        self.assertEqual(version.kind, "delete")
        self.assertEqual(version.title, "Gone")
        self.assertEqual(version.chords, [(0, "C"), (6, "G")])

    def test_new_song_and_its_chords_have_no_history(self):
        uuid = self.add_song()
        self.assertEqual(self.history(uuid), [])
        self.assertNotIn("song_versions", tables(self.conn))

    def test_utf8_round_trip_keeps_spaces_and_line_ends(self):
        text = "Привет  мир   \n日本語の歌\n🙂 emoji line  \n\nконец\n"
        text = text.replace("\\n", "\n")
        chords = [(0, "Сm7"), (7, "日本語"), (12, "🙂/B")]
        uuid = self.add_song(title="Песня 🎵", subtitle="Подзаг 日本",
                             text=text, chords=list(reversed(chords)))
        self.save(0, text="changed")
        [version] = self.history(uuid)
        self.assertEqual(version.text, text)
        self.assertTrue(version.text.endswith("конец\n"))
        self.assertIn("мир   \n", version.text)
        self.assertEqual(version.title, "Песня 🎵")
        self.assertEqual(version.subtitle, "Подзаг 日本")
        self.assertEqual(version.chords, chords)
        self.assertIn("日本語", version.chords_json)
        self.assertIn("🙂", version.chords_json)
        self.assertNotIn("\\u", version.chords_json)

    def test_chords_json_is_sorted_compact_and_read_in_order(self):
        uuid = self.add_song(chords=[(9, "B"), (0, "A"), (4, "С")])
        self.save(0, title="Next")
        [version] = self.history(uuid)
        self.assertEqual(
            version.chords_json,
            '[{"character_num":0,"chord":"A"},{"character_num":4,"chord":"С"},'
            '{"character_num":9,"chord":"B"}]')

    def test_bad_source_or_kind_is_rejected(self):
        state = {"uuid": "u", "number": 1, "title": "", "subtitle": "",
                 "text": "", "chords": []}
        with self.assertRaises(ValueError):
            versions.insert_version(self.conn, state, "phone", "overwrite",
                                    None)
        with self.assertRaises(ValueError):
            versions.insert_version(self.conn, state, "desktop", "edit", None)
        self.conn.rollback()


class TestCoalescing(StoreCase):

    def snapshot_at(self, uuid, saved_at, source="desktop", kind="overwrite",
                    device="device-a", label=None):
        state = versions.read_song_state(self.conn, song_id=0)
        vu = versions.insert_version(self.conn, state, source, kind, device,
                                     saved_at=saved_at, label=label,
                                     coalesce=False)
        self.conn.commit()
        return vu

    def overwrite_now(self, title, now):
        state = versions.read_song_state(self.conn, song_id=0)
        state = dict(state, title=title)
        result = versions.insert_version(
            self.conn, state, "desktop", "overwrite",
            self.store.history_device, saved_at=now)
        self.conn.commit()
        return result

    def test_window_keeps_oldest_and_is_anchored_at_its_saved_at(self):
        uuid = self.add_song()
        first = self.snapshot_at(uuid, 1000)
        self.assertIsNone(self.overwrite_now("later 1", 1300))
        self.assertIsNone(self.overwrite_now("later 2", 1599))
        rows = self.history(uuid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].version_uuid, first)
        self.assertEqual(rows[0].saved_at, 1000)
        self.assertEqual(rows[0].title, "Title")
        # 600 s after the window start a new row begins a new window.
        self.assertIsNotNone(self.overwrite_now("later 3", 1600))
        self.assertEqual([v.saved_at for v in self.history(uuid)],
                         [1600, 1000])
        self.assertIsNone(self.overwrite_now("later 4", 2199))
        self.assertIsNotNone(self.overwrite_now("later 5", 2200))
        self.assertEqual([v.saved_at for v in self.history(uuid)],
                         [2200, 1600, 1000])

    def test_store_saves_coalesce_within_ten_minutes(self):
        uuid = self.add_song()
        self.save(0, title="B")
        self.save(0, title="C")
        self.save(0, title="D")
        rows = self.history(uuid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].title, "Title")

    def test_not_coalesced_across_devices_or_null_mismatch(self):
        uuid = self.add_song()
        self.snapshot_at(uuid, 1000, device="device-a")
        self.store.history_device = "device-b"
        self.assertIsNotNone(self.overwrite_now("b", 1010))
        self.store.history_device = None
        self.assertIsNotNone(self.overwrite_now("none", 1020))
        # A NULL device is unknown, so it never coalesces, not even with NULL.
        self.assertIsNotNone(self.overwrite_now("none again", 1030))
        self.assertEqual(len(self.history(uuid)), 4)

    def test_not_coalesced_after_restore_delete_conflict_or_label(self):
        for kwargs in ({"source": "restore"}, {"kind": "delete"},
                       {"kind": "conflict"}, {"label": "keep"}):
            with self.subTest(**kwargs):
                self.conn.execute("DELETE FROM songs")
                if "song_versions" in tables(self.conn):
                    self.conn.execute("DELETE FROM song_versions")
                self.conn.commit()
                uuid = self.store.insert_song(0, 1, "Title", "", "x")
                self.conn.commit()
                self.snapshot_at(uuid, 1000)
                self.snapshot_at(uuid, 1010, **kwargs)
                self.assertIsNotNone(self.overwrite_now("after", 1020))
                self.assertEqual(len(self.history(uuid)), 3)

    def test_no_auto_pruning(self):
        uuid = self.add_song()
        for i in range(120):
            self.snapshot_at(uuid, 1000 + 700 * i)
        self.assertEqual(len(self.history(uuid)), 120)

    def test_clock_moved_backwards_does_not_coalesce(self):
        uuid = self.add_song()
        self.snapshot_at(uuid, 5000)
        self.assertIsNotNone(self.overwrite_now("earlier clock", 4999))
        self.assertIsNotNone(self.overwrite_now("much earlier", 1000))
        self.assertEqual(len(self.history(uuid)), 3)
        # Same second still coalesces.
        self.conn.execute("DELETE FROM song_versions")
        self.conn.commit()
        self.snapshot_at(uuid, 5000)
        self.assertIsNone(self.overwrite_now("same second", 5000))

    def test_history_order_newest_first_with_id_tiebreak(self):
        uuid = self.add_song()
        a = self.snapshot_at(uuid, 1000)
        b = self.snapshot_at(uuid, 1000)
        c = self.snapshot_at(uuid, 2000)
        self.assertEqual([v.version_uuid for v in self.history(uuid)],
                         [c, b, a])


class TestRestoreAndLabels(StoreCase):

    def make_history(self):
        uuid = self.add_song(title="One", text="Text one",
                             chords=[(0, "C")], number=1)
        self.save(0, title="Two", text="Text two", chords=[(0, "D")])
        # Move the first snapshot out of the coalescing window.
        first = self.history(uuid)[0]
        self.set_saved_at(first.version_uuid, first.saved_at - 5000)
        self.save(0, title="Three", text="Text three", chords=[(0, "E")],
                  number=1)
        self.store.update_song_number(0, 42)
        self.store.commit()
        return uuid

    def test_restore_as_current(self):
        uuid = self.make_history()
        oldest = self.history(uuid)[-1]
        self.assertEqual(oldest.title, "One")
        before_updated = self.conn.execute(
            "SELECT updated_at FROM songs WHERE id=0").fetchone()[0]
        now = before_updated + 100
        self.store.restore_song_version(oldest.version_uuid, now=now)
        # Not committed yet: rollback undoes snapshot and restore together.
        self.conn.rollback()
        self.assertEqual(self.conn.execute(
            "SELECT title FROM songs WHERE id=0").fetchone()[0], "Three")
        count = len(self.history(uuid))
        self.store.restore_song_version(oldest.version_uuid, now=now)
        self.store.commit()
        row = self.conn.execute(
            "SELECT number, title, subtitle, text, updated_at FROM songs "
            "WHERE id=0").fetchone()
        self.assertEqual(row, (42, "One", "Sub", "Text one", now))
        chords = list(self.conn.execute(
            "SELECT character_num, chord FROM song_chord_link WHERE song_id=0"))
        self.assertEqual(chords, [(0, "C")])
        history = self.history(uuid)
        self.assertEqual(len(history), count + 1)
        self.assertEqual(history[0].source, "restore")
        self.assertEqual(history[0].title, "Three")
        self.assertEqual(history[0].chords, [(0, "E")])
        self.assertEqual(history[0].number, 42)
        # An edit right after the restore is not coalesced into the restore.
        self.save(0, title="Four")
        history = self.history(uuid)
        # The test restored with a clock 100 s ahead, so compare by content.
        self.assertIn("One", [v.title for v in history if v.source == "desktop"])
        newer = [v for v in history if v.title == "One" and v.source == "desktop"
                 and v.saved_at != history[-1].saved_at]
        self.assertEqual(len(newer), 1)

    def test_restore_missing_song_or_version_raises(self):
        uuid = self.make_history()
        target = self.history(uuid)[-1]
        with self.assertRaises(LookupError):
            self.store.restore_song_version("no-such-version")
        self.store.delete_song(0)
        self.store.commit()
        with self.assertRaises(LookupError):
            self.store.restore_song_version(target.version_uuid)
        self.conn.rollback()

    def test_restore_as_copy(self):
        uuid = self.make_history()
        oldest = self.history(uuid)[-1]
        self.add_song(song_id=5, title="Other")
        count = len(self.history(uuid))
        song_id, new_uuid = self.store.restore_song_version_as_copy(
            oldest.version_uuid)
        self.store.commit()
        self.assertEqual(song_id, 6)
        self.assertNotEqual(new_uuid, uuid)
        self.assertEqual([r[0] for r in self.store.list_song_rows()], [0, 5, 6])
        row = self.conn.execute(
            "SELECT uuid, number, title, text FROM songs WHERE id=6").fetchone()
        self.assertEqual(row, (new_uuid, 1, "One", "Text one"))
        self.assertEqual(list(self.conn.execute(
            "SELECT character_num, chord FROM song_chord_link WHERE song_id=6")),
            [(0, "C")])
        self.assertEqual(self.history(new_uuid), [])
        self.assertEqual(len(self.history(uuid)), count)

    def test_labels(self):
        uuid = self.make_history()
        target = self.history(uuid)[0]
        self.assertTrue(self.store.set_song_version_label(
            target.version_uuid, "before chorus"))
        self.store.commit()
        self.assertEqual(self.history(uuid)[0].label, "before chorus")
        self.assertFalse(self.store.set_song_version_label("missing", "x"))
        self.assertTrue(self.store.set_song_version_label(
            target.version_uuid, ""))
        self.store.commit()
        self.assertIsNone(self.history(uuid)[0].label)

    def test_delete_version_writes_tombstone_atomically(self):
        uuid = self.make_history()
        target = self.history(uuid)[-1]
        self.assertFalse(self.store.delete_song_version("missing"))
        self.assertNotIn("deleted_versions", tables(self.conn))
        self.assertTrue(self.store.delete_song_version(target.version_uuid))
        self.conn.rollback()
        self.assertIsNotNone(versions.get_version(
            self.conn, target.version_uuid))
        self.assertTrue(self.store.delete_song_version(target.version_uuid))
        self.store.commit()
        self.assertIsNone(versions.get_version(self.conn, target.version_uuid))
        tombstones = versions.list_deleted_versions(self.conn)
        self.assertEqual([t[0] for t in tombstones], [target.version_uuid])
        self.assertEqual(
            self.conn.execute("PRAGMA user_version").fetchone()[0], 2)

    def test_deleted_songs_list(self):
        a = self.add_song(song_id=0, title="A")
        b = self.add_song(song_id=1, title="B")
        self.store.delete_song(0)
        self.store.commit()
        self.store.delete_song(1)
        self.store.commit()
        # Bring A back: it is no longer deleted.
        self.store.insert_song(0, 1, "A", "Sub", "Hello world", a)
        self.store.commit()
        # Delete A again: listed once, with the newest delete.
        self.store.delete_song(0)
        self.store.commit()
        self.store.insert_song(0, 1, "A", "Sub", "Hello world", a)
        self.store.commit()
        deleted = self.store.list_deleted_song_versions()
        self.assertEqual([v.song_uuid for v in deleted], [b])
        self.assertEqual(deleted[0].kind, "delete")
        self.store.delete_song(0)
        self.store.commit()
        deleted = self.store.list_deleted_song_versions()
        self.assertEqual(sorted(v.song_uuid for v in deleted), sorted([a, b]))
        self.assertEqual(len(deleted), 2)


@unittest.skipIf(sys.platform == "win32",
                 "an open songbook cannot be replaced on Windows")
class TestReplacedFileRetry(StoreCase):
    """M1: the DBMOVED retry inside _execute keeps the pending history."""

    def open_store(self, path):
        store = SongbookStore()
        store.path = path
        store._connect = self.connect
        store.connection = self.connect(path)
        return store

    @staticmethod
    def connect(path):
        conn = sqlite3.connect(path)
        enable_foreign_keys(conn)
        return conn

    def replace_file(self):
        replaced = self.path + ".replaced"
        os.rename(self.path, replaced)
        shutil.copy(replaced, self.path)
        self.replaced = replaced

    def test_update_retry_keeps_overwrite_history(self):
        uuid = self.add_song(title="Before")
        self.replace_file()
        self.store.update_song(0, 1, "After", "Sub", "Hello world")
        self.store.commit()
        self.assertEqual(os.path.abspath(self.store.path),
                         os.path.abspath(self.path))
        self.assertEqual(self.conn.execute(
            "SELECT title FROM songs WHERE id=0").fetchone()[0], "After")
        rows = self.history(uuid)
        self.assertEqual([(v.kind, v.title) for v in rows],
                         [("overwrite", "Before")])
        os.remove(self.replaced)

    def test_chord_retry_keeps_overwrite_history(self):
        uuid = self.add_song()
        self.replace_file()
        self.store.update_chord(0, 0, "D")
        self.store.commit()
        rows = self.history(uuid)
        self.assertEqual([(v.kind, v.chords) for v in rows],
                         [("overwrite", [(0, "C"), (6, "G")])])
        os.remove(self.replaced)

    def test_delete_retry_keeps_delete_history(self):
        uuid = self.add_song(title="Gone")
        self.replace_file()
        self.store.delete_song(0)
        self.store.commit()
        rows = self.history(uuid)
        self.assertEqual([(v.kind, v.title) for v in rows],
                         [("delete", "Gone")])
        self.assertEqual([v.song_uuid for v in
                          self.store.list_deleted_song_versions()], [uuid])
        os.remove(self.replaced)


class TestRollbackAndReuse(StoreCase):

    def kinds(self, uuid):
        return sorted((v.kind, v.title) for v in self.history(uuid))

    def test_delete_rollback_then_renumber_writes_no_delete_row(self):
        uuid = self.add_song()
        self.store.delete_song(0)
        self.store.rollback()
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM songs WHERE id=0").fetchone()[0], 1)
        self.store.update_song_number(0, 7)
        self.store.commit()
        self.assertEqual(self.history(uuid), [])
        self.assertNotIn("song_versions", tables(self.conn))

    def test_raw_rollback_then_renumber_writes_no_delete_row(self):
        # Even if a caller rolls back on the connection itself, a delete row
        # is written only for a song that is really gone.
        uuid = self.add_song()
        self.store.delete_song(0)
        self.conn.rollback()
        self.store.update_song_number(0, 7)
        self.store.commit()
        self.assertEqual(self.history(uuid), [])

    def test_session_rollback_clears_history_notes(self):
        uuid = self.add_song()
        self.store.delete_song(0)
        self.store.rollback()
        self.assertEqual(self.store._history_deleted, {})
        self.store.update_song(0, 1, "Changed", "Sub", "Hello world")
        self.store.commit()
        self.assertEqual(self.kinds(uuid), [("overwrite", "Title")])

    def test_changed_deleted_and_id_reused_in_one_transaction(self):
        uuid = self.add_song(song_id=0, title="Old")
        self.store.update_song(0, 1, "Old edited", "Sub", "Hello world")
        self.store.delete_song(0)
        new_uuid = self.store.insert_song(0, 2, "New song", "", "New text")
        self.store.commit()
        self.assertEqual(self.kinds(uuid),
                         [("delete", "Old edited"), ("overwrite", "Old")])
        self.assertEqual(self.history(new_uuid), [])
        self.assertEqual(self.conn.execute(
            "SELECT title FROM songs WHERE id=0").fetchone()[0], "New song")

    def test_deleted_and_id_reused_in_one_transaction(self):
        uuid = self.add_song(song_id=0, title="Old")
        self.store.delete_song(0)
        new_uuid = self.store.insert_song(0, 2, "New song", "", "New text")
        self.store.update_song(0, 2, "New edited", "", "New text")
        self.store.commit()
        self.assertEqual(self.kinds(uuid), [("delete", "Old")])
        self.assertEqual(self.history(new_uuid), [])


class TestDeviceId(unittest.TestCase):

    def test_device_id_is_random_and_stable_in_settings(self):
        settings = QtCore.QSettings(
            QtCore.QSettings.Format.IniFormat,
            QtCore.QSettings.Scope.UserScope, "softChord", "softChord")
        settings.remove(versions.DEVICE_SETTINGS_KEY)
        first = versions.install_device_id(settings)
        self.assertEqual(uuid_module.UUID(first).version, 4)
        self.assertEqual(versions.install_device_id(settings), first)
        again = QtCore.QSettings(
            QtCore.QSettings.Format.IniFormat,
            QtCore.QSettings.Scope.UserScope, "softChord", "softChord")
        self.assertEqual(again.value(versions.DEVICE_SETTINGS_KEY), first)


class TestDesktopFlows(unittest.TestCase):
    """Save, transpose, delete, Save As, append and import through the app."""

    @classmethod
    def setUpClass(cls):
        import test_song
        cls.test_song = test_song
        cls.qapp = QtWidgets.QApplication.instance() or \
            QtWidgets.QApplication(sys.argv)
        cls.app = test_song.test_app()

    def setUp(self):
        self.td = self.test_song.open_empty_temp_songbook(self.app)
        self.path = self.app.current_songbook_filename

    def tearDown(self):
        self.app.closeSongbook()
        shutil.rmtree(self.td, ignore_errors=True)

    @property
    def conn(self):
        return self.app.store.connection

    def versions_of(self, uuid):
        return self.app.store.list_song_versions(uuid)

    def all_versions(self):
        if "song_versions" not in tables(self.conn):
            return []
        return list(self.conn.execute(
            "SELECT song_uuid, kind, source FROM song_versions"))

    def select(self, song_id):
        model = self.app.songs_model
        for row in range(model.rowCount()):
            if model.songs[row].id == song_id:
                proxy = self.app.songs_proxy_model.mapFromSource(
                    model.index(row, 0))
                self.app.ui.songs_view.selectRow(proxy.row())
                return
        raise AssertionError("song %s not listed" % song_id)

    def uuid_of(self, song_id):
        return self.conn.execute("SELECT uuid FROM songs WHERE id=?",
                                 (song_id,)).fetchone()[0]

    def test_unsaved_draft_then_save_and_transpose(self):
        self.test_song.insert_and_select_song(self.app, with_chord=True)
        uuid = self.uuid_of(0)
        song = self.app.current_song
        self.app.transposeUp()
        # The draft is not saved, so nothing is written and no history exists.
        self.assertEqual(self.all_versions(), [])
        self.assertTrue(self.app.saveEdit())
        rows = self.versions_of(uuid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].chords, [(0, "C")])
        self.assertEqual(rows[0].kind, "overwrite")
        self.assertEqual(rows[0].source, "desktop")
        self.assertTrue(rows[0].device)
        stored = self.conn.execute(
            "SELECT chord FROM song_chord_link WHERE song_id=0").fetchone()[0]
        self.assertNotEqual(stored, "C")
        # Save again with nothing changed: no new row.
        self.assertTrue(self.app.saveEdit())
        self.assertEqual(len(self.versions_of(uuid)), 1)

    def test_delete_and_undo_delete_through_app(self):
        from softchord_song import DeleteSongsCommand
        self.test_song.insert_and_select_song(self.app, with_chord=True)
        uuid = self.uuid_of(0)
        command = DeleteSongsCommand(self.app, [0])
        command.redo()
        rows = self.versions_of(uuid)
        self.assertEqual([v.kind for v in rows], ["delete"])
        self.assertEqual(rows[0].chords, [(0, "C")])
        command.undo()
        self.assertEqual(self.uuid_of(0), uuid)
        self.assertEqual([v.kind for v in self.versions_of(uuid)], ["delete"])

    def test_renumber_through_app_makes_no_history(self):
        self.test_song.insert_and_select_song(self.app, with_chord=True)
        self.conn.execute("UPDATE songs SET number=5 WHERE id=0")
        self.conn.commit()
        self.app.songs_model.updateFromDatabase()
        original_question = self.app.question
        self.app.question = lambda *a, **k: True
        try:
            self.app.renumberAllSongs()
        finally:
            self.app.question = original_question
        self.assertEqual(self.conn.execute(
            "SELECT number FROM songs WHERE id=0").fetchone()[0], 1)
        self.assertEqual(self.all_versions(), [])
        self.assertNotIn("song_versions", tables(self.conn))

    def test_save_as_is_byte_for_byte(self):
        self.test_song.insert_and_select_song(self.app, with_chord=True)
        self.app.transposeUp()
        self.assertTrue(self.app.saveEdit())
        self.assertEqual(len(self.all_versions()), 1)
        self.app.store.commit()
        dest = os.path.join(tempfile.mkdtemp(
            prefix="softchord-versions-"), "copy.songbook")
        original_get_save = QtWidgets.QFileDialog.getSaveFileName
        QtWidgets.QFileDialog.getSaveFileName = staticmethod(
            lambda *a, **k: (dest, ""))
        source_bytes = None
        try:
            self.app.closeSongbook()
            source_bytes = file_bytes(self.path)
            self.app.setCurrentSongbook(self.path)
            self.app.saveSongbook()
        finally:
            QtWidgets.QFileDialog.getSaveFileName = original_get_save
        self.assertTrue(os.path.exists(dest), "Save As did not write")
        self.assertEqual(file_bytes(dest), source_bytes)
        shutil.rmtree(os.path.dirname(dest), ignore_errors=True)

    def test_append_and_import_mint_songs_without_history(self):
        self.test_song.insert_and_select_song(self.app, with_chord=True)
        self.app.transposeUp()
        self.assertTrue(self.app.saveEdit())
        before = self.all_versions()
        self.assertEqual(len(before), 1)
        source_dir = tempfile.mkdtemp(prefix="softchord-versions-")
        source_path = os.path.join(source_dir, "source.songbook")
        conn = SongbookStore.create_file(source_path)
        conn.execute(
            "INSERT INTO songs (id, uuid, number, title, text, updated_at) "
            "VALUES (0, '11111111-1111-4111-8111-111111111111', 1, 'A', "
            "'Hello', 1)")
        conn.execute(
            "INSERT INTO song_chord_link (song_id, character_num, chord) "
            "VALUES (0, 0, 'C')")
        # The source has history of its own; append must not copy it.
        conn.execute(versions.SONG_VERSIONS_TABLE_SQL)
        conn.execute(
            "INSERT INTO song_versions (version_uuid, song_uuid, saved_at, "
            "source) VALUES ('22222222-2222-4222-8222-222222222222', "
            "'11111111-1111-4111-8111-111111111111', 1, 'desktop')")
        conn.commit()
        conn.close()
        source_before = file_bytes(source_path)
        self.app.appendSongbookFile(source_path)
        self.assertEqual(file_bytes(source_path), source_before)
        self.app.importSongFromText("Imported\nSome lyrics")
        cp = os.path.join(source_dir, "song.chordpro")
        with open(cp, "w", encoding="utf-8") as fh:
            fh.write("{title: CP}\n[G]Chord pro line\n")
        self.app.importFromChordPro(cp)
        uuids = [r[0] for r in self.conn.execute("SELECT uuid FROM songs")]
        self.assertGreaterEqual(len(uuids), 4)
        self.assertNotIn("11111111-1111-4111-8111-111111111111", uuids)
        self.assertEqual(self.all_versions(), before)
        shutil.rmtree(source_dir, ignore_errors=True)


class TestToolsAndUpgrade(StoreCase):

    def test_schema_check_accepts_history_tables(self):
        import softchord_songbook_upgrade as upgrade
        uuid = self.add_song()
        self.save(0, title="Changed")
        self.store.delete_song_version(self.history(uuid)[0].version_uuid)
        self.store.commit()
        self.assertIn("deleted_versions", tables(self.conn))
        self.assertTrue(upgrade.schema_is_current(self.conn))


if __name__ == "__main__":
    program = unittest.main(verbosity=2, exit=False)
    sys.stdout.flush()
    os._exit(0 if program.result.wasSuccessful() else 1)
