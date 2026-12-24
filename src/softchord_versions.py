"""Per-song history inside a version 2 songbook: song_versions and deleted_versions.

The tables are optional and are created lazily, on the first history write.
Opening a songbook, even read-only, never creates them. PRAGMA user_version
stays 2 and meta.format_version stays '2'. See docs/songbook_format.md.
"""

import json

from softchord_store import new_uuid, utc_now

SONG_VERSIONS_TABLE = "song_versions"
DELETED_VERSIONS_TABLE = "deleted_versions"
SONG_VERSIONS_INDEX = "idx_song_versions_song"

SONG_VERSIONS_TABLE_SQL = """CREATE TABLE IF NOT EXISTS song_versions (
    id INTEGER PRIMARY KEY,
    version_uuid TEXT NOT NULL UNIQUE,
    song_uuid TEXT NOT NULL,
    saved_at INTEGER NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'overwrite',
    device TEXT,
    label TEXT,
    number INTEGER,
    title TEXT NOT NULL DEFAULT '',
    subtitle TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    chords_json TEXT NOT NULL DEFAULT '[]'
)"""
SONG_VERSIONS_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_song_versions_song "
    "ON song_versions(song_uuid, saved_at, id)")
DELETED_VERSIONS_TABLE_SQL = """CREATE TABLE IF NOT EXISTS deleted_versions (
    version_uuid TEXT PRIMARY KEY,
    deleted_at INTEGER NOT NULL
)"""

VERSION_SOURCES = frozenset(
    {"desktop", "ios", "web", "import", "restore", "sync"})
VERSION_KINDS = frozenset({"overwrite", "delete", "conflict"})

# Same-device overwrite snapshots closer than this to the start of the
# current window are not stored; the window keeps its oldest state.
COALESCE_WINDOW_SECONDS = 600

DEVICE_SETTINGS_KEY = "history/deviceId"

VERSION_COLUMNS = (
    "id", "version_uuid", "song_uuid", "saved_at", "source", "kind", "device",
    "label", "number", "title", "subtitle", "text", "chords_json")


class SongVersion:
    """One song_versions row. chords is a list of (character_num, chord)."""

    def __init__(self, row):
        values = dict(zip(VERSION_COLUMNS, row))
        self.id = values["id"]
        self.version_uuid = values["version_uuid"]
        self.song_uuid = values["song_uuid"]
        self.saved_at = values["saved_at"]
        self.source = values["source"]
        self.kind = values["kind"]
        self.device = values["device"]
        self.label = values["label"]
        self.number = values["number"]
        self.title = values["title"]
        self.subtitle = values["subtitle"]
        self.text = values["text"]
        self.chords_json = values["chords_json"]
        self.chords = chords_from_json(values["chords_json"])


def chords_to_json(chords):
    """[{"character_num": int, "chord": str}] sorted by character_num, compact,
    non-ASCII kept as UTF-8."""
    items = sorted(
        ({"character_num": int(character_num), "chord": chord}
         for character_num, chord in chords),
        key=lambda item: item["character_num"])
    return json.dumps(items, separators=(",", ":"), ensure_ascii=False)


def chords_from_json(text):
    """The (character_num, chord) pairs of a chords_json value, sorted."""
    items = json.loads(text or "[]")
    pairs = [(int(item["character_num"]), item["chord"]) for item in items]
    return sorted(pairs, key=lambda pair: pair[0])


def check_source(source):
    if source not in VERSION_SOURCES:
        raise ValueError("Unknown version source: %r" % (source,))
    return source


def check_kind(kind):
    if kind not in VERSION_KINDS:
        raise ValueError("Unknown version kind: %r" % (kind,))
    return kind


def install_device_id(settings=None):
    """The random per-install id kept in the app settings (not in the
    songbook, not the host name). Created on first use."""
    if settings is None:
        from softchord_auth import default_account_settings
        settings = default_account_settings()
    value = settings.value(DEVICE_SETTINGS_KEY, "", type=str)
    if value:
        return value
    value = new_uuid()
    settings.setValue(DEVICE_SETTINGS_KEY, value)
    settings.sync()
    return value


def table_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,)).fetchone() is not None


def ensure_song_versions(conn):
    conn.execute(SONG_VERSIONS_TABLE_SQL)
    conn.execute(SONG_VERSIONS_INDEX_SQL)


