// Song list and chord sheet.
// A song opens already editing, like the desktop app: one draft, shown as
// Chords or Lyrics. Nothing is written to the songbook. Save keeps the draft
// in memory for this page visit (the "Changes do not persist" note stays when
// that copy differs from the file). Discard reloads the last save and stays
// in edit. Transpose dirties the same draft.

(function () {
  var listView = document.getElementById("list-view");
  var songView = document.getElementById("song-view");
  var search = document.getElementById("search");
  var songList = document.getElementById("song-list");
  var listError = document.getElementById("list-error");
  var songTitle = document.getElementById("song-title");
  var songError = document.getElementById("song-error");
  var sheet = document.getElementById("sheet");
  var sheetScroll = document.getElementById("sheet-scroll");
  var sheetWrap = document.getElementById("sheet-wrap") || document.createElement("div");
  // Toolbar parts the page may not have (an older cached index.html, or a
  // trimmed page): a missing one becomes a detached stand-in, so the song list
  // and the song still work and nothing throws.
  function optional(id) {
    return document.getElementById(id) || document.createElement("button");
  }
  var persistNote = optional("persist-note");
  var transposeDown = optional("transpose-down");
  var transposeUp = optional("transpose-up");
  var transposeReset = optional("transpose-reset");
  var toolbarActions = document.querySelector(".toolbar-actions") || document.createElement("div");
  // MIRRORED UI: the desktop toolbar (src/softchord_toolbar.py) is the same
  // Chords / Lyrics switch. The iOS app still has Edit Text and Edit Chords.
  // A change to a button, its order, icon or when it shows or is dimmed
  // (applyZoom, paintSong, setEditingState, chord mode's updateButtons) is
  // made in the desktop app too. The desktop alone has the font buttons.
  var copyTextButton = optional("copy-text");
  var copyChordsButton = optional("copy-chords");
  var copyImageButton = optional("copy-image");
  var zoomOutButton = optional("zoom-out");
  var printButton = optional("print");
  var zoomResetButton = optional("zoom-reset");
  var zoomInButton = optional("zoom-in");
  var segmentChords = optional("segment-chords");
  var segmentLyrics = optional("segment-lyrics");
  var copyActions = optional("copy-actions");
  var copySeparator = optional("copy-sep");
  var transposeActions = optional("transpose-actions");
  var transposeSeparator = optional("transpose-sep");
  var chordActions = optional("chord-actions");
  var undoActions = optional("undo-actions");
  var chordLive = optional("chord-live");
  var editActions = optional("edit-actions");
  var saveButton = optional("edit-save");
  var discardButton = optional("edit-discard");
  var editor = document.getElementById("sheet-editor") || document.createElement("textarea");
  var toast = optional("toast");
  var menu = document.getElementById("menu");
  var notice = document.getElementById("notice");
  var noticeTitle = document.getElementById("notice-title");
  var noticeMessage = document.getElementById("notice-message");

  // The songbook this page is reading. Defaults to the bundled demo next to
  // this folder. Open Songbook File replaces this for the session only.
  // Songbook bytes stay in memory. Sign-in, when an API origin is configured,
  // is the only traffic, and it goes to that origin.
  var currentSongbook = {
    displayName: "zvuki_neba",
    url: "../zvuki_neba.songbook",
  };
  var songbookUrl = currentSongbook.url;
  // Demo plus every file opened this visit, oldest first. Each entry keeps
  // its bytes so switching reloads the list from memory.
  var sessionSongbooks = [];
  var activeSongbook = null;
  // Bumped when a songbook becomes current. Song addresses include it
  // (#/e/<epoch>/song/<id>) so Back cannot open that number in a later book.
  // An untagged #/song/<id> is epoch 0, this first songbook. After a switch,
  // Back to that address goes to the list.
  var songbookEpoch = 0;
  // The address of the song on screen, so a cancelled leave puts the same
  // address back. Null until a song is shown.
  var openSongHash = null;
  // Latest open or switch. A slower file read that finishes later is ignored.
  var songbookRequest = 0;
  // Over 50 MB (1024-based) is refused before the file is read.
  var MAX_SONGBOOK_BYTES = 50 * 1024 * 1024;

  var songbookNameEl = document.getElementById("songbook-name");
  var songbookIndicator = document.getElementById("songbook-indicator");
  var songbookMenuButton = document.getElementById("songbook-menu-button");
  var songbookMenu = document.getElementById("songbook-menu");
  var songbookMenuList = document.getElementById("songbook-menu-list");
  var songbookFile = document.getElementById("songbook-file");
  var signInButton = document.getElementById("sign-in");
  var signInOffline = document.getElementById("sign-in-offline");
  var signInPanel = document.getElementById("sign-in-panel");
  var signInForm = document.getElementById("sign-in-form");
  var signInEmail = document.getElementById("sign-in-email");
  var signInError = document.getElementById("sign-in-error");
  var signInRequest = document.getElementById("sign-in-request");
  var signInCheck = document.getElementById("sign-in-check");
  var signInAddress = document.getElementById("sign-in-address");
  var signInCheckError = document.getElementById("sign-in-check-error");
  var signInSend = document.getElementById("sign-in-send");
  var signInResend = document.getElementById("sign-in-resend");
  var accountMenu = document.getElementById("account-menu");

  // Download, Rename, Delete and Share still need a later update. One OK
  // button, from the notice dialog. Choosing one does not fetch anything.
  var NOT_AVAILABLE = {
    download: ["Not available yet", "Saving songbooks from this app is coming in a later update."],
    rename: ["Not available yet", "Renaming and deleting songbooks comes with softChord accounts in a later update."],
    "delete": ["Not available yet", "Renaming and deleting songbooks comes with softChord accounts in a later update."],
    share: ["Sharing isn't available yet", "Sharing needs a softChord account, which is coming in a later update."],
  };
  // No API origin (config.js, window.SOFTCHORD_API_ORIGIN, or the meta tag).
  // Same notice dialog. This path does not fetch.
  var NOT_CONFIGURED = ["Not available yet", "Sign-in is coming in a later update."];
  // An origin that is not this page's address. The API has no CORS and its
  // cookies are host-only, so a different host cannot sign in. No request.
  var NOT_SAME_ORIGIN = ["Sign-in isn't available yet", "The server must be on the same address as this page."];
  // The address from GET /api/me. Null until that call says we are signed in.
  var accountEmail = null;
  // Bumped so a late /api/me or logout cannot overwrite a newer result.
  var meRequest = 0;
  // Bumped so a late request-link cannot reopen Check your email after Cancel.
  var linkRequest = 0;
  var pendingEmail = "";

  // One place for the songbook name chrome and the persist / "Not saved" note.
  // pageTitle: document.title (song title while a song is open, else SoftChord).
  // showPersistNote: whether the persist note is shown.
  // The header name and the grey indicator follow currentSongbook. In Phase 1
  // the indicator is always "Not saved".
  function updateSongbookChrome(opts) {
    opts = opts || {};
    if (Object.prototype.hasOwnProperty.call(opts, "pageTitle")) {
      document.title = opts.pageTitle || "SoftChord";
    }
    if (Object.prototype.hasOwnProperty.call(opts, "showPersistNote")) {
      persistNote.hidden = !opts.showPersistNote;
    }
    if (songbookNameEl) {
      songbookNameEl.textContent = currentSongbook.displayName;
    }
    if (songbookIndicator) {
      songbookIndicator.hidden = false;
      songbookIndicator.textContent = "Not saved";
    }
  }

  function displayNameFromFile(name) {
    var stripped = String(name || "").replace(/\.songbook$/i, "");
    return stripped || name || "songbook";
  }

  function rememberSongbook(displayName, bytes, url) {
    var entry = { displayName: displayName, bytes: bytes };
    if (url) {
      entry.url = url;
    }
    sessionSongbooks.push(entry);
    return entry;
  }

  function renderSongbookMenu() {
    if (!songbookMenuList) {
      return;
    }
    songbookMenuList.replaceChildren();
    sessionSongbooks.forEach(function (entry) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "songbook-menu-item";
      button.setAttribute("role", "menuitemradio");
      var open = entry === activeSongbook;
      button.setAttribute("aria-checked", open ? "true" : "false");
      var mark = document.createElement("span");
      mark.className = "menu-check";
      mark.setAttribute("aria-hidden", "true");
      mark.textContent = open ? "\u2713" : "";
      var label = document.createElement("span");
      label.className = "menu-item-label";
      label.textContent = entry.displayName;
      button.appendChild(mark);
      button.appendChild(label);
      button.addEventListener("click", function () {
        if (entry === activeSongbook) {
          closeSongbookMenu();
          return;
        }
        requestSongbook(entry);
      });
      songbookMenuList.appendChild(button);
    });
  }

  function closeSongbookMenu() {
    if (!songbookMenu) {
      return;
    }
    songbookMenu.hidden = true;
    if (songbookMenuButton) {
      songbookMenuButton.setAttribute("aria-expanded", "false");
    }
  }

  function openSongbookMenu() {
    if (!songbookMenu || !songbookMenuButton) {
      return;
    }
    if (menu) {
      menu.hidden = true;
    }
    songbookMenu.hidden = false;
    songbookMenuButton.setAttribute("aria-expanded", "true");
    var rect = songbookMenuButton.getBoundingClientRect();
    songbookMenu.style.left = Math.max(8, rect.left) + "px";
    songbookMenu.style.top = (rect.bottom + 4) + "px";
    var box = songbookMenu.getBoundingClientRect();
    if (box.right > window.innerWidth - 8) {
      songbookMenu.style.left = Math.max(8, window.innerWidth - box.width - 8) + "px";
    }
    if (box.bottom > window.innerHeight - 8) {
      songbookMenu.style.top = Math.max(8, rect.top - box.height - 4) + "px";
    }
  }

  function beginSongbookRequest() {
    songbookRequest += 1;
    return songbookRequest;
  }

  function songbookRequestCurrent(request) {
    return request === songbookRequest;
  }

  // openBuffer already replaced the songs. Put the songbook that is actually
  // current back when this request lost to a later one. If a newer request
  // wins while this read is in flight, or the current songbook is no longer
  // the one whose bytes were read, drop that result and open the current one.
  function reopenActiveSongbook() {
    if (!activeSongbook || !activeSongbook.bytes) {
      return Promise.resolve();
    }
    var request = songbookRequest;
    var entry = activeSongbook;
    var bytes = entry.bytes.slice(0);
    function dropped() {
      return !songbookRequestCurrent(request) || activeSongbook !== entry;
    }
    return Songbook.openBuffer(bytes).then(function () {
      if (dropped()) {
        return reopenActiveSongbook();
      }
    }, function (error) {
      if (dropped()) {
        return reopenActiveSongbook();
      }
      throw error;
    });
  }

  function songHash(id) {
    return "#/e/" + songbookEpoch + "/song/" + id;
  }

  function listAddress() {
    return location.pathname + location.search + "#/";
  }

  // The list now shows this songbook. Session edits from the previous one are
  // dropped. Call only after its bytes are already open in Songbook.
  // The current history entry becomes the list. Older song routes keep their
  // epoch, so Back does not open that song number in this songbook.
  function activateSongbook(entry) {
    toast.hidden = true;
    clearTimeout(toastTimer);
    songbookEpoch += 1;
    activeSongbook = entry;
    currentSongbook.displayName = entry.displayName;
    currentSongbook.url = entry.url || "";
    songbookUrl = currentSongbook.url;
    keptEdits = {};
    loadError = null;
    allTitles = Songbook.titles();
    dropChanges();
    if (search) {
      search.value = "";
    }
    updateSongbookChrome({ pageTitle: "SoftChord", showPersistNote: false });
    renderSongbookMenu();
    history.replaceState({ epoch: songbookEpoch }, "", listAddress());
    showFromHash();
  }

  function applyStoredSongbook(entry) {
    var request = beginSongbookRequest();
    Songbook.openBuffer(entry.bytes.slice(0)).then(function () {
      if (!songbookRequestCurrent(request)) {
        return reopenActiveSongbook();
      }
      activateSongbook(entry);
    }).catch(function (error) {
      if (!songbookRequestCurrent(request)) {
        return;
      }
      showOpenError(entry.displayName, error);
    });
  }

  // Save / Don't Save / Cancel, the same dialog as leaving a song. Cancel
  // leaves this songbook and its draft alone. Save and Don't Save continue.
  // The Saved toast is cleared on a menu switch because those edits are then
  // dropped with the songbook.
  function requestSongbook(entry) {
    closeSongbookMenu();
    askBeforeLeaving(function () {
      toast.hidden = true;
      clearTimeout(toastTimer);
      applyStoredSongbook(entry);
    });
  }

  function requestOpenSongbookFile() {
    closeSongbookMenu();
    askBeforeLeaving(function () {
      if (!songbookFile) {
        return;
      }
      songbookFile.value = "";
      songbookFile.click();
    });
  }

  function showOpenError(fileName, error) {
    var message;
    if (error && error.formatProblem) {
      message = error.message;
    } else {
      message = "\u201c" + fileName + "\u201d isn't a softChord songbook.";
    }
    notify("Can't open songbook", message);
  }

  function openSongbookFile(file) {
    if (!file) {
      return;
    }
    if (file.size > MAX_SONGBOOK_BYTES) {
      notify("Can't open songbook",
        "This songbook is too large to open here. Open it in softChord on your computer.");
      return;
    }
    var request = beginSongbookRequest();
    var reader = new FileReader();
    reader.onload = function () {
      if (!songbookRequestCurrent(request)) {
        return;
      }
      var opened = new Uint8Array(reader.result);
      var kept = opened.slice(0);
      Songbook.openBuffer(opened).then(function () {
        if (!songbookRequestCurrent(request)) {
          return reopenActiveSongbook();
        }
        activateSongbook(rememberSongbook(displayNameFromFile(file.name), kept));
      }).catch(function (error) {
        if (!songbookRequestCurrent(request)) {
          return;
        }
        showOpenError(file.name, error);
      });
    };
    reader.onerror = function () {
      if (!songbookRequestCurrent(request)) {
        return;
      }
      showOpenError(file.name);
    };
    reader.readAsArrayBuffer(file);
  }

  var allTitles = [];
  var loadError = null;
  var openId = null;
  // Half steps the open song is shifted from how it was when it was opened.
  // Opening a song always starts at 0, so 0 is the key the song had when it
  // was loaded in this session, and Reset transpose goes back to it.
  var steps = 0;
  // The transpose kept with Save, for the open song. steps different from it
  // (by more than whole octaves, see changesChords) dirties the draft: Save
  // and Discard show, and leaving the song asks first.
  var savedSteps = 0;
  // Song area zoom in percent. It stays when another song is opened and is
  // remembered in this browser. It never touches the toolbar or the copied image.
  var zoomStorage = null;
  try {
    zoomStorage = window.localStorage;
  } catch (error) {
    // Blocked storage: zoom still works, it is just not remembered.
  }
  var zoomPercent = SongZoom.load(zoomStorage);
  // A song wider than the screen opens smaller, so its widest line (chords
  // that stick out included) fits: fitPercent, or null when it fits at
  // zoomPercent. It only ever shrinks. It is worked out again when a song
  // opens, is painted, or the window changes size, until the zoom buttons are
  // used on the song (songZoomed); then the song shows at exactly that zoom.
  var fitPercent = null;
  var songZoomed = false;
  var menuSongId = null;
  var toastTimer = null;
  // One draft for the open song ({mode: "chords" or "text", text, chords,
  // start, history, index}). Chords and Lyrics are two views of it. keptEdits
  // is what Save stored for this page visit, by song id (the songbook file is
  // not written). Chords are not transposed: they are shown shifted by steps.
  // An empty new song would open on Lyrics; pasted, imported and existing
  // songs open on Chords. This page opens existing songs.
  var keptEdits = {};
  var draft = null;
  var composing = false;

  function notify(title, message) {
    noticeTitle.textContent = title;
    noticeMessage.textContent = message;
    if (typeof notice.showModal === "function") {
      if (!notice.open) {
        notice.showModal();
      }
    } else {
      window.alert(title + "\n" + message);
    }
  }

  // Returns a promise. The async clipboard comes first, and the old
  // select-and-copy way is the fallback where it is missing or refused.
  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function" &&
        window.isSecureContext !== false) {
      return navigator.clipboard.writeText(text).catch(function () {
        copyTextOldWay(text);
      });
    }
    try {
      copyTextOldWay(text);
      return Promise.resolve();
    } catch (error) {
      return Promise.reject(error);
    }
  }

  function copyTextOldWay(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    document.body.appendChild(area);
    area.select();
    var ok = document.execCommand("copy");
    area.remove();
    if (!ok) {
      throw new Error("The song could not be copied.");
    }
  }

  // A short message that fades on its own. Failures use the notice dialog.
  function showToast(message) {
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toast.hidden = true;
    }, 1500);
  }

  // The open song: the songbook's copy, or the text and chords kept with Save.
  // The chords are not transposed.
  function openSource() {
    var source = Songbook.source(openId);
    var savedEdit = keptEdits[openId];
    if (savedEdit) {
      source.text = savedEdit.text;
      source.chords = savedEdit.chords.map(function (chord) {
        return Object.assign({}, chord);
      });
    }
    return source;
  }

  // "new" and an empty text start on Lyrics. Pasted, imported and existing
  // songs start on Chords, including an existing song whose text is empty.
  function segmentForOpen(source, origin) {
    var text = source && source.text ? source.text : "";
    if (origin === "new" && text.length === 0) {
      return "text";
    }
    return "chords";
  }

  // True when the song is shown in another key than the one kept (see savedSteps).
  function stepsChanged() {
    if (openId == null || steps === savedSteps) {
      return false;
    }
    try {
      var chords = draft ? draft.chords : openSource().chords;
      return SongTranspose.changesChords(chords, steps - savedSteps);
    } catch (error) {
      return false;
    }
  }

  // The open song as shown now: its text and chords at the current transpose.
  function shownSong() {
    var source = openSource();
    var text = draft ? draft.text : source.text;
    var chords = draft ? draft.chords : source.chords;
    return {
      title: source.title,
      text: text,
      chords: SongTranspose.shifted(chords, steps),
    };
  }

  function copyShownText(includeChords, doneMessage) {
    var done;
    try {
      var song = shownSong();
      done = copyText(SongText.render(song.text, song.chords, includeChords));
    } catch (error) {
      done = Promise.reject(error);
    }
    return done.then(function () {
      showToast(doneMessage);
    }, function (error) {
      notify("Could not copy the song", String(error.message || error));
    });
  }

  function measureWith(ctx) {
    return function (font, text) {
      ctx.font = font;
      var m = ctx.measureText(text);
      var size = parseFloat(/(\d+(?:\.\d+)?)px/.exec(font)[1]);
      return {
        width: m.width,
        ascent: m.fontBoundingBoxAscent != null ? m.fontBoundingBoxAscent : size * 0.891,
        descent: m.fontBoundingBoxDescent != null ? m.fontBoundingBoxDescent : size * 0.216,
      };
    };
  }

  // Draws the shown song, title first, and gives back a promise of a PNG blob.
  function renderSongImage() {
    return new Promise(function (resolve, reject) {
      try {
        var song = shownSong();
        var canvas = document.createElement("canvas");
        var ctx = canvas.getContext("2d");
        var drawing = SheetImage.layout(
          song.title, SongText.sheet(song.text, song.chords), measureWith(ctx));
        // Sharp enough to paste into a document, even on a 1x screen.
        var scale = SheetImage.scaleFor(drawing, Math.max(2, window.devicePixelRatio || 1));
        var pixels = SheetImage.pixelSize(drawing, scale);
        canvas.width = pixels.width;
        canvas.height = pixels.height;
        SheetImage.paint(canvas.getContext("2d"), drawing, scale, pixels);
        canvas.toBlob(function (blob) {
          if (blob) {
            resolve({ blob: blob, name: SheetImage.fileName(song.title) });
          } else {
            reject(new Error("The picture could not be made."));
          }
        }, "image/png");
      } catch (error) {
        reject(error);
      }
    });
  }

  function downloadBlob(blob, name) {
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
  }

  // Copies the picture to the clipboard. Where the browser cannot (no image
  // clipboard, a page that is not secure, or permission refused) the picture
  // is saved as a file instead and the notice says so.
  function copyShownImage() {
    var made = renderSongImage();
    var canCopy = window.isSecureContext !== false &&
      typeof ClipboardItem !== "undefined" &&
      navigator.clipboard && typeof navigator.clipboard.write === "function";
    var copied = Promise.resolve(false);
    if (canCopy) {
      // The blob is passed as a promise so Safari still sees the click.
      var item = new ClipboardItem({
        "image/png": made.then(function (result) { return result.blob; }),
      });
      copied = navigator.clipboard.write([item]).then(function () {
        return true;
      }, function () {
        return false;
      });
    }
    return Promise.all([made, copied]).then(function (results) {
      if (results[1]) {
        showToast("Copied song as image");
        return;
      }
      downloadBlob(results[0].blob, results[0].name);
      notify("Image saved as a file",
        "This browser would not copy the picture to the clipboard, so it was saved as " +
        results[0].name + " instead.");
    }, function (error) {
      notify("Could not copy the song as an image", String(error.message || error));
    });
  }

  // The zoom the song is shown at.
  function shownZoom() {
    return songZoomed || fitPercent === null ? zoomPercent : Math.min(zoomPercent, fitPercent);
  }

  function applyZoom() {
    var shown = shownZoom();
    // The sheet and the editor over it read it from this one parent.
    sheetWrap.style.setProperty("--zoom", String(shown / 100));
    // The room kept above every line while editing: about 1.15em, but an even
    // number of whole pixels (see viewer.css).
    sheetWrap.style.setProperty("--edit-gap", 2 * Math.round(0.575 * 20 * shown / 100) + "px");
    // See --boost in viewer.css: the textarea is never set below 16px (the CSS
    // font-size is also max(16px, ...), so rounding cannot leave it just under).
    // A whole-number boost or a little more than 16px made the letters no closer
    // to the sheet's, so it is the exact ratio. Below 80%
    // the letters can still differ from the sheet's by up to about a pixel
    // vertically, because the browser rounds ascent and line height to whole
    // pixels for each font size separately.
    var size = 20 * shown / 100;
    var boost = size < 16 ? 16 / size : 1;
    sheetWrap.style.setProperty("--boost", String(boost));
    sheetWrap.classList.toggle("boosted", boost > 1);
    zoomOutButton.disabled = shown <= SongZoom.MIN;
    zoomInButton.disabled = shown >= SongZoom.MAX;
    zoomResetButton.disabled = SongZoom.isDefault(shown);
    fitTabs();
    if (draft && draft.mode === "text") {
      sizeEditor();
    }
  }

  // Fits the open song to the width of the screen (see fitPercent). The width
  // of every letter and chord follows the font size, so the zoom that fits is
  // the shown zoom times the room over the width the song takes now.
  function fitToWidth() {
    if (songZoomed || songView.hidden || !sheet.firstChild) {
      return;
    }
    var style = getComputedStyle(sheet);
    var padLeft = parseFloat(style.paddingLeft) || 0;
    var padRight = parseFloat(style.paddingRight) || 0;
    var left = sheet.getBoundingClientRect().left + padLeft;
    var right = left;
    var boxes = sheet.querySelectorAll(".char, .chord");
    for (var i = 0; i < boxes.length; i++) {
      var box = boxes[i].getBoundingClientRect();
      left = Math.min(left, box.left);
      right = Math.max(right, box.right);
    }
    var width = right - left;
    // A pixel to spare for rounding.
    var room = sheetScroll.clientWidth - padLeft - padRight - 1;
    var next = null;
    if (width > 0 && room > 0) {
      var fit = Math.floor(shownZoom() * room / width);
      if (fit < zoomPercent) {
        next = Math.max(SongZoom.MIN, fit);
      }
    }
    if (next !== fitPercent) {
      fitPercent = next;
      applyZoom();
    }
  }

  function zoomBy(direction) {
    var shown = shownZoom();
    var next = SongZoom.stepped(shown, direction);
    if (next === shown) {
      return;
    }
    songZoomed = true;
    zoomPercent = next;
    SongZoom.save(zoomStorage, zoomPercent);
    applyZoom();
    showToast("Zoom " + zoomPercent + "%");
  }

  function resetZoom() {
    if (shownZoom() === SongZoom.DEFAULT) {
      return;
    }
    songZoomed = true;
    zoomPercent = SongZoom.DEFAULT;
    SongZoom.save(zoomStorage, zoomPercent);
    applyZoom();
    showToast("Zoom " + zoomPercent + "%");
  }

  function showListMessage(text, isError) {
    listError.hidden = !text;
    listError.textContent = text || "";
    listError.className = isError ? "error" : "status";
  }

  function paintList() {
    if (loadError) {
      showListMessage(loadError, true);
      songList.replaceChildren();
      return;
    }
    showListMessage("", false);
    var songs = SongFilter.matching(search.value, allTitles);
    var frag = document.createDocumentFragment();
    for (var i = 0; i < songs.length; i++) {
      var item = document.createElement("li");
      var button = document.createElement("button");
      button.type = "button";
      button.dataset.id = String(songs[i].id);
      // TODO: Show the song number in front of the title when it is not -1.
      button.textContent = songs[i].title;
      item.appendChild(button);
      frag.appendChild(item);
    }
    songList.replaceChildren(frag);
  }

  function appendChord(node, text) {
    var chars = Array.from(text);
    for (var i = 0; i < chars.length; i++) {
      var ch = chars[i];
      if (ch === "♯" || ch === "♭") {
        var accidental = document.createElement("span");
        accidental.className = "accidental";
        accidental.textContent = ch;
        node.appendChild(accidental);
      } else {
        node.appendChild(document.createTextNode(ch));
      }
    }
  }

  // TODO: Show the subtitle and "Auto-detected key: ..." under the title.
  // Paint with the same measurements as SongSheetLayout.drawing (gap, chord
  // center, accidental raise, padding 16, left shift) instead of the CSS
  // approximation. Then pinch and Ctrl-scroll zoom (they can reuse zoomBy).
  // The editor keeps drawing with Qt.
  // The rows now in the sheet, one {key, start, row} per song line (key is the
  // line's text and chords, start its first code point in the song). Typing changes
  // one line, so painting again only builds the rows that differ from these.
  var painted = [];

  function lineKey(line) {
    var key = line.lyric + "\u0000";
    for (var c = 0; c < line.chords.length; c++) {
      var chord = line.chords[c];
      key += chord.anchor + ":" + (chord.span || 1) + ":" + (chord.unrecognized ? 1 : 0) + ":" +
        chord.text + "\u0001";
    }
    return key;
  }

  // Fills the empty row with the letters of the line, each with its chords.
  function buildRowInto(row, line, songChar) {
    row.className = "line" + (line.chords.length ? " has-chords" : "");
    // One box per letter as the reader sees it (an accent or an emoji with its
    // joiners is part of its letter), numbered by the code point it starts at,
    // which is how chords are numbered in the songbook.
    var chars = SongText.letters(line.lyric);
    var length = 0;
    if (!chars.length) {
      row.appendChild(document.createElement("br"));
    }
    for (var a = 0; a < chars.length; a++) {
      var span = document.createElement("span");
      span.className = chars[a] === "\t" ? "char tab" : "char";
      // Song-wide character index. Chord editing can use this as the anchor.
      span.dataset.songChar = String(songChar + length);
      span.textContent = chars[a];
      for (var c = 0; c < line.chords.length; c++) {
        if (line.chords[c].anchor !== length) {
          continue;
        }
        var chord = document.createElement("span");
        chord.className = "chord" + (line.chords[c].unrecognized ? " unrecognized" : "");
        appendChord(chord, line.chords[c].text);
        span.appendChild(chord);
      }
      row.appendChild(span);
      length += chars[a].length === 1 ? 1 : Array.from(chars[a]).length;
    }
  }

  function paintSheet(lines) {
    var next = [];
    var songChar = 0;
    for (var i = 0; i < lines.length; i++) {
      next.push({ key: lineKey(lines[i]), start: songChar, row: null });
      songChar += Array.from(lines[i].lyric).length + 1;
    }
    // What is in the sheet is what was painted last, unless something else has
    // been put there (an error clears it).
    var old = sheet.children.length === painted.length ? painted : [];
    // Rows that are the same at the top and at the bottom are kept.
    var top = 0;
    while (top < old.length && top < next.length && old[top].key === next[top].key) {
      next[top].row = old[top].row;
      top++;
    }
    var bottom = 0;
    while (bottom < old.length - top && bottom < next.length - top &&
      old[old.length - 1 - bottom].key === next[next.length - 1 - bottom].key) {
      var kept = next[next.length - 1 - bottom];
      kept.row = old[old.length - 1 - bottom].row;
      var shift = kept.start - old[old.length - 1 - bottom].start;
      if (shift !== 0) {
        for (var k = 0; k < kept.row.children.length; k++) {
          var box = kept.row.children[k];
          if (box.dataset && box.dataset.songChar !== undefined) {
            box.dataset.songChar = String(Number(box.dataset.songChar) + shift);
          }
        }
      }
      bottom++;
    }
    var frag = document.createDocumentFragment();
    for (var n = top; n < next.length - bottom; n++) {
      var row = document.createElement("div");
      buildRowInto(row, lines[n], next[n].start);
      next[n].row = row;
      frag.appendChild(row);
    }
    // Replace the rows between the kept ones.
    var stale = old.length - top - bottom;
    var before = old[top + stale] ? old[top + stale].row : null;
    for (var r = 0; r < stale; r++) {
      sheet.removeChild(old[top + r].row);
    }
    if (old.length === 0) {
      sheet.replaceChildren(frag);
    } else {
      sheet.insertBefore(frag, before);
    }
    painted = next;
    fitTabs();
  }

  // A tab moves the next letter to the next tab stop, a whole number of 8 spaces
  // from the start of the line, like in the textarea over the sheet. The sheet
  // draws every letter in a box of its own, and a box holding only a tab is
  // always 8 spaces wide, so each tab box gets the width that reaches the next
  // stop from where it begins (in em, so it follows the zoom and the printed size).
  // The text and the chords' positions in it are not changed, only the box.
  function fitTabs() {
    var tabs = sheet.querySelectorAll(".char.tab");
    if (!tabs.length) {
      return;
    }
    var i;
    for (i = 0; i < tabs.length; i++) {
      tabs[i].style.width = "";
    }
    var stop = tabs[0].getBoundingClientRect().width;
    var fontSize = parseFloat(getComputedStyle(sheet).fontSize);
    if (!(stop > 0) || !(fontSize > 0)) {
      return;
    }
    var widths = [];
    var line = null;
    var lineLeft = 0;
    var moved = 0;
    for (i = 0; i < tabs.length; i++) {
      if (tabs[i].parentNode !== line) {
        line = tabs[i].parentNode;
        lineLeft = line.getBoundingClientRect().left;
        moved = 0;
      }
      // Where this tab begins once the tabs before it on its line are fitted.
      var begin = tabs[i].getBoundingClientRect().left - lineLeft + moved;
      var width = (Math.floor(begin / stop + 0.0001) + 1) * stop - begin;
      widths.push(width);
      moved += width - stop;
    }
    for (i = 0; i < tabs.length; i++) {
      tabs[i].style.width = widths[i] / fontSize + "em";
    }
  }

  function paintSong() {
    var source;
    try {
      source = openSource();
    } catch (error) {
      songTitle.textContent = "";
      songError.hidden = false;
      songError.textContent = String(error.message || error);
      sheet.replaceChildren();
      toolbarActions.hidden = true;
      clearDraft();
      transposeReset.disabled = true;
      updateSongbookChrome({ pageTitle: "SoftChord", showPersistNote: false });
      return;
    }
    songError.hidden = true;
    if (toolbarActions.hidden) {
      toolbarActions.hidden = false;
      layoutToolbar();
    }
    songTitle.textContent = source.title;
    if (!draft) {
      beginDraft(segmentForOpen(source, "existing"));
      return;
    }
    var chords = SongTranspose.shifted(draft.chords, steps);
    paintSheet(SongText.sheet(draft.text, chords));
    if (draft.mode === "chords") {
      chordMode.afterPaint();
    }
    refreshChrome();
    fitToWidth();
  }

  // ---- Edit text ----
  // The whole text of the song can be typed in. The textarea lies exactly over
  // the sheet and its own letters are see-through, so what is seen is the sheet
  // painted from the draft, with the chords above their letters. After every
  // change the chords are moved to the letters they were on (SongTextEdit, the
  // same rule as the desktop editor and the iPhone app) and the sheet is
  // painted again, so the chords follow the text as it is typed.
  //
  // textarea.value is only set once, when editing starts. Setting it again
  // would move the caret and clear the browser's own undo, which Undo and Redo
  // use. For those the draft keeps a snapshot {text, chords} per change: the
  // browser undoes the text, and the chords of the snapshot with that text come
  // back, including chords that were dropped with deleted letters.

  function cloneChords(chords) {
    return chords.map(function (chord) { return Object.assign({}, chord); });
  }

  function sameChords(a, b) {
    return a.length === b.length && a.every(function (chord, index) {
      return JSON.stringify(chord) === JSON.stringify(b[index]);
    });
  }

  function paintDraft(text, chords) {
    paintSheet(SongText.sheet(text, SongTranspose.shifted(chords, steps)));
    sizeEditor();
    if (draft && draft.mode === "chords") {
      chordMode.afterPaint();
    }
  }

  // The textarea is as big as everything it holds, so it never scrolls itself.
  // The song area scrolls the sheet and the textarea together.
  function sizeEditor() {
    if (editor.hidden) {
      return;
    }
    // The textarea is laid out boost times as large as it is seen (see --boost in
    // viewer.css), so the sizes of the sheet are multiplied to match.
    var boost = parseFloat(sheetWrap.style.getPropertyValue("--boost")) || 1;
    editor.style.height = "0px";
    editor.style.width = sheetWrap.clientWidth * boost + "px";
    // A line wider than the song area scrolls it. The sheet's padding to the right
    // of that line is not counted in its scroll width, so it is added here.
    var rows = sheet.scrollWidth > sheet.clientWidth ? (sheet.scrollWidth + 32) * boost : 0;
    var width = Math.max(sheetWrap.clientWidth * boost, editor.scrollWidth, rows);
    editor.style.width = width + "px";
    editor.style.height = Math.max(editor.scrollHeight, sheet.offsetHeight * boost) + "px";
  }

  // ---- Edit chords ----
  // The chords are selected, dragged, typed in and deleted on the sheet itself
  // (softchord_chord_mode.js). The text is not edited, so there is no textarea:
  // every step is a snapshot of the chords, kept in the draft like in Edit text.
  var chordMode = SongChordMode.create({
    sheet: sheet,
    sheetWrap: sheetWrap,
    sheetScroll: sheetScroll,
    buttons: {
      edit: optional("chord-edit"),
      remove: optional("chord-delete"),
      undo: optional("chord-undo"),
      redo: optional("chord-redo"),
    },
    live: chordLive,
    entry: {
      root: document.getElementById("chord-entry"),
      field: document.getElementById("chord-entry-field"),
      note: document.getElementById("chord-entry-note"),
      ok: document.getElementById("chord-entry-ok"),
      cancel: document.getElementById("chord-entry-cancel"),
    },
    draft: function () { return draft && draft.mode === "chords" ? draft : null; },
    songDraft: function () { return draft; },
    steps: function () { return steps; },
    repaint: function () {
      if (!draft) {
        return;
      }
      paintDraft(draft.text, draft.chords);
      // Toolbar Undo changes the draft under the textarea. Setting the value
      // does not fire input, so the draft's own history stays put.
      if (draft.mode === "text" && editor.value !== draft.text) {
        var at = Math.min(editor.selectionStart, draft.text.length);
        editor.value = draft.text;
        editor.setSelectionRange(at, at);
      }
      refreshChrome();
    },
    focusEditing: function () {
      if (!draft) {
        return;
      }
      (draft.mode === "text" ? editor : sheet).focus({ preventScroll: true });
    },
  });

  // Copy, Print, Zoom, Undo and Redo stay shown. Transpose is shown on Chords
  // and hidden on Lyrics (the group and the separator after it). Chord Add and
  // Delete are shown only on Chords. Discard and Save are shown only when the
  // draft is dirty (refreshChrome). Zoom sizes the textarea in em from the
  // same --zoom as the sheet.
  // mode is "text" or "chords" (only looked at when on is true).
  function setEditingState(on, mode) {
    var chords = on && mode === "chords";
    var lyrics = on && !chords;
    // While the lyrics are edited, the textarea holds the same words as the
    // sheet under it, and has the label "Song text". A screen reader would
    // read the song twice, so only the textarea is left for it. On Chords the
    // sheet is what is used, so it stays, and can be reached with the Tab key.
    if (lyrics) {
      sheet.setAttribute("aria-hidden", "true");
    } else {
      sheet.removeAttribute("aria-hidden");
    }
    if (chords) {
      sheet.tabIndex = 0;
      sheet.setAttribute("role", "application");
      sheet.setAttribute("aria-label", "Song chords");
    } else {
      sheet.removeAttribute("tabindex");
      sheet.removeAttribute("role");
      sheet.removeAttribute("aria-label");
    }
    copyActions.hidden = false;
    copySeparator.hidden = false;
    transposeActions.hidden = !chords;
    transposeSeparator.hidden = !chords;
    transposeDown.disabled = !on;
    transposeUp.disabled = !on;
    segmentChords.setAttribute("aria-pressed", chords ? "true" : "false");
    segmentLyrics.setAttribute("aria-pressed", lyrics ? "true" : "false");
    chordActions.hidden = !chords;
    undoActions.hidden = false;
    sheetWrap.classList.toggle("editing", !!on);
    sheetWrap.classList.toggle("chord-mode", chords);
    editor.hidden = !lyrics;
    layoutToolbar();
  }

  // MIRRORED UI: softchord_toolbar.py (rowWidth, widestRowWidth) wraps the
  // same way; viewer.css describes the layouts. The width is the widest
  // segment with every group shown, so it does not depend on the open
  // segment and switching does not move the rows.
  var TOOLBAR_TITLE_MIN = 60; // the title keeps at least this next to the buttons
  var toolbarModes = [
    // Chords with Transpose, chord buttons, and Discard and Save: every button.
    function () { return true; },
  ];

  // The widest mode's buttons on one row, in the layout the class names give.
  function widestToolbarRow(toolbar, narrow) {
    toolbar.classList.toggle("narrow", narrow);
    toolbar.classList.add("measuring");
    var style = getComputedStyle(toolbarActions);
    var gap = parseFloat(style.columnGap) || 0;
    var items = Array.prototype.filter.call(toolbarActions.children, function (el) {
      return !el.classList.contains("tool-break");
    }).map(function (el) {
      var box = getComputedStyle(el);
      return {
        el: el,
        separator: el.classList.contains("tool-sep"),
        width: box.display === "none" ? 0 : el.getBoundingClientRect().width +
          (parseFloat(box.marginLeft) || 0) + (parseFloat(box.marginRight) || 0),
      };
    });
    toolbar.classList.remove("measuring");
    var widest = 0;
    toolbarModes.forEach(function (shows) {
      var x = 0;
      var groups = 0;
      var separator = null;
      items.forEach(function (item) {
        if (!shows(item.el)) {
          return;
        }
        if (item.separator) {
          // Drawn only between two groups.
          separator = groups && item.width ? item : null;
          return;
        }
        if (separator) {
          x += separator.width + gap;
          separator = null;
        }
        x += (groups ? gap : 0) + item.width;
        groups++;
      });
      widest = Math.max(widest, x);
    });
    return widest;
  }

  // One row with Back and the title when the widest mode's buttons fit there;
  // else Back and the title above rows of buttons, all on one row when they fit,
  // else with the edit groups starting the next row (viewer.css).
  function layoutToolbar() {
    var toolbar = toolbarActions.parentElement;
    if (!toolbar || songView.hidden || toolbarActions.hidden || !toolbar.clientWidth) {
      return;
    }
    var back = document.getElementById("back");
    var row = getComputedStyle(toolbar);
    toolbar.classList.remove("edit-row");
    var wide = widestToolbarRow(toolbar, false);
    var beside = toolbar.clientWidth - parseFloat(row.paddingLeft) - parseFloat(row.paddingRight) -
      (back ? back.getBoundingClientRect().width : 0) - 2 * (parseFloat(row.columnGap) || 0) -
      TOOLBAR_TITLE_MIN;
    if (wide <= beside) {
      return;
    }
    var narrow = widestToolbarRow(toolbar, true);
    row = getComputedStyle(toolbar);
    var full = toolbar.clientWidth - parseFloat(row.paddingLeft) - parseFloat(row.paddingRight);
    toolbar.classList.toggle("edit-row", narrow > full + 0.5);
  }

  // The song line at the top of the song area, and how far its top edge is from
  // the top of the area (negative when it is cut off). Opening or leaving the
  // editor changes the height of the lines (every line gets room for chords while
  // editing), so the area is scrolled back to put this line where it was.
  function topLine() {
    var base = sheetScroll.getBoundingClientRect().top;
    var rows = sheet.children;
    for (var i = 0; i < rows.length; i++) {
      var rect = rows[i].getBoundingClientRect();
      if (rect.bottom > base + 0.5) {
        return { index: i, offset: rect.top - base };
      }
    }
    return null;
  }

  function scrollToLine(anchor) {
    var rows = sheet.children;
    if (!anchor || !rows.length) {
      return;
    }
    var row = rows[Math.min(anchor.index, rows.length - 1)];
    var base = sheetScroll.getBoundingClientRect().top;
    sheetScroll.scrollTop += row.getBoundingClientRect().top - base - anchor.offset;
  }

  // UTF-16 offset in the text of the start of its line number (the textarea's unit).
  function lineStartOffset(text, lineIndex) {
    var offset = 0;
    for (var i = 0; i < lineIndex; i++) {
      var next = text.indexOf("\n", offset);
      if (next < 0) {
        break;
      }
      offset = next + 1;
    }
    return offset;
  }

  // The note and Reset follow the same rule: a whole octave (12) shows the
  // same chords, so it counts as not transposed. Save and Discard show only
  // while the draft differs from the last save. The note stays when this page
  // is holding a copy the file does not have, and while the draft is dirty.
  function refreshChrome() {
    if (openId == null) {
      return;
    }
    var source;
    try {
      source = openSource();
    } catch (error) {
      return;
    }
    var chordList = draft ? draft.chords : source.chords;
    var transposed = SongTranspose.changesChords(chordList, steps);
    var savedEdit = keptEdits[openId];
    var dirty = draftChanged();
    updateSongbookChrome({
      pageTitle: source.title,
      showPersistNote: !!(transposed || savedEdit || dirty),
    });
    transposeReset.disabled = !transposed;
    var finishHidden = !dirty;
    if (editActions.hidden !== finishHidden) {
      editActions.hidden = finishHidden;
      layoutToolbar();
    }
    chordMode.updateButtons();
  }

  function showDraft(mode, anchor) {
    setEditingState(true, mode);
    if (mode === "chords") {
      chordMode.enter();
      paintDraft(draft.text, draft.chords);
      scrollToLine(anchor);
      sheet.focus({ preventScroll: true });
      return;
    }
    editor.value = draft.text;
    paintDraft(draft.text, draft.chords);
    editor.focus({ preventScroll: true });
    // The caret starts on the first line that shows, not at the top of the song.
    var caret = lineStartOffset(draft.text, anchor ? anchor.index : 0);
    editor.setSelectionRange(caret, caret);
    scrollToLine(anchor);
  }

  function beginDraft(mode) {
    var source = openSource();
    var normal = SongTextEdit.normalizeSong(source.text, source.chords);
    draft = {
      mode: mode === "text" ? "text" : "chords",
      text: normal.text,
      chords: normal.chords,
      // What the edit started from. Differing from this, or from savedSteps, asks
      // before the song is left (see draftChanged).
      start: { text: normal.text, chords: cloneChords(normal.chords) },
      history: [{ text: normal.text, chords: cloneChords(normal.chords) }],
      index: 0,
    };
    composing = false;
    showDraft(draft.mode, null);
    refreshChrome();
    fitToWidth();
  }

  // Chords and Lyrics are one draft. Flipping does not ask and does not drop
  // Undo. Clicking the segment that is already open only puts the keyboard there.
  function selectSegment(mode) {
    if (mode !== "text" && mode !== "chords") {
      mode = "chords";
    }
    if (openId == null) {
      return;
    }
    if (!draft) {
      beginDraft(mode);
      return;
    }
    if (draft.mode === mode) {
      (mode === "text" ? editor : sheet).focus({ preventScroll: true });
      return;
    }
    if (draft.mode === "text" && composing) {
      // Ctrl/Cmd+K during an IME composition: keep what was composed as one
      // edit, and stop waiting for a compositionend, which may never reach
      // this page once the editor is hidden.
      composing = false;
      commitEdit("insertCompositionText");
    }
    var anchor = topLine();
    if (draft.mode === "chords") {
      chordMode.leave();
    }
    draft.mode = mode;
    showDraft(mode, anchor);
    refreshChrome();
  }

  function clearDraft() {
    draft = null;
    composing = false;
    chordMode.leave();
    setEditingState(false, null);
    editor.value = "";
  }

  // Save writes the draft into this page's memory and stays in edit, on Chords.
  // The songbook file is not written.
  function saveDraft() {
    if (!draft || openId == null) {
      return;
    }
    var wasDirty = draftChanged();
    var anchor = topLine();
    var original = Songbook.source(openId);
    var normal = SongTextEdit.normalizeSong(original.text, original.chords);
    // A chord past the end of the text is dropped by the first edit (see
    // SongTextEdit.moveChords). Typing a letter and deleting it again still
    // differs from the file, so the note stays. That is as it should be.
    var textSame = draft.text === normal.text && sameChords(draft.chords, normal.chords);
    var moved = steps !== 0 && SongTranspose.changesChords(draft.chords, steps);
    if (textSame && !moved) {
      delete keptEdits[openId];
    } else {
      keptEdits[openId] = {
        text: draft.text,
        chords: cloneChords(draft.chords),
        steps: steps,
      };
    }
    savedSteps = steps;
    draft.start = { text: draft.text, chords: cloneChords(draft.chords) };
    draft.history = [{ text: draft.text, chords: cloneChords(draft.chords) }];
    draft.index = 0;
    if (draft.mode === "chords") {
      chordMode.leave();
    }
    draft.mode = "chords";
    showDraft("chords", anchor);
    refreshChrome();
    if (wasDirty) {
      showToast("Saved");
    }
  }

  // Discard reloads the last save and stays in edit, on the same segment.
  function discardDraft() {
    if (!draft) {
      return;
    }
    var mode = draft.mode === "text" ? "text" : "chords";
    var anchor = topLine();
    steps = savedSteps;
    draft.text = draft.start.text;
    draft.chords = cloneChords(draft.start.chords);
    draft.history = [{ text: draft.text, chords: cloneChords(draft.chords) }];
    draft.index = 0;
    draft.mode = mode;
    if (mode === "chords") {
      chordMode.leave();
    }
    showDraft(mode, anchor);
    refreshChrome();
  }

  function finish(save) {
    if (save) {
      saveDraft();
    } else {
      discardDraft();
    }
  }

  // True when the draft is not the last save, or the song is transposed from
  // the key that was kept. Undoing back to that baseline is not a change.
  function draftChanged() {
    return stepsChanged() ||
      (!!draft && (draft.text !== draft.start.text || !sameChords(draft.chords, draft.start.chords)));
  }

  // Leaving the song after asking: the unsaved draft goes. A Save already
  // stored in keptEdits stays for this page visit.
  function dropChanges() {
    steps = savedSteps;
    clearDraft();
  }

  var leaveDialog = document.getElementById("leave-confirm");
  var leaveProceed = null;

  // Runs proceed now, or, when the draft is dirty, after asking.
  // Cancel (also Escape) leaves the draft as it is. Escape outside this
  // dialog never discards and never leaves the song.
  function askBeforeLeaving(proceed) {
    if (!draftChanged()) {
      proceed();
      return;
    }
    if (typeof leaveDialog.showModal !== "function") {
      if (window.confirm("Discard changes?\nYour changes will be lost if you don\u2019t save them.")) {
        proceed();
      }
      return;
    }
    leaveProceed = proceed;
    var title = songTitle.textContent;
    document.getElementById("leave-confirm-title").textContent = title
      ? "Do you want to save the changes you made to \u201c" + title + "\u201d?"
      : "Do you want to save the changes you made?";
    if (!leaveDialog.open) {
      leaveDialog.showModal();
    }
  }

  document.getElementById("leave-confirm-keep").addEventListener("click", function () {
    leaveProceed = null;
    leaveDialog.close();
  });

  // Save keeps the edit and the transpose for this run (as the toolbar's Save
  // does), then leaves.
  document.getElementById("leave-confirm-save").addEventListener("click", function () {
    var proceed = leaveProceed;
    leaveProceed = null;
    leaveDialog.close();
    finish(true);
    if (proceed) {
      proceed();
    }
  });

  document.getElementById("leave-confirm-discard").addEventListener("click", function () {
    var proceed = leaveProceed;
    leaveProceed = null;
    leaveDialog.close();
    if (proceed) {
      proceed();
    }
  });

  // The close event comes later, as a task: by then the dialog may have been
  // asked again (Keep, then another song at once), and that question stays.
  leaveDialog.addEventListener("close", function () {
    if (!leaveDialog.open) {
      leaveProceed = null;
    }
  });

  function forgetOpenSong() {
    savedSteps = 0;
    clearDraft();
  }

  // The index of the snapshot with this text, nearest to the current one and
  // looking only in the direction Undo or Redo went. -1 when there is none.
  function snapshotWith(text, direction) {
    for (var i = draft.index + direction; i >= 0 && i < draft.history.length; i += direction) {
      if (draft.history[i].text === text) {
        return i;
      }
    }
    return -1;
  }

  // The text the textarea holds now has become the draft's text.
  function commitEdit(inputType) {
    var text = editor.value;
    if (!draft || draft.mode !== "text" || text === draft.text) {
      return;
    }
    var chords = null;
    if (inputType === "historyUndo" || inputType === "historyRedo") {
      var found = snapshotWith(text, inputType === "historyUndo" ? -1 : 1);
      if (found >= 0) {
        draft.index = found;
        chords = cloneChords(draft.history[found].chords);
      }
    }
    if (chords === null) {
      // A normal edit, or an undo past the oldest snapshot kept (SongTextEdit.HISTORY_LIMIT):
      // the chords follow their letters, and this is the newest snapshot.
      chords = SongTextEdit.moveChords(draft.chords, draft.text, text);
      draft.index = SongTextEdit.pushSnapshot(draft.history, draft.index,
        { text: text, chords: cloneChords(chords) });
    }
    draft.text = text;
    draft.chords = chords;
    paintDraft(text, chords);
    refreshChrome();
  }

  editor.addEventListener("input", function (event) {
    if (!draft || draft.mode !== "text") {
      return;
    }
    if (composing || event.isComposing) {
      // Show the letters being composed, with the chords as they would move
      // from the text before the composition began. The snapshot waits for
      // compositionend.
      paintDraft(editor.value, SongTextEdit.moveChords(draft.chords, draft.text, editor.value));
      return;
    }
    commitEdit(event.inputType);
  });

  editor.addEventListener("compositionstart", function () {
    composing = true;
  });

  editor.addEventListener("compositionend", function () {
    composing = false;
    commitEdit("insertCompositionText");
  });

  // On a Mac the shortcut is shown as ⌘K / ⌘L. Ctrl+K and Ctrl+L are kept in
  // the title everywhere else. The keys are handled below and preventDefault
  // while a song is open, so the browser's own use of them is skipped when
  // the page receives the key.
  if (/Mac|iPhone|iPad/.test(navigator.platform || "") || /Mac|iPhone|iPad/.test(navigator.userAgent)) {
    [segmentChords, segmentLyrics].forEach(function (button) {
      if (button.title) {
        button.title = button.title.replace("Ctrl+", "\u2318");
      }
    });
  }
  segmentLyrics.addEventListener("click", function () { selectSegment("text"); });
  segmentChords.addEventListener("click", function () { selectSegment("chords"); });
  saveButton.addEventListener("click", function () { finish(true); });
  discardButton.addEventListener("click", function () { finish(false); });
  window.addEventListener("resize", function () {
    layoutToolbar();
    if (draft && draft.mode === "text") {
      sizeEditor();
    }
    // Turning a phone or resizing the window: fit the song again, from the
    // zoom the user chose, so it can also grow back.
    if (!songZoomed && fitPercent !== null) {
      fitPercent = null;
      applyZoom();
    }
    fitToWidth();
  });

  function taggedSongHash() {
    return /^#\/e\/(\d+)\/song\/(\d+)$/.exec(location.hash);
  }

  function untaggedSongHash() {
    return /^#\/song\/(\d+)$/.exec(location.hash);
  }

  // A song route from an earlier songbook. Untagged #/song/<id> is epoch 0.
  function staleSongHash() {
    var tagged = taggedSongHash();
    if (tagged) {
      return Number(tagged[1]) !== songbookEpoch;
    }
    return !!(untaggedSongHash() && songbookEpoch !== 0);
  }

  function songIdFromHash() {
    var tagged = taggedSongHash();
    if (tagged) {
      if (Number(tagged[1]) !== songbookEpoch) {
        return null;
      }
      return Number(tagged[2]);
    }
    var match = untaggedSongHash();
    if (match && songbookEpoch === 0) {
      return Number(match[1]);
    }
    return null;
  }

  function showFromHash() {
    if (staleSongHash()) {
      if (draftChanged()) {
        var wantedList = listAddress();
        history.replaceState(null, "", location.pathname + location.search + (openSongHash || ("#/song/" + openId)));
        askBeforeLeaving(function () {
          dropChanges();
          history.replaceState({ epoch: songbookEpoch }, "", wantedList);
          showFromHash();
        });
        return;
      }
      history.replaceState({ epoch: songbookEpoch }, "", listAddress());
    }
    var id = songIdFromHash();
    if (draftChanged() && id !== openId) {
      // The address already changed (the browser's Back or Forward, or a typed
      // address), so put it back, and go there only if the edits are discarded.
      var wanted = location.hash;
      history.replaceState(null, "", location.pathname + location.search + (openSongHash || ("#/song/" + openId)));
      askBeforeLeaving(function () {
        dropChanges();
        location.hash = wanted;
      });
      return;
    }
    menu.hidden = true;
    closeSongbookMenu();
    if (id == null) {
      openId = null;
      steps = 0;
      forgetOpenSong();
      listView.hidden = false;
      songView.hidden = true;
      updateSongbookChrome({ pageTitle: "SoftChord" });
      paintList();
      return;
    }
    openSongHash = location.hash;
    if (openId !== id) {
      openId = id;
      var kept = keptEdits[id];
      steps = kept ? kept.steps : 0;
      savedSteps = steps;
      songZoomed = false;
      fitPercent = null;
      applyZoom();
      clearDraft();
      sheetScroll.scrollTop = 0;
      sheetScroll.scrollLeft = 0;
    }
    listView.hidden = true;
    songView.hidden = false;
    layoutToolbar();
    // The address of the song that is being edited again (#/song/01 is song 1):
    // painting the song now would put the saved text over the sheet while the
    // textarea still holds the draft. The edit goes on as it was.
    if (draft) {
      return;
    }
    paintSong();
  }

  search.addEventListener("input", paintList);
  search.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      search.blur();
    }
  });

  songList.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (!button) {
      return;
    }
    location.hash = songHash(button.dataset.id);
  });

  // TODO: Open this menu on a long press. The open song has toolbar buttons.
  songList.addEventListener("contextmenu", function (event) {
    var button = event.target.closest("button");
    if (!button) {
      return;
    }
    event.preventDefault();
    menuSongId = Number(button.dataset.id);
    menu.hidden = false;
    menu.style.left = event.clientX + "px";
    menu.style.top = event.clientY + "px";
    var rect = menu.getBoundingClientRect();
    if (rect.right > window.innerWidth) {
      menu.style.left = Math.max(8, window.innerWidth - rect.width - 8) + "px";
    }
    if (rect.bottom > window.innerHeight) {
      menu.style.top = Math.max(8, window.innerHeight - rect.height - 8) + "px";
    }
  });

  menu.addEventListener("click", function (event) {
    var action = event.target.closest("button");
    if (!action || menuSongId == null) {
      return;
    }
    menu.hidden = true;
    var done;
    try {
      done = copyText(textForSong(menuSongId, action.dataset.action === "chords"));
    } catch (error) {
      done = Promise.reject(error);
    }
    done.catch(function (error) {
      notify("Could not copy the song", String(error.message || error));
    });
  });

  document.addEventListener("click", function (event) {
    if (!menu.hidden && !menu.contains(event.target)) {
      menu.hidden = true;
    }
    if (songbookMenu && !songbookMenu.hidden && !songbookMenu.contains(event.target)) {
      closeSongbookMenu();
    }
    if (accountMenu && !accountMenu.hidden && !accountMenu.contains(event.target)) {
      closeAccountMenu();
    }
  });

  if (songbookMenuButton) {
    songbookMenuButton.addEventListener("click", function (event) {
      event.stopPropagation();
      closeAccountMenu();
      if (songbookMenu.hidden) {
        openSongbookMenu();
      } else {
        closeSongbookMenu();
      }
    });
  }

  if (songbookMenu) {
    songbookMenu.addEventListener("click", function (event) {
      var button = event.target.closest("button");
      if (!button || !button.dataset.action) {
        return;
      }
      if (button.dataset.action === "open-file") {
        requestOpenSongbookFile();
        return;
      }
      var note = NOT_AVAILABLE[button.dataset.action];
      if (!note) {
        return;
      }
      closeSongbookMenu();
      notify(note[0], note[1]);
    });
  }

  // API origin: window.SOFTCHORD_API_ORIGIN when it is non-empty, otherwise
  // <meta name="softchord-api-origin">. config.js leaves the window value
  // empty so a meta tag can still set it. The value is used only when it
  // equals location.origin. Anything else makes no auth request.
  function readConfiguredOrigin() {
    if (location.protocol === "file:") {
      return "";
    }
    var raw = "";
    if (typeof window.SOFTCHORD_API_ORIGIN === "string" && window.SOFTCHORD_API_ORIGIN.trim()) {
      raw = window.SOFTCHORD_API_ORIGIN.trim();
    } else {
      var meta = document.querySelector('meta[name="softchord-api-origin"]');
      if (meta && meta.content && meta.content.trim()) {
        raw = meta.content.trim();
      }
    }
    if (!raw) {
      return "";
    }
    try {
      var url = new URL(raw);
      if ((url.protocol !== "http:" && url.protocol !== "https:") || url.username || url.password) {
        return "";
      }
      return url.origin;
    } catch (error) {
      return "";
    }
  }

  function configuredApiOrigin() {
    var origin = readConfiguredOrigin();
    if (!origin || origin !== location.origin) {
      return "";
    }
    return origin;
  }

  // Null when sign-in may call the API. Otherwise the notice to show, and
  // the caller must not fetch.
  function signInBlockedNotice() {
    var origin = readConfiguredOrigin();
    if (!origin) {
      return NOT_CONFIGURED;
    }
    if (origin !== location.origin) {
      return NOT_SAME_ORIGIN;
    }
    return null;
  }

  function normalizeEmail(value) {
    var email = String(value || "").trim().toLowerCase();
    if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/u.test(email)) {
      return "";
    }
    return email;
  }

  function showAuthError(el, text) {
    if (!el) {
      return;
    }
    el.textContent = text || "";
    el.hidden = !text;
  }

  function verifierPair() {
    var bytes = new Uint8Array(32);
    crypto.getRandomValues(bytes);
    var binary = "";
    for (var i = 0; i < bytes.length; i++) {
      binary += String.fromCharCode(bytes[i]);
    }
    var verifier = btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
    return crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)).then(function (digest) {
      var hashBytes = new Uint8Array(digest);
      var hash = "";
      for (var j = 0; j < hashBytes.length; j++) {
        hash += hashBytes[j].toString(16).padStart(2, "0");
      }
      return { verifier: verifier, hash: hash };
    });
  }

  function closeAccountMenu() {
    if (accountMenu) {
      accountMenu.hidden = true;
    }
    if (signInButton && accountEmail) {
      signInButton.setAttribute("aria-expanded", "false");
    }
  }

  function openAccountMenu() {
    if (!accountMenu || !signInButton) {
      return;
    }
    closeSongbookMenu();
    if (menu) {
      menu.hidden = true;
    }
    accountMenu.hidden = false;
    signInButton.setAttribute("aria-expanded", "true");
    var rect = signInButton.getBoundingClientRect();
    accountMenu.style.top = (rect.bottom + 4) + "px";
    accountMenu.style.left = "0px";
    var box = accountMenu.getBoundingClientRect();
    var left = rect.right - box.width;
    accountMenu.style.left = Math.max(8, Math.min(left, window.innerWidth - box.width - 8)) + "px";
    box = accountMenu.getBoundingClientRect();
    if (box.bottom > window.innerHeight - 8) {
      accountMenu.style.top = Math.max(8, rect.top - box.height - 4) + "px";
    }
  }

  function renderAccount() {
    var offline = navigator.onLine === false;
    var signedIn = !!accountEmail;
    if (signInOffline) {
      signInOffline.hidden = signedIn || !offline;
    }
    if (!signInButton) {
      return;
    }
    if (signedIn) {
      signInButton.disabled = false;
      signInButton.textContent = accountEmail;
      signInButton.title = accountEmail;
      signInButton.setAttribute("aria-haspopup", "menu");
      signInButton.setAttribute("aria-controls", "account-menu");
      if (!signInButton.hasAttribute("aria-expanded")) {
        signInButton.setAttribute("aria-expanded", "false");
      }
      signInButton.removeAttribute("aria-describedby");
      return;
    }
    closeAccountMenu();
    signInButton.textContent = "Sign in";
    signInButton.removeAttribute("title");
    signInButton.removeAttribute("aria-haspopup");
    signInButton.removeAttribute("aria-controls");
    signInButton.removeAttribute("aria-expanded");
    signInButton.disabled = offline;
    if (offline && signInOffline) {
      signInButton.setAttribute("aria-describedby", "sign-in-offline");
    } else {
      signInButton.removeAttribute("aria-describedby");
    }
  }

  function resetSignInPanel() {
    if (signInRequest) {
      signInRequest.hidden = false;
    }
    if (signInCheck) {
      signInCheck.hidden = true;
    }
    showAuthError(signInError, "");
    showAuthError(signInCheckError, "");
    if (signInPanel) {
      signInPanel.setAttribute("aria-labelledby", "sign-in-title");
    }
    if (signInSend) {
      signInSend.disabled = navigator.onLine === false;
    }
    if (signInResend) {
      signInResend.disabled = navigator.onLine === false;
    }
  }

  function showCheckEmail(email) {
    pendingEmail = email;
    if (signInAddress) {
      signInAddress.textContent = email;
    }
    if (signInRequest) {
      signInRequest.hidden = true;
    }
    if (signInCheck) {
      signInCheck.hidden = false;
    }
    showAuthError(signInCheckError, "");
    if (signInPanel) {
      signInPanel.setAttribute("aria-labelledby", "sign-in-check-title");
    }
    if (signInResend) {
      signInResend.disabled = navigator.onLine === false;
    }
  }

  function openSignInPanel() {
    if (!signInPanel || typeof signInPanel.showModal !== "function") {
      notify(NOT_CONFIGURED[0], NOT_CONFIGURED[1]);
      return;
    }
    closeSongbookMenu();
    closeAccountMenu();
    resetSignInPanel();
    if (!signInPanel.open) {
      signInPanel.showModal();
    }
    if (signInEmail) {
      signInEmail.focus();
    }
  }

  function postLink(email, errorEl, button) {
    var blocked = signInBlockedNotice();
    if (blocked) {
      if (signInPanel && signInPanel.open) {
        signInPanel.close();
      }
      notify(blocked[0], blocked[1]);
      return;
    }
    if (navigator.onLine === false) {
      showAuthError(errorEl, "Offline");
      return;
    }
    var origin = configuredApiOrigin();
    var ticket = ++linkRequest;
    if (button) {
      button.disabled = true;
    }
    showAuthError(errorEl, "");
    verifierPair().then(function (pair) {
      return fetch(origin + "/api/auth/request-link", {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          email: email,
          client: "web",
          verifier: pair.verifier,
          verifier_hash: pair.hash,
        }),
      });
    }).then(function (response) {
      if (ticket !== linkRequest) {
        return;
      }
      if (response.status === 200) {
        showCheckEmail(email);
        return;
      }
      showAuthError(errorEl, response.status === 400
        ? "That email address is not valid."
        : "Could not sign in.");
    }).catch(function () {
      if (ticket !== linkRequest) {
        return;
      }
      showAuthError(errorEl, "Could not reach the server.");
    }).then(function () {
      if (button && ticket === linkRequest) {
        button.disabled = navigator.onLine === false;
      }
    });
  }

  function submitSignInEmail() {
    var email = normalizeEmail(signInEmail && signInEmail.value);
    if (!email) {
      showAuthError(signInError, "That email address is not valid.");
      return;
    }
    postLink(email, signInError, signInSend);
  }

  function applySignedOut() {
    meRequest += 1;
    accountEmail = null;
    closeAccountMenu();
    renderAccount();
  }

  var lastVisibleRefresh = 0;

  function refreshMe() {
    var origin = configuredApiOrigin();
    if (!origin) {
      return;
    }
    var ticket = ++meRequest;
    fetch(origin + "/api/me", {
      method: "GET",
      credentials: "include",
      cache: "no-store",
    }).then(function (response) {
      if (ticket !== meRequest) {
        return null;
      }
      if (response.status !== 200) {
        accountEmail = null;
        renderAccount();
        return null;
      }
      return response.json();
    }).then(function (body) {
      if (!body || ticket !== meRequest) {
        return;
      }
      if (typeof body.email === "string" && body.email) {
        accountEmail = body.email;
        if (signInPanel && signInPanel.open) {
          signInPanel.close();
        }
      } else {
        accountEmail = null;
      }
      renderAccount();
    }).catch(function () {
      if (ticket !== meRequest) {
        return;
      }
      renderAccount();
    });
  }

  function signOutMessage(status) {
    if (status === 400) {
      return "The sign-out request was not accepted.";
    }
    if (status === 403) {
      return "Sign-out was refused.";
    }
    if (status >= 400 && status < 500) {
      return "The server rejected sign-out.";
    }
    if (status >= 500) {
      return "The server had an error.";
    }
    return "The server could not be reached.";
  }

  // Focus and visibility can fire together. Share one check, at most every 5 seconds.
  function refreshMeIfVisible() {
    var now = Date.now();
    if (now - lastVisibleRefresh < 5000) {
      return;
    }
    lastVisibleRefresh = now;
    refreshMe();
  }

  function signOut(path) {
    var origin = configuredApiOrigin();
    closeAccountMenu();
    if (!origin) {
      applySignedOut();
      return;
    }
    fetch(origin + path, {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: { "content-type": "application/json" },
      body: "{}",
    }).then(function (response) {
      if (response.status === 200 || response.status === 401) {
        applySignedOut();
        return;
      }
      notify("Could not sign out", signOutMessage(response.status));
    }).catch(function () {
      notify("Could not sign out", "The server could not be reached.");
    });
  }

  if (signInButton) {
    signInButton.addEventListener("click", function (event) {
      event.stopPropagation();
      if (accountEmail) {
        if (accountMenu && !accountMenu.hidden) {
          closeAccountMenu();
        } else {
          openAccountMenu();
        }
        return;
      }
      var blocked = signInBlockedNotice();
      if (blocked) {
        notify(blocked[0], blocked[1]);
        return;
      }
      if (navigator.onLine === false || signInButton.disabled) {
        return;
      }
      openSignInPanel();
    });
  }

  if (signInForm) {
    signInForm.addEventListener("submit", function (event) {
      event.preventDefault();
      submitSignInEmail();
    });
  }

  if (signInPanel) {
    // A real close() removes open before the event. Ignore a close event that
    // arrives while the dialog is still open; it would wipe Check your email.
    signInPanel.addEventListener("close", function () {
      if (signInPanel.open) {
        return;
      }
      linkRequest += 1;
      resetSignInPanel();
    });
    var signInCancel = document.getElementById("sign-in-cancel");
    var signInCheckCancel = document.getElementById("sign-in-check-cancel");
    if (signInCancel) {
      signInCancel.addEventListener("click", function () {
        signInPanel.close();
      });
    }
    if (signInCheckCancel) {
      signInCheckCancel.addEventListener("click", function () {
        signInPanel.close();
      });
    }
  }

  if (signInResend) {
    signInResend.addEventListener("click", function () {
      if (!pendingEmail) {
        return;
      }
      postLink(pendingEmail, signInCheckError, signInResend);
    });
  }

  if (accountMenu) {
    accountMenu.addEventListener("click", function (event) {
      var button = event.target.closest("button");
      if (button && button.id === "sign-out") {
        signOut("/api/auth/logout");
      } else if (button && button.id === "sign-out-all") {
        if (!window.confirm("Sign out of SoftChord on all your devices?")) {
          return;
        }
        signOut("/api/auth/logout-all");
      }
    });
  }

  window.addEventListener("offline", renderAccount);
  window.addEventListener("online", function () {
    renderAccount();
    refreshMe();
  });
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      refreshMeIfVisible();
    }
  });
  window.addEventListener("focus", refreshMeIfVisible);
  renderAccount();
  refreshMe();

  if (songbookFile) {
    songbookFile.addEventListener("change", function () {
      var file = songbookFile.files && songbookFile.files[0];
      songbookFile.value = "";
      openSongbookFile(file);
    });
  }

  document.getElementById("back").addEventListener("click", function () {
    askBeforeLeaving(function () {
      dropChanges();
      location.hash = "#/";
    });
  });

  copyTextButton.addEventListener("click", function () {
    copyShownText(false, "Copied song text");
  });

  copyChordsButton.addEventListener("click", function () {
    copyShownText(true, "Copied song text with chords");
  });

  copyImageButton.addEventListener("click", copyShownImage);

  zoomOutButton.addEventListener("click", function () { zoomBy(-1); });

  zoomResetButton.addEventListener("click", resetZoom);

  // The browser's print dialog also offers "Save as PDF". What is printed is
  // decided by the @media print rules in viewer.css (the song as shown, with its
  // current transpose, at a fixed size that ignores the on-screen zoom).
  printButton.addEventListener("click", function () {
    window.print();
  });

  zoomInButton.addEventListener("click", function () { zoomBy(1); });

  transposeDown.addEventListener("click", function () {
    steps -= 1;
    paintSong();
  });

  transposeUp.addEventListener("click", function () {
    steps += 1;
    paintSong();
  });

  transposeReset.addEventListener("click", function () {
    // paintSong dims the button when nothing is changed (see changesChords).
    if (transposeReset.disabled) {
      return;
    }
    steps = 0;
    paintSong();
    showToast("Transpose reset");
  });

  function textForSong(id, includeChords) {
    if (id === openId && draft) {
      return SongText.render(draft.text, SongTranspose.shifted(draft.chords, steps), includeChords);
    }
    var kept = keptEdits[id];
    if (kept) {
      return SongText.render(kept.text, SongTranspose.shifted(kept.chords, kept.steps || 0), includeChords);
    }
    return Songbook.songText(id, includeChords);
  }

  function chordEntryOpen() {
    var entry = document.getElementById("chord-entry");
    return !!(entry && !entry.hidden);
  }

  document.addEventListener("keydown", function (event) {
    var key = event.key;
    // Ctrl/Cmd+K and Ctrl/Cmd+L select the segment. They are also browser
    // shortcuts (search field, address bar). preventDefault while a song is
    // open, which is when this page can receive the key. On the song list
    // they are left to the browser.
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey &&
        !event.isComposing && event.keyCode !== 229 &&
        !notice.open && !leaveDialog.open && !chordEntryOpen() && !songView.hidden && openId != null) {
      if (key === "k" || key === "K") {
        event.preventDefault();
        selectSegment("chords");
        return;
      }
      if (key === "l" || key === "L") {
        event.preventDefault();
        selectSegment("text");
        return;
      }
    }
    if (key !== "Escape") {
      return;
    }
    // Escape closes the notice dialog itself. It must not also change the song.
    // The same for the dialog that asks before leaving: Escape is Cancel.
    if (event.defaultPrevented || notice.open || leaveDialog.open || (signInPanel && signInPanel.open)) {
      return;
    }
    if (accountMenu && !accountMenu.hidden) {
      closeAccountMenu();
      return;
    }
    if (songbookMenu && !songbookMenu.hidden) {
      closeSongbookMenu();
      return;
    }
    if (!menu.hidden) {
      menu.hidden = true;
      return;
    }
    if (songView.hidden || !draft) {
      return;
    }
    // Clears a text selection, or on Chords cancels a drag else clears the
    // chord selection. It never discards the draft and never leaves the song.
    event.preventDefault();
    if (draft.mode === "chords") {
      chordMode.onEscape();
      return;
    }
    if (editor.selectionStart !== editor.selectionEnd) {
      var at = editor.selectionEnd;
      editor.setSelectionRange(at, at);
    }
  });

  window.segmentForOpen = segmentForOpen;
  applyZoom();
  window.addEventListener("hashchange", showFromHash);
  showListMessage("Opening songbook…", false);
  Songbook.load(currentSongbook.url).then(function (bytes) {
    activeSongbook = rememberSongbook(currentSongbook.displayName, bytes, currentSongbook.url);
    allTitles = Songbook.titles();
    loadError = null;
    showListMessage("", false);
    updateSongbookChrome();
    renderSongbookMenu();
    showFromHash();
    if (songIdFromHash() == null) {
      search.focus();
    }
  }).catch(function (error) {
    loadError = String(error.message || error);
    showFromHash();
  });
})();
