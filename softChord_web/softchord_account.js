// Sign in and the account menu in the song list header: the email field, Check
// your email, the signed-in address from GET /api/me, and Sign out (this device
// or everywhere). See DECISIONS.md, "Login web". Requests go only to the API
// origin, and only when it is this page's own address.
//
// viewer.js gives this file what it needs through the host object of create().
// create() wires the buttons, the sign-in dialog and the online, offline,
// focus and visibility checks, and asks GET /api/me once.
//
// host:
//   songMenu                    the song list's right-click menu (closed when the account menu opens)
//   notify(title, message)      the notice dialog
//   closeSongbookMenu()         closes the songbook menu
//
// create() returns {closeMenu}.

(function (root) {
  function create(host) {
    var menu = host.songMenu;
    var notify = host.notify;
    var closeSongbookMenu = host.closeSongbookMenu;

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

    return {
      closeMenu: closeAccountMenu,
    };
  }

  root.SongAccount = { create: create };
})(typeof globalThis !== "undefined" ? globalThis : this);
