const API_BASE = "http://35.202.144.163:8000";

function cleanTabTitle(rawTitle) {
  if (!rawTitle) return "";
  return rawTitle
    .replace(/^Amazon\.com\s*:\s*/i, "")
    .replace(/\s*[:|-]\s*(Amazon\.com|Target|Walmart\.com|Best Buy|Princess Polly|Kate Spade Outlet).*$/i, "")
    .trim();
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

document.addEventListener("DOMContentLoaded", async () => {
  const authSection = document.getElementById("authSection");
  const trackerSection = document.getElementById("trackerSection");
  const authEmailInput = document.getElementById("authEmail");
  const authPasswordInput = document.getElementById("authPassword");
  const loginBtn = document.getElementById("loginBtn");
  const registerBtn = document.getElementById("registerBtn");
  const logoutBtn = document.getElementById("logoutBtn");
  const authStatus = document.getElementById("authStatus");

  const loggedInEmail = document.getElementById("loggedInEmail");
  const tabTrackBtn = document.getElementById("tabTrackBtn");
  const tabItemsBtn = document.getElementById("tabItemsBtn");
  const trackTabPanel = document.getElementById("trackTabPanel");
  const itemsTabPanel = document.getElementById("itemsTabPanel");

  const itemNameInput = document.getElementById("itemName");
  const urlInput = document.getElementById("url");
  const targetPriceInput = document.getElementById("targetPrice");
  const trackBtn = document.getElementById("trackBtn");
  const statusDiv = document.getElementById("status");
  const bookmarksList = document.getElementById("bookmarksList");

  let accessToken = null;

  function switchTab(tabName) {
    if (tabName === "track") {
      tabTrackBtn.classList.add("active");
      tabItemsBtn.classList.remove("active");
      trackTabPanel.classList.remove("hidden");
      itemsTabPanel.classList.add("hidden");
    } else {
      tabItemsBtn.classList.add("active");
      tabTrackBtn.classList.remove("active");
      itemsTabPanel.classList.remove("hidden");
      trackTabPanel.classList.add("hidden");
      loadBookmarks();
    }
  }

  tabTrackBtn.addEventListener("click", () => switchTab("track"));
  tabItemsBtn.addEventListener("click", () => switchTab("items"));

  async function setAuthenticatedUI(token, email, initialTab = "track") {
    accessToken = token;
    await chrome.storage.local.set({ accessToken: token, userEmail: email });
    loggedInEmail.textContent = email;
    authSection.classList.add("hidden");
    trackerSection.classList.remove("hidden");
    switchTab(initialTab);
  }

  async function clearAuthUI() {
    accessToken = null;
    await chrome.storage.local.remove(["accessToken"]);
    trackerSection.classList.add("hidden");
    authSection.classList.remove("hidden");
  }

  async function handleAuth(endpoint) {
    const email = authEmailInput.value.trim();
    const password = authPasswordInput.value;

    if (!email || !password) {
      authStatus.className = "status-error";
      authStatus.textContent = "Enter both email and password.";
      return;
    }

    authStatus.className = "status-muted";
    authStatus.textContent = "Authenticating...";

    try {
      const res = await fetch(`${API_BASE}/auth/${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      authPasswordInput.value = "";
      authStatus.textContent = "";
      await setAuthenticatedUI(data.access_token, data.email, "track");
    } catch (err) {
      authStatus.className = "status-error";
      authStatus.textContent = err.message;
    }
  }

  async function deleteBookmark(bookmarkId, btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "...";

    try {
      const res = await fetch(`${API_BASE}/bookmarks/${bookmarkId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${accessToken}` },
      });

      if (res.status === 401) {
        await clearAuthUI();
        return;
      }

      if (!res.ok && res.status !== 204) {
        const data = await res.json();
        throw new Error(data.detail || `HTTP ${res.status}`);
      }

      await loadBookmarks();
    } catch (err) {
      btnEl.disabled = false;
      btnEl.textContent = "Delete";
      alert(`Failed to delete bookmark: ${err.message}`);
    }
  }

  async function updateBookmarkTarget(bookmarkId, newTargetPrice) {
    if (!accessToken) return;

    const res = await fetch(`${API_BASE}/bookmarks/${bookmarkId}`, {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ target_price: newTargetPrice }),
    });

    if (res.status === 401) {
      await clearAuthUI();
      return;
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to update target price");
    }

    await loadBookmarks();
  }

async function loadBookmarks() {
    if (!accessToken) return;
    bookmarksList.innerHTML = `<div class="status-muted">Loading...</div>`;

    try {
      const res = await fetch(`${API_BASE}/bookmarks`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });

      if (res.status === 401) {
        await clearAuthUI();
        return;
      }

      const items = await res.json();
      tabItemsBtn.textContent = `Tracked Items (${items.length})`;

      if (!items.length) {
        bookmarksList.innerHTML = `<div class="status-muted">No tracked items yet.</div>`;
        return;
      }

      bookmarksList.innerHTML = items
        .map((item) => {
          let currentHtml;
          if (item.current_price !== null) {
            currentHtml = `<strong>$${item.current_price.toFixed(2)}</strong>`;
          } else if (item.scrape_status === "blocked") {
            currentHtml = `<strong style="color: #d93025;">No access (blocked by site)</strong>`;
          } else if (item.scrape_status === "not_found") {
            currentHtml = `<strong style="color: #e37400;">Price not found</strong>`;
          } else {
            currentHtml = `<strong>Pending...</strong>`;
          }

          const cacheBadge = item.cache_hit
            ? `<span class="badge">REDIS HIT</span>`
            : "";
          const safeTitle = escapeHtml(item.name || item.url);
          const safeUrl = escapeHtml(item.url);
          const validHref = /^https?:\/\//i.test(item.url) ? safeUrl : "#";

          const subUrlHtml = item.name
            ? `<a href="${validHref}" target="_blank" rel="noopener noreferrer" class="bookmark-suburl bookmark-link" title="${safeUrl}">${safeUrl}</a>`
            : "";

          return `
            <div class="bookmark-item" data-id="${item.id}" data-target="${item.target_price}">
              <div class="bookmark-header">
                <a href="${validHref}" target="_blank" rel="noopener noreferrer" class="bookmark-url bookmark-link" title="${safeUrl}">${safeTitle}</a>
                <div class="card-actions">
                  <button type="button" class="btn-history" data-id="${item.id}">History</button>
                  <button type="button" class="btn-delete" data-id="${item.id}">Delete</button>
                </div>
              </div>
              ${subUrlHtml}
              <div class="bookmark-price-row">
                Current: ${currentHtml} | Target: $<span class="target-price-text" title="Click to edit target price">${item.target_price.toFixed(2)}</span>
                ${cacheBadge}
              </div>
            </div>
          `;
        })
        .join("");

      bookmarksList.querySelectorAll(".btn-history").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-id");
          window.location.href = `history.html?id=${id}`;
        });
      });

      bookmarksList.querySelectorAll(".btn-delete").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.getAttribute("data-id");
          deleteBookmark(id, btn);
        });
      });

      bookmarksList.querySelectorAll(".target-price-text").forEach((targetSpan) => {
        targetSpan.addEventListener("click", () => {
          const itemEl = targetSpan.closest(".bookmark-item");
          if (!itemEl || itemEl.querySelector(".edit-target-input")) return;

          const bookmarkId = itemEl.getAttribute("data-id");
          const originalVal = parseFloat(itemEl.getAttribute("data-target"));

          const input = document.createElement("input");
          input.type = "number";
          input.step = "0.01";
          input.min = "0.01";
          input.value = originalVal.toFixed(2);
          input.className = "edit-target-input";

          targetSpan.replaceWith(input);
          input.focus();
          input.select();

          let committed = false;

          const finishEdit = async (cancel = false) => {
            if (committed) return;
            committed = true;

            const parsed = parseFloat(input.value);
            if (cancel || isNaN(parsed) || parsed <= 0 || Math.abs(parsed - originalVal) < 0.005) {
              await loadBookmarks();
              return;
            }

            input.disabled = true;
            try {
              await updateBookmarkTarget(bookmarkId, parsed);
            } catch (err) {
              alert(err.message);
              await loadBookmarks();
            }
          };

          input.addEventListener("blur", () => finishEdit(false));
          input.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              input.blur();
            } else if (e.key === "Escape") {
              e.preventDefault();
              finishEdit(true);
            }
          });
        });
      });
    } catch (err) {
      bookmarksList.innerHTML = `<div class="status-error">Cannot reach FastAPI at localhost:8000</div>`;
    }
  }

  loginBtn.addEventListener("click", () => handleAuth("login"));
  registerBtn.addEventListener("click", () => handleAuth("register"));
  logoutBtn.addEventListener("click", clearAuthUI);

  trackBtn.addEventListener("click", async () => {
    const name = itemNameInput.value.trim() || null;
    const url = urlInput.value.trim();
    const targetPrice = parseFloat(targetPriceInput.value);

    if (!url || isNaN(targetPrice) || targetPrice <= 0) {
      statusDiv.className = "status-error";
      statusDiv.textContent = "Enter a valid URL and target price.";
      return;
    }

    statusDiv.className = "status-muted";
    statusDiv.textContent = "Submitting...";

    try {
      const res = await fetch(`${API_BASE}/bookmarks`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify({ name, url, target_price: targetPrice }),
      });

      if (res.status === 401) {
        await clearAuthUI();
        return;
      }

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      statusDiv.className = "status-success";
      statusDiv.textContent = `Tracked! Request ID: ${data.request_id}`;
      itemNameInput.value = "";
      targetPriceInput.value = "";

      switchTab("items");
      setTimeout(loadBookmarks, 1500);
    } catch (err) {
      statusDiv.className = "status-error";
      statusDiv.textContent = `Error: ${err.message}`;
    }
  });

// Auto-fill current tab URL and cleaned product title
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab && tab.url && tab.url.startsWith("http")) {
    urlInput.value = tab.url;
    if (tab.title && !itemNameInput.value) {
      itemNameInput.value = cleanTabTitle(tab.title);
    }
  }

  // Restore saved session (open Tracked Items directly if returning from history.html)
  const params = new URLSearchParams(window.location.search);
  const initialTab = params.get("tab") === "items" ? "items" : "track";

  const stored = await chrome.storage.local.get(["accessToken", "userEmail"]);
  if (stored.accessToken) {
    await setAuthenticatedUI(stored.accessToken, stored.userEmail || "Signed in", initialTab);
  }
});