def ensure_deleted_versions(conn):
    conn.execute(DELETED_VERSIONS_TABLE_SQL)


def read_song_state(conn, song_id=None, song_uuid=None):
    """The stored song as a dict, or None when it does not exist.

    Chords come from song_chord_link, ordered by character_num.
    """
    if song_id is not None:
        row = conn.execute(
            "SELECT id, uuid, number, title, subtitle, text FROM songs "
            "WHERE id=?", (song_id,)).fetchone()
    else:
        row = conn.execute(
            "SELECT id, uuid, number, title, subtitle, text FROM songs "
            "WHERE uuid=?", (song_uuid,)).fetchone()
    if row is None:
        return None
    chords = [
        (character_num, chord) for character_num, chord in conn.execute(
            "SELECT character_num, chord FROM song_chord_link "
            "WHERE song_id=? ORDER BY character_num, id", (row[0],))]
    return {
        "id": row[0],
        "uuid": row[1],
        "number": row[2],
        "title": row[3] or "",
        "subtitle": row[4] or "",
        "text": row[5] or "",
        "chords": chords,
    }


def same_content(a, b):
    """True when title, subtitle, text and chords match. number is ignored."""
    return (a["title"] == b["title"] and a["subtitle"] == b["subtitle"]
            and a["text"] == b["text"]
            and chords_to_json(a["chords"]) == chords_to_json(b["chords"]))


def _qualifies_as_window(row, device):
    # row: (id, saved_at, source, kind, device, label)
    # A NULL device is unknown, not "the same device": it never coalesces.
    return (row[3] == "overwrite" and row[2] != "restore"
            and row[5] is None and device is not None and row[4] == device)


def insert_version(conn, state, source, kind, device, saved_at=None,
                   label=None, coalesce=True):
    """Add a history row for state, unless it coalesces into the open window.

    Coalescing applies only to unlabeled overwrite rows whose source is not
    'restore'. The newest row of the song decides: it must be a qualifying
    row of the same known device (a NULL device never coalesces), and the
    new row's saved_at must be no earlier than that row's saved_at and less
    than 600 s after it. Then nothing is
    inserted and the window keeps its oldest state. Returns the new
    version_uuid, or None when the row was coalesced away.
    """
    check_source(source)
    check_kind(kind)
    saved_at = utc_now() if saved_at is None else int(saved_at)
    ensure_song_versions(conn)
    if (coalesce and kind == "overwrite" and source != "restore"
            and label is None):
        newest = conn.execute(
            "SELECT id, saved_at, source, kind, device, label "
            "FROM song_versions WHERE song_uuid=? "
            "ORDER BY saved_at DESC, id DESC LIMIT 1",
            (state["uuid"],)).fetchone()
        if (newest is not None and _qualifies_as_window(newest, device)
                and 0 <= saved_at - newest[1] < COALESCE_WINDOW_SECONDS):
            return None
    version_uuid = new_uuid()
    conn.execute(
        "INSERT INTO song_versions (version_uuid, song_uuid, saved_at, "
        "source, kind, device, label, number, title, subtitle, text, "
        "chords_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (version_uuid, state["uuid"], saved_at, source, kind, device, label,
         state["number"], state["title"], state["subtitle"], state["text"],
         chords_to_json(state["chords"])))
    return version_uuid


def list_versions(conn, song_uuid):
    """History of one song, newest first (saved_at DESC, id DESC)."""
    if not table_exists(conn, SONG_VERSIONS_TABLE):
        return []
    rows = conn.execute(
        "SELECT %s FROM song_versions WHERE song_uuid=? "
        "ORDER BY saved_at DESC, id DESC" % ", ".join(VERSION_COLUMNS),
        (song_uuid,)).fetchall()
    return [SongVersion(row) for row in rows]


def get_version(conn, version_uuid):
    if not table_exists(conn, SONG_VERSIONS_TABLE):
        return None
    row = conn.execute(
        "SELECT %s FROM song_versions WHERE version_uuid=?"
        % ", ".join(VERSION_COLUMNS), (version_uuid,)).fetchone()
    return None if row is None else SongVersion(row)


