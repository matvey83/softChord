# Known issues

- Desktop: Undo cannot cross a Save. Save drops the draft's undo steps (by design).
- Desktop tests: under pytest, `softchord_test.py` can exit 139 when Qt tears down after the tests have passed. pytest is not a repo dependency. The direct runner is `python softchord_test.py` from `src/` (it reports the test result and exits before that teardown).
- Web. Symptom: the songbook ▾ menu does not move focus into the menu when it opens, has no arrow-key navigation, and Escape closes it without returning focus to the songbook button. Not fixed here.
- Web. Symptom: opening a file whose name is already in My songbooks adds another row with the same name. The check mark shows which copy is open. Not fixed here.
- Web. Symptom: Ctrl or Cmd+K during IME composition on Lyrics can leave `composing` true. Suspected cause: `selectSegment` does not check or clear `composing`, which the old `startEditing` did before it changed mode.
- Web. Symptom: when `showModal` is unavailable, leaving a dirty song offers only discard or cancel, and there is no Save. Suspected cause: `askBeforeLeaving` falls back to `window.confirm`, which has only those two answers, and OK runs the leave callback without saving.
- Web. Symptom: a chord placed past the end of the text in a damaged file is never shown. It used to stay visible until the first edit. Suspected cause: the song is always opened through the normalized draft (`beginDraft` calls `normalizeSong`), so that chord is dropped before the first paint.
- Web. Symptom: the account menu (the signed-in email) does not move focus into the menu when it opens, has no arrow-key navigation, and Escape closes it without returning focus to the email button. Same gap as the songbook menu. Not fixed here.
- Web. Symptom: Sign in says "Not available yet" / "Sign-in is coming in a later update." and does not call an API. `softChord_web/config.js` leaves the origin empty because there is no SoftChord domain yet. When a server exists, that origin has to be this page's own address. Needs that origin. Not fixed here.


- iOS: there is no New, Paste, or Import song UI. `SongEditSegment.forOpen` opens an empty new song on Lyrics and everything else on Chords, and that helper is unit-tested, but the app only opens existing songs, so they always start on Chords.
- iOS: title, number, and notes are not editable, so they cannot dirty the draft the way they do on desktop.
- iOS: the song toolbar wraps onto another row instead of putting overflow items in a "..." menu. `SongShareMenu` can include Chords and Lyrics, but the song page does not present that menu, so the segment can only be changed from the toolbar.
- iOS: on Lyrics, the zoom buttons scale the lyric font, but a pinch does not zoom, and the sheet does not fit-to-width. Those both work on Chords.

- iOS: swipe-back on a dirty draft needs a device check. The nav bar is hidden, which should disable swipe-back, but that has not been verified on a device. If swipe-back still works, a dirty draft is lost silently.
- iOS: every keystroke is its own undo step.
- iOS: `lyricDraftChanged` treats retyping back to a history entry as undo or redo.
- iOS: tapping Lyrics is ignored while a switch waits for the keyboard.
- iOS: `commitEdit` can save `steps:0` and lose the key.
- iOS: Lyrics now zooms with the toolbar buttons, fit-to-width applies on Chords, and Copy and Print use the unsaved draft.
- Login: There is no SoftChord domain or Cloudflare account yet. `server/wrangler.jsonc` uses placeholder D1 id `11111111-1111-4111-8111-111111111111` and rate-limit namespace `1001` for local dev only. The production origin, a real D1 id, and a real rate-limit namespace need the account owner before any deploy.
- Login: The per-IP burst is 10 requests per 60 seconds, because the Workers Rate Limiting binding only allows a 10- or 60-second window. Say if that burst should be different before launch.
- Login: The web session cookie lasts 400 days, and the server session lasts until sign-out. Say if sign-in on the web should expire sooner. There is no server-side session expiry yet.
- Login: The masked address is in the login link query (`hint`), so it can show up in access logs.
- Login: Check what Workers tracing records for `/login` and `verify`, so a trace cannot keep the token or the address.
- Login (Low): The cap key doesn't cover other provider aliases (Yahoo '-', Fastmail subdomains, IDN).
- Login: api-contract.json logout errors omit invalid_request; add it, then re-copy the contract to web, desktop and iOS fixtures.
- Login: The web and desktop mocks don't enforce a {} body.
- Login: BLOCKS a public build. The desktop session token and the pending verifier are stored in QSettings as plain text (on Linux, the Ini file under the `softChord` organization). Move them to the OS keychain/keyring before any public build.
- Login: The desktop app does not register the `softchord://` URL scheme, so the email's Open in SoftChord button does not launch it. Paste the link into the sign-in dialog. Say if the desktop should register that scheme.
- Login: There is no Account Settings field for the API origin. Set `SOFTCHORD_API_ORIGIN` or QSettings `auth/apiOrigin`. Say if Account Settings should edit it.
- Login: Pasting a sign-in link does not check that the link's host is the API origin. The token is sent to the configured origin either way. Say if a link from another host should be rejected.
- Login (iOS): Sign-in is on hold. The shipped header's Sign in shows "not available". `AccountHeader`, `AuthModel` and the other auth types are in the tree but not wired into `ContentView` or `SoftChordApp`. The iOS items below apply once they are wired.
- Login (iOS): `SoftChordAPIOrigin` is empty, so sign-in shows "Sign-in not configured" and does not call the network. The production origin still needs the account owner.
- Login (iOS): The email's https link is pasted into the app. There is no associated domain and no apple-app-site-association file, so that link does not open the app by itself. `softchord://login?token=` does, once the system delivers it. Say if universal links should wait for a domain.
- Login (iOS): `device_label` is the device model (`iPhone` or `iPad`), not the device name. Say if that label should be different.
- Login (iOS): The session token and the pending verifier stay in the Keychain on this device only (not iCloud Keychain) until sign-out. Say if a session should sync to the user's other devices.
- Login (iOS): A new sign-in on this phone replaces the Keychain token and does not revoke the previous server session. Sign Out Everywhere does. Say if a new sign-in should revoke the previous session on this phone.
- Login (iOS): This was not built or run. It needs a Mac with Xcode to compile SoftChordTests, confirm the plist key and `softchord` scheme, and walk through sign-in against the local server.

