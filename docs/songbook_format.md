# Songbook file format (version 2)

A `.songbook` file is a SQLite database with `PRAGMA user_version = 2`.
`src/songbook.sql` is the schema the editor creates new files from. The
chord string grammar is in [chord_format.md](chord_format.md).

## Tables

```
songs(id INTEGER PRIMARY KEY,
      uuid TEXT NOT NULL UNIQUE,
      number INTEGER,
      title TEXT NOT NULL DEFAULT '',
      subtitle TEXT NOT NULL DEFAULT '',
      text TEXT NOT NULL DEFAULT '',
      updated_at INTEGER NOT NULL)

song_chord_link(id INTEGER PRIMARY KEY,
                song_id INTEGER NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
                character_num INTEGER NOT NULL,
                chord TEXT NOT NULL)
  + INDEX idx_song_chord_link_song_id ON song_chord_link(song_id)

meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)

deleted_songs(uuid TEXT PRIMARY KEY, deleted_at INTEGER NOT NULL)
```

### songs

- `id` is local to the file. It can differ between copies of a song.
- `uuid` identifies the song across files and devices. It is a lowercase
  hyphenated UUID version 4, generated once when the song is created or
  imported, and never changed. Deleting a song and undoing the delete keeps it.
  Appending another songbook to this one gives the appended songs new uuids.
- `number` is the song number shown in the list. It is nullable and not unique.
- `updated_at` is Unix epoch seconds in UTC. It is set when the song is created
  and whenever a save changes the title, subtitle, number, text or chords. A
  save that changes nothing leaves it alone.
- There is no stored key. The key is not part of the format.

### song_chord_link

One row per chord. `character_num` is the position of the lyric character the
chord sits on, `chord` is the chord string. Text that is not a chord is kept
as it is and shown in red, cut to its first 7 characters (see
[chord_format.md](chord_format.md)). Rows are removed with their song
(`ON DELETE CASCADE`). The editor turns on `PRAGMA foreign_keys` and also
deletes the rows itself.

### meta

Key/value rows written when the editor creates a songbook:

| key | value |
| --- | --- |
| `format_version` | `'2'` |
| `songbook_uuid` | a UUID version 4, created once, never changed |
| `name` | the file name without the extension |

Viewers ignore `meta`. Save As keeps `songbook_uuid`.

### deleted_songs

Tombstones for songs deleted in the editor: the song `uuid` and the UTC epoch
seconds of the delete. The tombstone is written in the same transaction as the
delete and removed again if a song with that uuid is inserted (undo). Viewers
ignore the table.

## Song history (optional tables)

The editor can keep earlier states of each song in two optional tables. They
are not part of `src/songbook.sql`: each one is created the first time
something is written to it (`CREATE TABLE IF NOT EXISTS`). A songbook that
has never recorded history does not have them. `PRAGMA user_version` stays 2
and `meta.format_version` stays `'2'`, so older Desktop builds and the
current Web and iOS viewers still open the file and ignore these tables.
Opening a songbook, including read-only, never creates a table or writes.
Readers treat a missing table as empty. History is present only when the
table exists.

An older Desktop build that saves, deletes or appends songs does not add
history rows, so history can have gaps.

```
song_versions(id INTEGER PRIMARY KEY,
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
              chords_json TEXT NOT NULL DEFAULT '[]')
  + INDEX idx_song_versions_song ON song_versions(song_uuid, saved_at, id)

deleted_versions(version_uuid TEXT PRIMARY KEY, deleted_at INTEGER NOT NULL)
```

### song_versions

One row is one earlier state of one song.

- `id` is local to the file and breaks ties: `saved_at` is whole seconds, so
  history is ordered by `saved_at DESC, id DESC`.
- `version_uuid` is a lowercase hyphenated UUID version 4, unique per row. It
  is the dedupe key for sync.
- `song_uuid` is `songs.uuid`. There is no foreign key, so the history of a
  song stays after the song is deleted (`PRAGMA foreign_keys` is on).
- `saved_at` is Unix epoch seconds in UTC, the same clock as `updated_at`. It
  is the time the state was replaced or the song was deleted, not the time
  the state was written.
- `source` is who wrote the row: `desktop`, `ios`, `web`, `import`,
  `restore` or `sync`.
- `kind` is why the state was kept: `overwrite` (a save replaced it),
  `delete` (the song was deleted) or `conflict` (sync kept a losing copy).
- `device` is a random per-install id kept in the app settings
  (`history/deviceId`), not in `meta` and not the host name. It is used only
  for coalescing. It is NULL when the install id cannot be read or saved, or
  when the writer does not set a device. NULL means the device is unknown.
- `label` is an optional user label. NULL means no label. A labeled row is
  never coalesced or pruned.
- `number`, `title`, `subtitle` and `text` are the song's columns as they
  were. `text` is stored exactly, including trailing spaces kept for chords
  and the stored line ends.