def list_deleted_song_versions(conn):
    """The newest kind='delete' row of every song that is not in songs now,
    newest first. A song that was restored (undo delete) is left out, and a
    song deleted several times is listed once."""
    if not table_exists(conn, SONG_VERSIONS_TABLE):
        return []
    rows = conn.execute(
        "SELECT %s FROM song_versions WHERE kind='delete' "
        "AND song_uuid NOT IN (SELECT uuid FROM songs) "
        "ORDER BY saved_at DESC, id DESC" % ", ".join(VERSION_COLUMNS)
    ).fetchall()
    seen = set()
    result = []
    for row in rows:
        version = SongVersion(row)
        if version.song_uuid in seen:
            continue
        seen.add(version.song_uuid)
        result.append(version)
    return result


def set_version_label(conn, version_uuid, label):
    """Set a version's label. None or '' clears it (stored as NULL).
    Returns False when the version does not exist."""
    if not table_exists(conn, SONG_VERSIONS_TABLE):
        return False
    if label is not None:
        label = str(label)
        if label == "":
            label = None
    cursor = conn.execute(
        "UPDATE song_versions SET label=? WHERE version_uuid=?",
        (label, version_uuid))
    return cursor.rowcount > 0


def delete_version(conn, version_uuid, deleted_at=None):
    """Remove one history row and record its tombstone, atomically.
    Returns False (and writes nothing) when the version does not exist."""
    if not table_exists(conn, SONG_VERSIONS_TABLE):
        return False
    if conn.execute("SELECT 1 FROM song_versions WHERE version_uuid=?",
                    (version_uuid,)).fetchone() is None:
        return False
    ensure_deleted_versions(conn)
    conn.execute("DELETE FROM song_versions WHERE version_uuid=?",
                 (version_uuid,))
    conn.execute(
        "INSERT OR REPLACE INTO deleted_versions (version_uuid, deleted_at) "
        "VALUES (?, ?)",
        (version_uuid, utc_now() if deleted_at is None else int(deleted_at)))
    return True


def list_deleted_versions(conn):
    """(version_uuid, deleted_at) tombstones of deleted history rows."""
    if not table_exists(conn, DELETED_VERSIONS_TABLE):
        return []
    return list(conn.execute(
        "SELECT version_uuid, deleted_at FROM deleted_versions "
        "ORDER BY deleted_at, version_uuid"))


def _write_chords(conn, song_id, chords):
    conn.execute("DELETE FROM song_chord_link WHERE song_id=?", (song_id,))
    for character_num, chord in sorted(chords, key=lambda pair: pair[0]):
        conn.execute(
            "INSERT INTO song_chord_link (song_id, character_num, chord) "
            "VALUES (?, ?, ?)", (song_id, character_num, chord))


def restore_version(conn, version_uuid, device=None, now=None):
    """Make a version the current content of its song, in the caller's
    transaction.

    The current stored state is snapshotted first with source='restore'
    (never coalesced). Then the version's title, subtitle, text and chords
    replace the song's; the current number stays. updated_at is set to now.
    Raises LookupError when the version or its song is missing (a deleted
    song must be brought back with undo delete first). Returns the song id.
    """
    version = get_version(conn, version_uuid)
    if version is None:
        raise LookupError("No such version: %r" % (version_uuid,))
    current = read_song_state(conn, song_uuid=version.song_uuid)
    if current is None:
        raise LookupError(
            "Song %s is not in the songbook; restore it as a copy instead"
            % version.song_uuid)
    now = utc_now() if now is None else int(now)
    insert_version(conn, current, "restore", "overwrite", device,
                   saved_at=now, coalesce=False)
    conn.execute(
        "UPDATE songs SET title=?, subtitle=?, text=?, updated_at=? "
        "WHERE id=?",
        (version.title, version.subtitle, version.text, now, current["id"]))
    _write_chords(conn, current["id"], version.chords)
    return current["id"]


def restore_version_as_copy(conn, version_uuid, song_id):
    """Add a version's content as a new song with id song_id and a new uuid.

    The new song goes at the end of the list (the next id) and keeps the
    version's number. No history is written. Returns (song_id, uuid).
    """
    version = get_version(conn, version_uuid)
    if version is None:
        raise LookupError("No such version: %r" % (version_uuid,))
    uuid = new_uuid()
    conn.execute(
        "INSERT INTO songs (id, uuid, number, title, subtitle, text, "
        "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (song_id, uuid, version.number, version.title, version.subtitle,
         version.text, utc_now()))
    _write_chords(conn, song_id, version.chords)
    return song_id, uuid