- Desktop: legacy text import (`read_import_text_file`) tries utf-8-sig, then cp1250, cp1252 and latin-1. cp1250 almost never fails, so a cp1251 (Russian) file imports garbled with no error (`Привет` becomes `Ďđčâĺň`), and some cp1252 accents do too (`niño São` becomes `nińo Săo`). The fallback order is unchanged on purpose. `.songbook` files are SQLite (UTF-8) and are not affected.
- Desktop: Export as Text and Export as ChordPro write UTF-8 with a BOM (`utf-8-sig`), so Windows Notepad reads them as UTF-8. Tools that do not expect a BOM see three extra bytes at the start.
- Desktop: the PDF test checks Cyrillic and accented letters only. Emoji in a PDF are not verified.
- Desktop: QtPdf `getAllText` returns empty on Windows CI for the exported PDFs; the cause is not determined. The two PDF text checks are skipped there (only after checking the PDF loads and has at least one page). If the Windows PDF has no text layer, users cannot search or copy text in PDFs exported on Windows. In CI the PDF's Cyrillic and accented text is verified only on Linux (the macOS job has not run).
- Desktop: in an exported PDF, the Japanese character 日 (U+65E5) is mapped to the Kangxi radical ⽇ (U+2F47) in the PDF's ToUnicode table, so copying or searching the PDF text gives the wrong character. 本 and 語 were correct. Seen in a manual QA run on a Mac (PR #21 QA); not checked on master or other platforms. Not fixed here.
- Desktop: importing or pasting chord text respells chords by the detected key, so `C♯` can be stored as `D♭` when the key uses flats. This is the documented import behaviour ("Chords are written spelled by the song's key"), not an encoding loss. Seen in PR #21 QA. Not changed here.
- Desktop: songs imported before 2026-11-30 from a file or paste with `\r\n` line ends still have a `\r` at the end of each stored line, so exporting them writes `\r\r\n`. New imports store `\n` only, and treat `\r\r\n` as one line end, so those re-exports and v1.1 Windows text/ChordPro files do not gain a blank line after every line. Existing songbooks are not rewritten. Needs owner input on whether a one-time clean-up is wanted.
- UTF-8 tests: no test touches the real macOS or iOS pasteboard. Desktop tests read Qt's in-process QMimeData; the macOS Latin-1 work-around (PR #20) is covered only by its converter unit test. iOS tests use a named `UIPasteboard`.
- iOS: the Copy Song Text pasteboard write (`songShareCopy` in `ContentView.swift`) and `Utf8Tests.swift` are built and run in CI (iOS simulator job; all 4 Utf8Tests passed in run 45921178521). The real device pasteboard is untested.
- UTF-8 guards: `src/test_utf8_guards.py` is a source-scan heuristic. It does not catch: an encoding, mode or `text=` flag that reaches the call through a variable or a wrapper function; a `Path` that comes from an unannotated function argument, an attribute (`self.path`) or a function's return value (only `Path(...)`, names assigned or annotated as a `Path`, `def f(p: Path)`, and loop variables over `.iterdir()`, `.glob()` and `.rglob()` of a `Path`); a name bound both to a `Path` and to something else in the same function counts as a `Path` (the scan follows scopes, not line order); `.open()` with no arguments on anything else; a pasteboard held in a variable whose name has no "pasteboard" (`let pb = UIPasteboard.general; pb.string = text`); `subprocess` given `encoding=` or `errors=` without `text=True` is not checked for UTF-8. One `Encoding.Utf8` anywhere in a file satisfies every `QTextStream` in it. Test files, `softChord_web/tests` and the iOS test targets are not scanned.

## Fixed

- 2026-11-30: exporting a song, importing that file and exporting again wrote `\r\r\n` (text export) and an extra empty last line (text and ChordPro). Text and ChordPro import (files and Paste as New Song) now turn `\r\n`, `\r\r\n`, and a lone `\r` into `\n`, and end the stored text with `\n` only when the input ended with a line end, so export → import → export gives the same bytes on every OS. A ChordPro file that ends with a line end no longer gets an extra empty last line.
- 2026-11-30: the UTF-8 guard tracks `Path` names per function, follows `p: Path` annotations and `.iterdir()`/`.glob()`/`.rglob()` loops, skips local `venv`, `env`, `build`, `dist`, `node_modules` and dotted folders under `src/`, and no longer flags a Swift `encoding: Encoding` parameter.
- 2026-11-10: Sign-in HTTP no longer runs on the UI thread. request-link, verify, `/api/me`, logout, logout-all, and the startup refresh run on a worker. The window updates from a signal.
- 2026-11-10: `src/softchord_test.py` now opens `test_тест_song.txt` from the test file's directory (`__file__`), so the text fixture does not depend on the working directory. The sample songbook path was already resolved from `__file__`.
- 2026-11-10: `test_renumber_stays_on_the_segment` restores `app.question` after forcing an answer, so the stand-in does not stay on the shared test app.
- 2026-11-10: Dirty leave with `keep_open=True` had no test. `test_dirty_keep_open_cancel_discard_and_save` covers Save, Don't Save, and Cancel while the song stays on screen.