- `chords_json` is a JSON array of `{"character_num": int, "chord": str}`,
  sorted by `character_num`, with compact separators (`,` and `:`) and
  non-ASCII characters kept as UTF-8. The values are read from
  `song_chord_link`, never from a UI cursor position. `character_num` counts
  Unicode code points.

When a row is written (desktop editor):

- When a save changes the stored title, subtitle, text or chords, the state
  before the save is stored with `kind = 'overwrite'`, in the same
  transaction and the same commit as the save. A save that changes nothing,
  an unsaved draft, and a change of `number` only (renumbering) store
  nothing. A transpose changes chords, so it is stored like any edit once it
  is saved.
- When a song is deleted, its state is stored with `kind = 'delete'` in the
  same transaction. Undo delete puts the song back with the same uuid and
  keeps the delete row.
- New songs (new song, import of text or ChordPro, append, restore as copy)
  start with no history. Append does not copy history from the source file.
- Save As copies the file byte for byte, history included.

Coalescing (10-minute window):

- A new unlabeled `overwrite` row whose `source` is not `restore` is not
  inserted when the newest history row of that song is an unlabeled
  `overwrite` row with `source` other than `restore`, from the same `device`,
  and the new row's `saved_at` is not earlier than that row's `saved_at` and
  is less than 600 seconds after it. A NULL `device` never coalesces, not
  even with another NULL `device`. The window keeps its
  oldest state; the skipped state is not stored and the window row is not
  changed. At 600 seconds or more a new row starts a new window.
- Nothing is coalesced across different devices, and nothing is coalesced
  into or over a `restore`, `delete`, `conflict` or labeled row. Only the
  newest row of the song is considered, so a row written after a restore,
  delete, conflict or labeled row starts its own window.
- Nothing is pruned automatically; all history is kept.

Restore and history edits:

- Restore as current stores the current state first with `source = 'restore'`
  (never coalesced), then writes the chosen version's title, subtitle, text
  and chords. The current `number` stays, and `updated_at` is set to the
  restore time. All of this is one transaction. It fails when the song is not
  in the songbook (undo the delete first, or restore as a copy).
- Restore as copy adds a new song with a new uuid at the end of the list,
  with the version's number and content, and no history.
- Deleting a version removes its row and adds its `version_uuid` to
  `deleted_versions` in the same transaction. Deleting a version that does
  not exist changes nothing.
- The deleted-songs list shows the newest `kind = 'delete'` row of each song
  that is not in `songs` now, newest first.

### deleted_versions

Tombstones of history rows that were deleted, so sync does not bring them
back. `deleted_at` is Unix epoch seconds in UTC. The table is created on the
first version delete.

### Shared meaning with the sync server

The server's history uses the same column names and meanings: `version_uuid`
(dedupe key), `song_uuid`, `saved_at`, `source`, `kind`, `label`, `number`,
`title`, `subtitle`, `text` and `chords_json` in the form above. `device` is
local. Server conflict snapshots use `kind = 'conflict'`. The writer that
creates a row does the coalescing (the client for local saves, the server for
conflict snapshots); the other side stores the rows it receives as they are.
History is not part of full-songbook sync responses.

## Older files

The editor opens older files and upgrades them (`src/softchord_v1_compat.py`,
`src/softchord_songbook_upgrade.py`). It detects the old layouts by their
schema, not by `user_version`.

- Version 1 (`user_version` 0): separate note, chord type, bass, marker and
  parentheses columns, plus `notes` and `chord_types` tables. Converted
  straight to the schema above. Backup: `<name>.songbook.v1.bak`.
- Early version 2: chord strings, but no `uuid`, `updated_at`, `meta` or
  `deleted_songs`, and `songs` still had `key_note_id`, `key_is_major` and
  `alt_key_note_id`. The upgrade drops the key columns, replaces NULL title,
  subtitle and text with `''`, assigns a uuid to every song, sets `updated_at`
  to the upgrade time, deletes chord rows whose song does not exist, adds the
  foreign key and index, and creates `meta` and `deleted_songs`. Backup:
  `<name>.songbook.pre-uuid.bak`.

Both backups are made with the SQLite backup API before anything changes and
are never overwritten (a numbered name is used instead). If the file cannot be
written, the editor opens an upgraded temporary copy and offers Save As. The
desktop window title for that copy stays
`SoftChord - name (converted copy, not saved)[*]`. A writable songbook is
`SoftChord - name (Local)[*]`. A current file that cannot be written is
`SoftChord - name (Read-only)[*]`. A read-only file that is already current
opens read-only.

To upgrade a file without the editor:
`python3 tools/upgrade_songbook_v2.py FILE --output NEW_FILE`.

The iPhone app and the web viewer read the current schema only and ignore
`meta`, `deleted_songs`, `song_versions` and `deleted_versions`.
