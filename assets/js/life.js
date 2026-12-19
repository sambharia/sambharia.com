/* Life dashboard — /life
 * Progressive enhancements only: all core content is rendered by Jekyll.
 * - number formatting
 * - persisted light/dark theme toggle
 * - live public GitHub events for the Shipping card (static fallback data
 *   is already in the HTML)
 */
(function () {
  "use strict";

  var data = {};
  var dataEl = document.getElementById("life-data");
  if (dataEl) {
    try {
      data = JSON.parse(dataEl.textContent);
    } catch (e) {
      data = {};
    }
  }

  // -------------------------------------------------------------------------
  // Number formatting
  // -------------------------------------------------------------------------
  var numberFmt = new Intl.NumberFormat("en-US");

  function formatNumbers(root) {
    (root || document)
      .querySelectorAll('[data-format="number"]')
      .forEach(function (el) {
        var raw = el.textContent.replace(/,/g, "").trim();
        var value = Number(raw);
        if (raw !== "" && isFinite(value)) {
          el.textContent = numberFmt.format(value);
        }
      });
  }

  // -------------------------------------------------------------------------
  // Theme toggle (persisted; respects system preference until toggled)
  // -------------------------------------------------------------------------
  var root = document.documentElement;
  var toggle = document.getElementById("theme-toggle");
  var systemDark = window.matchMedia("(prefers-color-scheme: dark)");

  function currentTheme() {
    var attr = root.getAttribute("data-theme");
    if (attr === "dark" || attr === "light") return attr;
    return systemDark.matches ? "dark" : "light";
  }

  function syncToggle() {
    if (!toggle) return;
    var isDark = currentTheme() === "dark";
    toggle.setAttribute("aria-checked", isDark ? "true" : "false");
    toggle.setAttribute(
      "aria-label",
      isDark ? "Switch to light mode" : "Switch to dark mode"
    );
  }

  function applyTheme(theme, persist) {
    root.setAttribute("data-theme", theme);
    if (persist) {
      try {
        localStorage.setItem("life-theme", theme);
      } catch (e) {}
    }
    syncToggle();
  }

  if (toggle) {
    applyTheme(currentTheme(), false);
    toggle.addEventListener("click", function () {
      applyTheme(currentTheme() === "dark" ? "light" : "dark", true);
    });
    systemDark.addEventListener("change", function (event) {
      var saved = null;
      try {
        saved = localStorage.getItem("life-theme");
      } catch (e) {}
      if (saved !== "light" && saved !== "dark") {
        applyTheme(event.matches ? "dark" : "light", false);
      }
    });
  }

  // -------------------------------------------------------------------------
  // Shipping — live public GitHub activity (falls back to static data)
  // -------------------------------------------------------------------------
  var shipping = data.shipping || {};
  var username = shipping.github_username;
  if (username && window.fetch) {
    var weekAgo = Date.now() - 7 * 24 * 60 * 60 * 1000;
    fetch(
      "https://api.github.com/users/" +
        encodeURIComponent(username) +
        "/events/public?per_page=100",
      { headers: { Accept: "application/vnd.github+json" } }
    )
      .then(function (res) {
        if (!res.ok) throw new Error("github unavailable");
        return res.json();
      })
      .then(function (events) {
        if (!Array.isArray(events) || events.length === 0) return;

        var recent = events.filter(function (ev) {
          return new Date(ev.created_at).getTime() >= weekAgo;
        });
        var latest = recent[0] || events[0];
        var repos = {};
        recent.forEach(function (ev) {
          if (ev.repo && ev.repo.name) repos[ev.repo.name] = true;
        });

        var message = latest.type;
        if (latest.type === "PushEvent" && latest.payload) {
          var commits = latest.payload.commits || [];
          var lastCommit = commits[commits.length - 1];
          if (lastCommit && lastCommit.message) {
            message = lastCommit.message;
          } else if (latest.payload.ref) {
            message =
              "pushed to " +
              String(latest.payload.ref).replace(/^refs\/heads\//, "");
          } else {
            message = "pushed commits";
          }
        } else if (latest.payload && latest.payload.action) {
          message =
            latest.payload.action +
            " " +
            latest.type.replace(/Event$/, "").toLowerCase();
        }
        message = String(message || "").split("\n")[0];

        var eventsEl = document.querySelector('[data-shipping="events"]');
        var repoEl = document.querySelector('[data-shipping="repo"]');
        var msgEl = document.querySelector('[data-shipping="message"]');
        var reposEl = document.querySelector('[data-shipping="repos"]');

        if (eventsEl) {
          eventsEl.textContent = numberFmt.format(recent.length);
        }
        if (repoEl && latest.repo && latest.repo.name) {
          repoEl.textContent = latest.repo.name;
        }
        if (msgEl && message) {
          msgEl.textContent = message;
          msgEl.title = message;
        }
        if (reposEl) {
          var repoCount = Object.keys(repos).length;
          reposEl.textContent = repoCount + (repoCount === 1 ? " repo" : " repos");
        }
      })
      .catch(function () {
        /* keep the static fallback */
      });
  }

  // -------------------------------------------------------------------------
  // Visible hover/focus metrics for every chart (native title is fallback)
  // -------------------------------------------------------------------------
  var tooltip = document.createElement("div");
  tooltip.className = "life-tooltip";
  tooltip.setAttribute("role", "tooltip");
  document.body.appendChild(tooltip);
  var tooltipTarget = null;

  function positionTooltip(target) {
    var rect = target.getBoundingClientRect();
    var tip = tooltip.getBoundingClientRect();
    var left = Math.max(8, Math.min(window.innerWidth - tip.width - 8, rect.left + rect.width / 2 - tip.width / 2));
    var top = rect.top - tip.height - 10;
    if (top < 8) top = rect.bottom + 10;
    tooltip.style.left = left + "px";
    tooltip.style.top = top + "px";
  }

  function showTooltip(target) {
    var text = target.getAttribute("data-tooltip");
    if (!text) return;
    tooltipTarget = target;
    tooltip.textContent = text;
    tooltip.classList.add("is-visible");
    positionTooltip(target);
  }

  function hideTooltip() {
    tooltipTarget = null;
    tooltip.classList.remove("is-visible");
  }

  document.addEventListener("mouseover", function (event) {
    var target = event.target.closest && event.target.closest("[data-tooltip]");
    if (target && target !== tooltipTarget) showTooltip(target);
  });
  document.addEventListener("mouseout", function (event) {
    if (tooltipTarget && !tooltipTarget.contains(event.relatedTarget)) hideTooltip();
  });
  document.addEventListener("focusin", function (event) {
    if (event.target.matches && event.target.matches("[data-tooltip]")) showTooltip(event.target);
  });
  document.addEventListener("focusout", hideTooltip);
  window.addEventListener("scroll", function () {
    if (tooltipTarget) positionTooltip(tooltipTarget);
  }, true);

  // -------------------------------------------------------------------------
  // GitHub contribution graph: local daily snapshot first, live fallback.
  // -------------------------------------------------------------------------
  var graph = document.getElementById("contribution-graph");

  function renderContributions(payload) {
    var days = payload && payload.days;
    if (!graph || !Array.isArray(days) || days.length < 300) return false;
    graph.textContent = "";
    // GitHub orders columns Sun–Sat. This CSS grid follows that exact order.
    days.forEach(function (day) {
      var cell = document.createElement("button");
      cell.type = "button";
      cell.className = "contribution-day";
      cell.setAttribute("data-level", String(day.level || 0));
      var label = day.label || ((day.count || 0) + " contributions on " + day.date);
      cell.setAttribute("aria-label", label);
      cell.setAttribute("data-tooltip", label);
      cell.setAttribute("title", label);
      cell.addEventListener("click", function () {
        window.open(payload.profile_url || ("https://github.com/" + username), "_blank", "noopener");
      });
      graph.appendChild(cell);
    });
    // Start at the newest weeks; horizontal scrolling reveals older ones.
    function showNewest() { graph.parentElement.scrollLeft = graph.parentElement.scrollWidth; }
    requestAnimationFrame(showNewest);
    window.setTimeout(showNewest, 250);
    var total = document.getElementById("contribution-total");
    if (total) total.textContent = numberFmt.format(payload.total || 0) + " contributions";
    return true;
  }

  if (graph && window.fetch) {
    var graphRendered = renderContributions(data.contributions);
    if (!graphRendered && username) {
      fetch("https://github.com/users/" + encodeURIComponent(username) + "/contributions")
        .then(function (res) {
          if (!res.ok) throw new Error("graph unavailable");
          return res.text();
        })
        .then(function (html) {
          var doc = new DOMParser().parseFromString(html, "text/html");
          var cells = Array.from(doc.querySelectorAll("td.ContributionCalendar-day[data-date]"));
          var tips = {};
          doc.querySelectorAll("tool-tip[for]").forEach(function (tip) {
            tips[tip.getAttribute("for")] = tip.textContent.trim();
          });
          var days = cells.map(function (cell) {
            var label = tips[cell.id] || cell.getAttribute("data-date");
            var match = label.match(/^([\d,]+|No) contributions? on /);
            return {
              date: cell.getAttribute("data-date"),
              level: Number(cell.getAttribute("data-level") || 0),
              count: match ? (match[1] === "No" ? 0 : Number(match[1].replace(/,/g, ""))) : 0,
              label: label
            };
          });
          renderContributions({
            days: days,
            total: days.reduce(function (sum, day) { return sum + day.count; }, 0),
            profile_url: "https://github.com/" + username
          });
        })
        .catch(function () {
          graph.setAttribute("aria-label", "GitHub contribution graph temporarily unavailable");
          var total = document.getElementById("contribution-total");
          if (total) total.textContent = "graph unavailable";
        });
    }
  }

  // -------------------------------------------------------------------------
  // Music: click-to-play 30-second previews via the public iTunes lookup.
  // No autoplay and no YouTube player/cookies are embedded on the page.
  // -------------------------------------------------------------------------
  var musicCard = document.getElementById("music-card");
  var playButton = musicCard && musicCard.querySelector(".music-play");
  var previewAudio = null;
  var previewUrl = null;

  function stopPreview() {
    if (previewAudio) previewAudio.pause();
    if (musicCard) musicCard.classList.remove("is-preview-playing");
    if (playButton) {
      playButton.setAttribute("aria-pressed", "false");
      var title = musicCard.querySelector(".music-title");
      playButton.setAttribute("aria-label", "Play preview of " + (title ? title.textContent : "track"));
    }
  }

  if (playButton) {
    playButton.addEventListener("click", function () {
      if (previewAudio && !previewAudio.paused) {
        stopPreview();
        return;
      }
      if (previewAudio && previewUrl) {
        previewAudio.play().catch(function () { stopPreview(); });
        return;
      }
      playButton.classList.add("is-loading");
      playButton.setAttribute("aria-label", "Loading preview");
      var trackTitle = (data.music && data.music.title) || musicCard.querySelector(".music-title").textContent;
      var artist = (data.music && data.music.artist) || "";
      var query = encodeURIComponent((artist + " " + trackTitle).trim());
      fetch("https://itunes.apple.com/search?term=" + query + "&media=music&entity=song&limit=5")
        .then(function (res) {
          if (!res.ok) throw new Error("preview unavailable");
          return res.json();
        })
        .then(function (payload) {
          var results = payload.results || [];
          var normalized = trackTitle.toLowerCase().replace(/\s*\(.*?\)\s*/g, "").trim();
          var result = results.find(function (item) {
            return item.previewUrl && item.trackName && item.trackName.toLowerCase().indexOf(normalized.slice(0, 18)) !== -1;
          }) || results.find(function (item) { return item.previewUrl; });
          if (!result || !result.previewUrl) throw new Error("no preview");
          previewUrl = result.previewUrl;
          previewAudio = new Audio(previewUrl);
          previewAudio.preload = "auto";
          previewAudio.addEventListener("ended", stopPreview);
          previewAudio.addEventListener("error", function () {
            stopPreview();
            playButton.classList.add("is-unavailable");
            playButton.setAttribute("aria-label", "Preview unavailable; use Open full track");
          });
          return previewAudio.play();
        })
        .then(function () {
          musicCard.classList.add("is-preview-playing");
          playButton.setAttribute("aria-pressed", "true");
          playButton.setAttribute("aria-label", "Pause preview");
        })
        .catch(function () {
          stopPreview();
          playButton.classList.add("is-unavailable");
          playButton.setAttribute("aria-label", "Preview unavailable; use Open full track");
          playButton.setAttribute("data-tooltip", "No 30-sec preview found — use Open full track");
          showTooltip(playButton);
          window.setTimeout(hideTooltip, 3500);
        })
        .finally(function () {
          playButton.classList.remove("is-loading");
        });
    });
  }

  formatNumbers();
})();
