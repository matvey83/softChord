"""Songbook files and song import/export."""

import os
import re
import shutil
import sqlite3
import traceback

from PyQt6 import QtCore, QtWidgets

from softchord_chords import (
    ChordFields,
    convert_chord_from_string,
    replace_russian_characeters,
    spelled_chord_strings,
)
from softchord_song import Song
from softchord_store import (
    SONGS_TABLE_SQL,
    SONG_CHORD_LINK_TABLE_SQL,
    SongbookStore,
    enable_foreign_keys,
)
# TODO(remove-v1-compat): old songbook files are converted when opened.
import softchord_v1_compat
from softchord_menus import update_window_title

# File extensions that can be used for the ChordPro file format:
chordpro_extensions = [".pro", ".chopro", ".chordpro", ".cpm"]

SQLITE_HEADER = b"SQLite format 3\x00"


def _normalize_local_path(path):
    """Turn a file: URL from macOS/Qt into a filesystem path."""
    if not path:
        return path
    path = str(path)
    if path.startswith("file:"):
        local = QtCore.QUrl(path).toLocalFile()
        if local:
            return local
    return path


def normalize_line_endings(text):
    r"""Return text with \r\n, \r\r\n, and lone \r line ends turned into \n.

    A run of \r before \n is one line end (Windows v1.1 text/ChordPro
    exports, and re-exports of songs that still have a stored \r, write
    \r\r\n). Exports and copies write \r\n, and old Mac files use a lone
    \r. Songs are stored with \n only, so importing an exported file and
    exporting it again gives the same bytes (no \r\r\n).
    """
    return re.sub(r"\r*\n|\r", "\n", text)


