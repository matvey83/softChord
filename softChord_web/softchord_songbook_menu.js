// The songbook ▾ menu in the song list header, and opening songbooks: the
// demo and every file opened this visit (kept in memory, oldest first), the
// Open Songbook File… picker, and the not-available notices for Download,
// Rename, Delete and Share.
//
// viewer.js owns the songbook that is shown (the list, the song addresses and
// their epoch, session edits) and gives this file what it needs through the
// host object of create(). Opening a songbook here only reads its bytes into
// Songbook (songbook.js); host.activateSongbook then makes it the one shown.
//
// host:
//   songMenu                    the song list's right-click menu (closed when this opens)
//   notify(title, message)      the notice dialog
//   askBeforeLeaving(proceed)   Save / Don't Save / Cancel for a dirty draft
//   hideToast()                 clears the Saved toast
//   activateSongbook(entry)     shows an opened songbook's list
//   closeAccountMenu()          closes the account menu
//
// create() returns {render, close, rememberFirst}.

(function (root) {
  function create(host) {
    var menu = host.songMenu;
    var notify = host.notify;
    var askBeforeLeaving = host.askBeforeLeaving;
    var hideToast = host.hideToast;
    var closeAccountMenu = host.closeAccountMenu;

    // Demo plus every file opened this visit, oldest first. Each entry keeps
    // its bytes so switching reloads the list from memory.
    var sessionSongbooks = [];
    var activeSongbook = null;
    // Latest open or switch. A slower file read that finishes later is ignored.
    var songbookRequest = 0;
    // Over 50 MB (1024-based) is refused before the file is read.
    var MAX_SONGBOOK_BYTES = 50 * 1024 * 1024;

    var songbookMenuButton = document.getElementById("songbook-menu-button");
    var songbookMenu = document.getElementById("songbook-menu");
    var songbookMenuList = document.getElementById("songbook-menu-list");
    var songbookFile = document.getElementById("songbook-file");

    // Download, Rename, Delete and Share still need a later update. One OK
    // button, from the notice dialog. Choosing one does not fetch anything.
    var NOT_AVAILABLE = {
      download: ["Not available yet", "Saving songbooks from this app is coming in a later update."],
      rename: ["Not available yet", "Renaming and deleting songbooks comes with softChord accounts in a later update."],
      "delete": ["Not available yet", "Renaming and deleting songbooks comes with softChord accounts in a later update."],
      share: ["Sharing isn't available yet", "Sharing needs a softChord account, which is coming in a later update."],
    };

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
        hideToast();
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

    if (songbookFile) {
      songbookFile.addEventListener("change", function () {
        var file = songbookFile.files && songbookFile.files[0];
        songbookFile.value = "";
        openSongbookFile(file);
      });
    }

    // The songbook is now the one that is open in Songbook.
    function activateSongbook(entry) {
      activeSongbook = entry;
      host.activateSongbook(entry);
    }

    return {
      render: renderSongbookMenu,
      close: closeSongbookMenu,
      // The songbook the page opened with. It is the first row and is open.
      rememberFirst: function (displayName, bytes, url) {
        activeSongbook = rememberSongbook(displayName, bytes, url);
        return activeSongbook;
      },
    };
  }

  root.SongbookMenu = { create: create };
})(typeof globalThis !== "undefined" ? globalThis : this);