def read_import_text_file(filename):
    """Read a lyrics/ChordPro file as Unicode.

    Prefer UTF-8 (with optional BOM). Fall back to common 8-bit encodings so
    files saved on Windows in a local code page still import. Latin-1 is last
    because it never fails.
    """
    with open(filename, "rb") as fh:
        raw = fh.read()
    for encoding in ("utf-8-sig", "cp1250", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def connect_existing_songbook(filename):
    """Open an existing songbook. Never create a new/empty database."""
    filename = os.path.abspath(_normalize_local_path(filename))
    if not os.path.isfile(filename):
        raise FileNotFoundError("Songbook file not found:\n%s" % filename)
    if os.path.getsize(filename) == 0:
        raise ValueError(
            "This file is empty and is not a valid songbook:\n%s" % filename)

    with open(filename, "rb") as fh:
        header = fh.read(16)
    if header != SQLITE_HEADER:
        raise ValueError(
            "This file is not a valid SoftChord songbook:\n%s" % filename)

    conn = sqlite3.connect(filename)
    try:
        tables = [
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")
        ]
    except Exception:
        conn.close()
        raise
    if "songs" not in tables:
        conn.close()
        raise ValueError(
            "This file is not a valid SoftChord songbook (missing songs table):\n%s"
            % filename)
    enable_foreign_keys(conn)
    return conn


def _chord_tokens(line):
    """Words on a chord line, with glued chord names split apart.

    Returns (text, start, end) with end inclusive. Text has look-alike
    Cyrillic letters normalized the same way as chord parsing.
    """
    words = []
    current_word = ""
    current_word_start = None
    for i, char in enumerate(line):
        if not current_word:
            if char.isspace():
                continue
            current_word = char
            current_word_start = i
        elif not char.isspace():
            current_word += char
        else:
            words.append((current_word, current_word_start, i - 1))
            current_word = ""
            current_word_start = None
    if current_word:
        words.append((current_word, current_word_start, len(line) - 1))

    notes = ['A', 'B', 'C', 'D', 'E', 'F', 'G']
    tokens = []
    for word, word_start, word_end in words:
        word = replace_russian_characeters(word)
        num_notes = 0
        for char in word:
            if char in notes:
                num_notes += 1
            elif char == '/':
                num_notes -= 1
        if num_notes <= 1:
            tokens.append((word, word_start, word_end))
            continue
        # "AmC" and similar were typed without a separating space.
        chord_starts = [word_start]
        char_pos = word_start
        for char in word[1:]:
            char_pos += 1
            if char in notes:
                chord_starts.append(char_pos)
        for i, chord_start in enumerate(chord_starts):
            try:
                chord_end = chord_starts[i + 1] - 1
            except IndexError:
                chord_end = word_end
            chord_text = word[chord_start - word_start:chord_end - word_start +
                              1]
            tokens.append((chord_text, chord_start, chord_end))
    return tokens


def _classify_chord_line(line, convert_chord):
    """Return (is_chord_line, entries, warnings).

    entries are (text, start, end, converted_chord) for tokens that parse
    as chords. A line is a chord line when more tokens are chords than not.
    """
    num_chords = 0
    num_non_chords = 0
    entries = []
    warnings = []
    for word, start, end in _chord_tokens(line):
        if word == '/':
            num_chords += 1
            continue
        try:
            converted = convert_chord(word)
        except ValueError as err:
            warnings.append('  WARNING: %s; chord: "%s"' % (err, word))
            num_non_chords += 1
        else:
            num_chords += 1
            entries.append((word, start, end, converted))
    return (num_chords > num_non_chords), entries, warnings


def _median(values):
    values = sorted(values)
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    return (values[mid - 1] + values[mid]) / 2.0


def text_is_proportionally_spaced(pairs, metrics):
    """Whether chord lines were aligned visually in a proportional font.

    Monospaced sheets use about one column per lyric character, so the
    chord line is not much longer than the lyric. Proportionally spaced
    sheets insert extra spaces (spaces are narrower than letters) and the
    two lines end up a similar width in the lyrics font.
    pairs are (chord_line, lyric_line).
    """
    length_ratios = []
    width_ratios = []
    for chord_line, lyric_line in pairs:
        chord = chord_line.rstrip()
        lyric = lyric_line.rstrip()
        if not chord or not lyric:
            continue
        lyric_width = metrics.horizontalAdvance(lyric)
        if lyric_width <= 0:
            continue
        length_ratios.append(len(chord) / float(len(lyric)))
        width_ratios.append(metrics.horizontalAdvance(chord) / lyric_width)
    if not length_ratios:
        return False
    return (_median(length_ratios) > 1.2 and
            0.8 <= _median(width_ratios) <= 1.2)


def _char_x_center(text, index, metrics):
    left = metrics.horizontalAdvance(text[:index])
    right = metrics.horizontalAdvance(text[:index + 1])
    return (left + right) / 2.0


def _nearest_nonspace(text, index):
    indices = [i for i, char in enumerate(text) if not char.isspace()]
    if not indices:
        return None
    if index < 0:
        index = 0
    elif index >= len(text):
        index = len(text) - 1
    # Equal distance prefers the character to the right.
    return min(indices, key=lambda i: (abs(i - index), 0 if i >= index else 1))


def _next_free_nonspace(text, index, used):
    indices = [
        i for i, char in enumerate(text)
        if not char.isspace() and i not in used
    ]
    right = [i for i in indices if i > index]
    if right:
        return min(right)
    left = [i for i in indices if i < index]
    if left:
        return max(left)
    return None


def assign_chord_anchors(chord_line, lyric_line, tokens, metrics,
                         proportional):
    """Map chord tokens onto lyric character indexes.

    tokens are (start, end, payload) with end inclusive. In a proportional
    sheet the anchor is the visual center of the chord name. In a monospaced
    sheet it is the first letter. Indexes always fall on a non-space
    character, and two chords never share one. The lyric is not extended.
    """
    nonspace = [i for i, char in enumerate(lyric_line) if not char.isspace()]
    if not nonspace:
        return []
    if proportional:
        centers = [
            _char_x_center(lyric_line, i, metrics) for i in range(len(lyric_line))
        ]
    used = set()
    placed = []
    for start, end, payload in tokens:
        if proportional:
            left = metrics.horizontalAdvance(chord_line[:start])
            right = metrics.horizontalAdvance(chord_line[:end + 1])
            center = (left + right) / 2.0
            index = min(nonspace, key=lambda i: (abs(centers[i] - center), -i))
        else:
            index = _nearest_nonspace(lyric_line, start)
        if index in used:
            index = _next_free_nonspace(lyric_line, index, used)
        if index is None:
            continue
        used.add(index)
        placed.append((index, payload))
    return placed


def parse_chord_over_lyrics(lines, convert_chord, metrics):
    """Pair chord lines with the lyric line under them and place the chords.

    Returns (song_lines, proportional). song_lines items are
    (lyric_text, {character_index: converted_chord}). Lyric text is the
    source line, without spaces added to make room for a chord.
    """
    pending_line = None
    pending_entries = None
    raw_pairs = []
    for line in lines:
        is_chord, entries, warnings = _classify_chord_line(line, convert_chord)
        if is_chord:
            for warning in warnings:
                print(warning)
            pending_line = line
            pending_entries = entries
        else:
            if pending_entries:
                raw_pairs.append((pending_line, line.rstrip(), pending_entries))
            else:
                raw_pairs.append((None, line, []))
            pending_line = None
            pending_entries = None

    # A chord line at the end of the file has no lyrics under it.
    # Keep it as its own line so the chords are not dropped.
    if pending_entries:
        raw_pairs.append(
            (pending_line, pending_line.rstrip(), pending_entries))
    elif pending_line is not None:
        raw_pairs.append((None, pending_line, []))

    proportional = text_is_proportionally_spaced(
        [(chord_line, lyric) for chord_line, lyric, entries in raw_pairs
         if entries], metrics)

    song_lines = []
    for chord_line, lyric, entries in raw_pairs:
        if not entries:
            song_lines.append((lyric, {}))
            continue
        tokens = [(start, end, converted)
                  for _text, start, end, converted in entries]
        placed = assign_chord_anchors(chord_line, lyric, tokens, metrics,
                                      proportional)
        song_lines.append((lyric, {index: chord for index, chord in placed}))
    return song_lines, proportional


class SongbookIO:
    """Mixin: songbook open/save and song import/export."""

    def exportToText(self, text_file=None):
        """
        Exports the selected song (one) to a TEXT file.
        """

        self._flushCurrentSong()

        self.setWaitCursor(
        )  # For some reason, without this line, the selection is not updated yet when running softchord_test.py
        try:
            if not self.getSelectedSongIds():
                self.error("No songs are selected")
                return
            elif len(self.getSelectedSongIds()) > 1:
                self.error("More than one song is selected.")
                return
        finally:
            self.restoreCursor()

        if not text_file:
            suggested_path = os.path.join(QtCore.QDir.home().path(),
                                          self.current_song.title + ".txt")

            text_file, _ = QtWidgets.QFileDialog.getSaveFileName(
                self.win,
                "Save text file as:",
                suggested_path,
                "Text format (*.txt)",
            )
        if text_file:
            self.setWaitCursor()
            try:
                with open(text_file, 'w', encoding='utf-8-sig', newline='') as fh:
                    for song_id in self.getSelectedSongIds():
                        # NOTE for now there will always be only one song exported.
                        song = self._songForOutput(song_id)
                        song_text = song.getAsText()
                        fh.write(song_text)
            finally:
                self.restoreCursor()

    def exportToChordPro(self, filename=None):
        """
        Exports the selected song (one) to a ChordPro format.
        """

        self._flushCurrentSong()

        self.setWaitCursor(
        )  # For some reason, without this line, the selection is not updated yet when running softchord_test.py
        try:
            if not self.getSelectedSongIds():
                self.error("No songs are selected")
                return
            elif len(self.getSelectedSongIds()) > 1:
                self.error("More than one song is selected.")
                return
        finally:
            self.restoreCursor()

        if not filename:
            suggested_path = os.path.join(QtCore.QDir.home().path(),
                                          self.current_song.title + ".chordpro")

            filename, _ = QtWidgets.QFileDialog.getSaveFileName(
                self.win,
                "Save text file as:",
                suggested_path,
                "ChordPro format (*.chordpro)",
            )
        if filename:
            self.setWaitCursor()
            try:
                with open(filename, 'w', encoding='utf-8-sig', newline='') as fh:
                    for song_id in self.getSelectedSongIds():
                        # NOTE for now there will always be only one song exported.
                        song = self._songForOutput(song_id)

                        song_text = song.getAsChordProText()

                        # Fix the line endings that that they work on all OSes, including Windows NotePad:
                        song_text = song_text.replace('\n', '\r\n')

                        fh.write(song_text)
            finally:
                self.restoreCursor()

    def importFromChordPro(self, filename=None):
        """
        Lets the user select a ChordPro file to import.
        """
        if not self.confirmLeaveEdit():
            return
        if not filename:
            filter_string = "ChordPro format (%s)" % ' '.join(
                ['*' + ext for ext in chordpro_extensions])
            chordpro_files, _ = QtWidgets.QFileDialog.getOpenFileNames(
                self.win,
                "Select a ChordPro file to import",
                QtCore.QDir.home().path(),  # initial dir
                filter_string,
            )
        else:
            chordpro_files = [filename]

        song_ids = []
        if chordpro_files:
            self.setWaitCursor()
            try:
                for filename in chordpro_files:
                    try:
                        file_text = read_import_text_file(filename)
                        song_ids.append(self.importSongFromChordProText(file_text))
                    except Exception:
                        self.error("Error importing %s:\n\n%s" %
                                   (filename, traceback.format_exc()))
                        break
            finally:
                self.restoreCursor()
        self._rememberImportedSongs(song_ids)

    def pasteAsNewSong(self):
        """
        Paste text from clipboard as a new song.
        """
        if not self.confirmLeaveEdit():
            return

        if self.current_songbook_filename == None:
            self.warning("Please open/create a song book first")
            return

        self.setWaitCursor()
        text = self.clipboard.text()
        try:
            song_id = self.importSongFromText(text)
        except sqlite3.OperationalError as err:
            self.restoreCursor()
            if "readonly" in str(err).lower():
                self.error(
                    "Cannot paste as a new song because this songbook is read-only.\n\n"
                    "Use File → Save Songbook As... to save a writable copy, then paste again."
                )
            else:
                self.error("Error parsing the text:\n\n%s " %
                           traceback.format_exc())
        except Exception as err:
            self.restoreCursor()
            self.error("Error parsing the text:\n\n%s " %
                       traceback.format_exc())
        else:
            self.restoreCursor()
            self._rememberImportedSongs([song_id])

    def browseForTextFile(self):
        """
        Lets the user select a text file to import.
        """
        if not self.confirmLeaveEdit():
            return
        text_files, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self.win,
            "Select a text file to import",
            QtCore.QDir.home().path(),  # initial dir
            "Text format (*.txt *.text)",  ###### *.textClipping)", # *.textClipping is used on MacOSX
        )
        if text_files:
            self.importTextFiles(text_files)

    def importTextFiles(self, text_files):
        if not self.confirmLeaveEdit():
            return
        song_ids = []
        self.setWaitCursor()
        try:
            for filename in text_files:
                song_title = os.path.splitext(os.path.basename(filename))[0]
                try:
                    text = read_import_text_file(filename)
                    song_ids.append(self.importSongFromText(text, song_title))
                except Exception:
                    self.error("Error importing %s:\n\n%s" %
                               (filename, traceback.format_exc()))
                    break
        finally:
            self.restoreCursor()
        self._rememberImportedSongs(song_ids)

    def importSongFromText(self, input_text, song_title=None):
        """
        Adds the song specified with the given text to the database.
        input_text should contain all lines, decoded, in Unicode.

        If the title is not specified, then the first line of the lyrics
        becomes the title.

        Will raise an exception if an error in the text was found.
        """

        # Store \n only: a \r kept here would be written out as \r\r\n.
        song_text = normalize_line_endings(input_text).split('\n')
        # Remove the 2 last empty lines:
        ends_with_line_end = song_text[-1] == ""
        if ends_with_line_end:
            song_text.pop(-1)

        # Attempt to derive the song number from the title:
        song_num = -1
        try:
            song_num = int(song_title)
        except:
            pass

        song_lines, _proportional = parse_chord_over_lyrics(
            song_text, self.convertChordFromString, self.lyrics_font_metrics)

        # If the title is not specified, set it to the first line of lyrics:
        if song_title == None and song_lines:
            # Also remove leading and trailing spaces:
            song_title = song_lines[0][0].strip()
            # Strip "1." (if present):
            for find_str in [
                    "1", "Припев", "Пр.", "Chorus", "Куплет", ".", ":", ")"
            ]:
                if song_title.startswith(find_str):
                    song_title = song_title[len(find_str):].strip()
            # Remove any trailing punctuation marks:
            if song_title and song_title[-1] in [",", ".", ";", ":"
                                                ]:  # NOTE: question mark is ok
                song_title = song_title[:-1]
            if not song_title:
                # In case all of the title got stripped
                song_title = "Unknown"

        if not song_title:
            song_title = "Unknown"

        # Make a global-reference text and chords dict:
        global_song_text = ""
        global_song_chords = {}  # key: position in the global_song_text
        line_start_char_num = 0
        for lyrics, chords_dict in song_lines:
            global_song_text += lyrics + '\n'
            for line_char_num, chord in chords_dict.items():
                song_char_num = line_char_num + line_start_char_num
                global_song_chords[song_char_num] = chord

            line_start_char_num += len(lyrics) + 1  # 1 for the EOL character
        # The last line ends with \n only when the file's did, so a file
        # exported without one (every export) imports and exports again
        # byte for byte, and a file with one comes back with it.
        if not ends_with_line_end:
            global_song_text = global_song_text[:-1]

        return self._importSongFromLyricsAndChords(song_num, song_title, "",
                                                   global_song_text,
                                                   global_song_chords)

    def _importSong(self, song_num, song_title, song_subtitle, song_text):
        """
        Import the given song (except chords).
        Returns the ID assigned to the new song.
        NOTE: curs.commit() MUST be called afterwards.
        """

        song_id = self.store.next_song_id()
        self.store.insert_song(song_id, song_num, song_title, song_subtitle,
                               song_text)
        return song_id

    def _importChord(self, song_id, song_char_num, chord, chord_id=None):
        """
        Import the given chord string to the database.
        Returns the ID assigned to the new chord entry (if ID was not given).
        NOTE: curs.commit() MUST be called afterwards.
        """

        if chord_id == None:
            chord_id = self.store.next_chord_id()

        self.store.insert_chord(song_id, song_char_num, chord, chord_id)
        return chord_id

    def _importSongFromLyricsAndChords(self,
                                       song_num=-1,
                                       song_title="",
                                       song_subtitle="",
                                       song_text="",
                                       song_chords=None):
        """
        Import the given song to the database.
        song_chords (optional) should be a dict: key=song_char_num, values: (marker, note_id, type_id, bass_id, in_parentheses)
        Chords are written spelled by the song's key (sharps or flats).
        """

        song_id = self._importSong(song_num, song_title, song_subtitle,
                                   song_text)

        # Add song's chords (if any):
        chord_id = None  # So that _importChord() assigned a new ID to the new chord
        if song_chords:
            positions = list(song_chords.keys())
            fields = [
                ChordFields(song_char_num, note_id, type_id, bass_id,
                            marker or "", int(in_parentheses))
                for song_char_num, (marker, note_id, type_id, bass_id,
                                    in_parentheses) in song_chords.items()
            ]
            for song_char_num, chord_text in zip(
                    positions, spelled_chord_strings(fields)):
                chord_id = self._importChord(song_id, song_char_num,
                                             chord_text, chord_id)
                chord_id += 1  # Increment the ID for the next chord.

        self.store.commit()

        # Update the song table from database:
        self.songs_model.updateFromDatabase()

        # FIXME #index = self.songs_proxy_model.mapToSource(index)
        self.ui.songs_view.selectRow(self.songs_model.rowCount() - 1)
        return song_id

    def importSongFromChordProText(self, song_text):

        song_title = ""
        song_num = -1  # NULL
        song_subtitle = ""

        tmp_warnings = []
        song_lines = []

        lines = normalize_line_endings(song_text).split('\n')
        # A file that ends with a line end has no last line after it (the
        # same as importSongFromText).
        ends_with_line_end = lines[-1] == ""
        if ends_with_line_end:
            lines.pop(-1)
        for line in lines:
            line = line.rstrip()  # Remove the EOL character(s)

            if line.startswith('#'):
                # Comment
                continue

            if line.startswith('{') and line.endswith('}'):
                custom_string = line[1:-1]
                if custom_string.startswith('title:'):
                    song_title = custom_string[6:]
                    continue
                elif custom_string.startswith('t:'):
                    song_title = custom_string[2:]
                    continue
                if (custom_string.startswith('subtitle:')
                        or custom_string.startswith('st:')):
                    # If the subtitle is a number, treat it as a song number:
                    tmp_subtitle = custom_string.split(':', 1)[1]
                    try:
                        song_num = int(tmp_subtitle)
                    except:
                        song_subtitle = tmp_subtitle
                    continue

                tmp_warnings.append('WARNING: line ignored: "%s"' % line)
                continue

            line_lyrics = ""
            line_chords = []
            curr_chord = None
            curr_adjusted_char_num = 0

            for line_char_num, char in enumerate(line):
                if char == '[':
                    curr_chord = ""
                    continue

                if curr_chord != None:
                    if char == ']':
                        line_chords.append((curr_adjusted_char_num, curr_chord))
                        curr_chord = None
                    else:
                        curr_chord += char
                    continue

                line_lyrics += char
                curr_adjusted_char_num += 1

            chords_dict = {}
            for char_num, chord_text in line_chords:
                try:
                    converted_chord = self.convertChordFromString(chord_text)
                except ValueError as err:
                    tmp_warnings.append('WARNING: %s CHORD "%s"' %
                                        (str(err), chord_text))
                else:
                    chords_dict[char_num] = converted_chord

            # rstrip took the spaces a chord past the last letter sat on
            # (softchord_text.chord_room): give the line its spaces back, so
            # the chord is on a space of its line, not on the line break.
            if chords_dict:
                line_lyrics = line_lyrics.ljust(max(chords_dict) + 1)

            song_lines.append((line_lyrics, chords_dict))

        for warning_str in tmp_warnings:
            print('  ', warning_str)

        # Combine all lines together:
        global_song_text = ""
        global_song_chords = {}  # key: position in the global_song_text
        line_start_char_num = 0
        for lyrics, chords_dict in song_lines:
            global_song_text += lyrics + '\n'
            for line_char_num, chord in chords_dict.items():
                song_char_num = line_char_num + line_start_char_num
                global_song_chords[song_char_num] = chord

            line_start_char_num += len(lyrics) + 1  # 1 for the EOL character
        # The last line ends with \n only when the file's did, so a file
        # exported without one (every export) imports and exports again
        # byte for byte, and a file with one comes back with it.
        if not ends_with_line_end:
            global_song_text = global_song_text[:-1]

        # Attempt to derive the song number from the title:
        # (if it wasn't already set from the subtitle)
        if song_num == -1:
            try:
                song_num = int(song_title)
            except:
                pass

        return self._importSongFromLyricsAndChords(
            song_num, song_title, song_subtitle, global_song_text,
            global_song_chords)

    def convertChordFromString(self, chord_str):
        """
        Strictly convert a chord string to (marker, note_id, chord_type_id,
        bass_note_id, in_parentheses). Raises ValueError for text that is not
        a chord with a known type. Imports use this to tell chords from words.
        """
        return convert_chord_from_string(chord_str)

    def setCurrentSongbook(self, filename, conn=None):
        # Opening from the Finder comes here directly.
        if not self.confirmLeaveEdit():
            if conn is not None:
                conn.close()
            return False
        opened = None
        original_path = None
        if filename is not None:
            filename = _normalize_local_path(filename)
            if conn is None:
                # TODO(remove-v1-compat): an old file is converted here. When
                # it cannot be converted in place, a converted temporary copy
                # is opened and original_path is the untouched original.
                opened = softchord_v1_compat.open_songbook(
                    filename, connect_existing_songbook)
                conn = opened.conn
                original_path = (opened.original_path
                                 if opened.temp_copy else None)
                filename = opened.path
        else:
            conn = None

        self.ui.songs_view.selectionModel().clearSelection()
        # Send the current song to database:
        self.setCurrentSong(None)

        # Nothing to undo; new database
        self.clearUndoStack()

        previous_curs = self.store.connection
        self.store.use(conn)
        self.store.path = filename
        self.store._connect = connect_existing_songbook if filename else None
        self.current_songbook_filename = filename
        # Set when the open file is a converted copy of an old-format original
        # that could not be changed. Save Songbook As keeps the work.
        self.songbook_original_path = original_path
        update_window_title(
            self.win,
            filename,
            original_path=original_path,
            read_only=bool(opened is not None and opened.read_only),
        )

        self.songs_model.updateFromDatabase()
        self.updateStates()
        if previous_curs is not None and previous_curs is not self.store.connection:
            try:
                previous_curs.close()
            except Exception:
                pass
        # A different file gets its own explanation if it cannot be modified.
        self._readonly_songbook_reported = False
        if opened is not None and opened.message:
            self.info(opened.message)

    def appendSongbookFile(self, filename):
        """
        Append the given songbook to the currently open songbook.
        """
        if not self.confirmLeaveEdit():
            return

        self.setWaitCursor()
        try:
            # This step can't be undoed:
            self.clearUndoStack()

            self.ui.songs_view.selectionModel().clearSelection()

            # TODO(remove-v1-compat): an old file is read through a converted
            # temporary copy. The source file itself is never changed.
            curs2, source_cleanup = softchord_v1_compat.open_for_reading(
                filename, connect_existing_songbook)

            chord_id = None  # So that _importChord() assigned a new ID to the new chord

            for (_src_song_id, song_num, song_title, song_subtitle,
                 song_text), source_chords in SongbookStore.read_songs(curs2):
                dest_song_id = self._importSong(song_num, song_title,
                                                song_subtitle, song_text)

                for song_char_num, chord_text in source_chords:
                    chord_id = self._importChord(dest_song_id, song_char_num,
                                                 chord_text, chord_id)
                    chord_id += 1  # Increment the ID for the next chord.

            self.store.commit()

            self.songs_model.updateFromDatabase()
            self.updateStates()
        finally:
            self.restoreCursor()
            try:
                curs2.close()
            except Exception:
                pass
            source_cleanup()

    def newSongbook(self):
        if not self.confirmLeaveEdit():
            return
        songbook_file, _ = QtWidgets.QFileDialog.getSaveFileName(
            self.win,
            "Save songbook as:",
            QtCore.QDir.home().path(),  # initial dir
            "Songbook format (*.songbook)",
        )
        if songbook_file:
            # Overwrite a previous songbook (if any):
            if os.path.isfile(songbook_file):
                os.remove(songbook_file)

            # Open an empty database once, then reuse that connection.
            conn = SongbookStore.create_file(songbook_file)
            self.setCurrentSongbook(songbook_file, conn=conn)

    def openSongbook(self):
        if not self.confirmLeaveEdit():
            return
        initial_dir = QtCore.QDir.home().path()
        songbook_file, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.win,
            "Select a songbook to open",
            initial_dir,
            "Songbook format (*.songbook)",
        )
        if songbook_file:
            self.setCurrentSongbook(songbook_file)

    def closeSongbook(self):
        if not self.confirmLeaveEdit():
            return
        if self.current_song:
            # Send the current song to the database:
            self.setCurrentSong(None)
        self.setCurrentSongbook(None)

    def saveSongbook(self):
        if not self.confirmLeaveEdit():
            return

        if self.current_song:
            # Send the current song to the database:
            self.setCurrentSong(None)

        if self.current_songbook_filename == None:
            suggested_path = os.path.join(QtCore.QDir.home().path(),
                                          "My Songbook.songbook")
        else:
            suggested_path = self.current_songbook_filename

        new_songbook_file = None
        while True:
            new_songbook_file, _ = QtWidgets.QFileDialog.getSaveFileName(
                self.win,
                "Save songbook as:",
                suggested_path,
                "Songbook format (*.songbook)",
            )
            if not new_songbook_file:
                break
            if os.path.abspath(new_songbook_file) == os.path.abspath(
                    self.current_songbook_filename):
                self.warning(
                    "Please select a new location for the new songbook")
            else:
                break

        if new_songbook_file:
            # User did not cancel

            try:
                shutil.copyfile(self.current_songbook_filename,
                                new_songbook_file)
            except Exception as err:
                self.error(
                    "Could not save the songbook to a new location.\n\nException: %s"
                    % err)
                return

            self.setCurrentSongbook(new_songbook_file)

    def appendSongbookSelected(self):
        """
        Append a user-selected songbook to the currently opened songbook.
        """
        if not self.confirmLeaveEdit():
            return

        songbook_file, _ = QtWidgets.QFileDialog.getOpenFileName(
            self.win,
            "Select a songbook to append",
            QtCore.QDir.home().path(),  # initial dir
            "Songbook format (*.songbook)",
        )
        if songbook_file:
            self.appendSongbookFile(songbook_file)

