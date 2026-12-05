const API_BASE = "http://35.202.144.163:8000";

function formatAxisDate(isoString) {
  const d = new Date(isoString);
  return d.toLocaleDateString([], { month: "short", day: "numeric" });
}

function formatTooltipDate(isoString, granularity) {
  const d = new Date(isoString);
  if (granularity === "hourly") {
    return d.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  return d.toLocaleDateString([], {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function renderChart(points, targetPrice, granularity) {
  const xMin = 44;
  const xMax = 308;
  const yTop = 12;
  const yBottom = 133;

  const polyline = document.getElementById("pricePolyline");
  const dotsGroup = document.getElementById("chartDots");
  const targetLine = document.getElementById("targetLine");
  const yMaxLabel = document.getElementById("yMaxLabel");
  const yMidLabel = document.getElementById("yMidLabel");
  const yMinLabel = document.getElementById("yMinLabel");
  const xStartLabel = document.getElementById("xStartLabel");
  const xEndLabel = document.getElementById("xEndLabel");
  const targetLegend = document.getElementById("targetLegend");

  dotsGroup.innerHTML = "";

  const prices = points.map((p) => p.price);
  const allValues = targetPrice ? [...prices, targetPrice] : prices;
  let minVal = Math.min(...allValues);
  let maxVal = Math.max(...allValues);

  if (Math.abs(maxVal - minVal) < 0.01) {
    minVal = Math.max(0, minVal - 1);
    maxVal = maxVal + 1;
  } else {
    const pad = (maxVal - minVal) * 0.1;
    minVal = Math.max(0, minVal - pad);
    maxVal = maxVal + pad;
  }

  const midVal = (minVal + maxVal) / 2;
  yMaxLabel.textContent = `$${maxVal.toFixed(2)}`;
  yMidLabel.textContent = `$${midVal.toFixed(2)}`;
  yMinLabel.textContent = `$${minVal.toFixed(2)}`;

  const toY = (val) => {
    const ratio = (val - minVal) / (maxVal - minVal);
    return yBottom - ratio * (yBottom - yTop);
  };

  if (targetPrice !== null && targetPrice !== undefined) {
    const ty = toY(targetPrice).toFixed(1);
    targetLine.setAttribute("y1", ty);
    targetLine.setAttribute("y2", ty);
    targetLine.classList.remove("hidden");
    targetLegend.textContent = `--- Green: Target ($${targetPrice.toFixed(2)})`;
  } else {
    targetLine.classList.add("hidden");
  }

  const coords = points.map((pt, idx) => {
    const x =
      points.length === 1
        ? (xMin + xMax) / 2
        : xMin + (idx / (points.length - 1)) * (xMax - xMin);
    const y = toY(pt.price);
    return { x, y, pt };
  });

  polyline.setAttribute(
    "points",
    coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ")
  );

  coords.forEach(({ x, y, pt }) => {
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", x.toFixed(1));
    circle.setAttribute("cy", y.toFixed(1));
    circle.setAttribute("r", "3");
    const isHit = targetPrice && pt.price <= targetPrice;
    circle.setAttribute("fill", isHit ? "#16a34a" : "#2563eb");

    const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = `$${pt.price.toFixed(2)} (${formatTooltipDate(pt.recorded_at, granularity)})`;
    circle.appendChild(title);
    dotsGroup.appendChild(circle);
  });

  const startDate = formatAxisDate(points[0].recorded_at);
  const endDate =
    points.length > 1
      ? formatAxisDate(points[points.length - 1].recorded_at)
      : "";

  xStartLabel.textContent = startDate;
  xEndLabel.textContent = endDate !== startDate ? endDate : "";
}

document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(window.location.search);
  const bookmarkId = params.get("id");
  const statusEl = document.getElementById("historyStatus");
  const contentEl = document.getElementById("historyContent");
  const titleEl = document.getElementById("itemTitle");

  const backLink = document.querySelector(".header-bar a");
  if (backLink) {
    backLink.href = "popup.html?tab=items";
  }

  if (!bookmarkId) {
    statusEl.className = "status-error";
    statusEl.textContent = "Missing bookmark ID.";
    return;
  }

  const { accessToken } = await chrome.storage.local.get(["accessToken"]);
  if (!accessToken) {
    window.location.href = "popup.html";
    return;
  }

  async function loadHistory(range = "30d") {
    statusEl.className = "status-muted";
    statusEl.textContent = "Loading history...";
    statusEl.classList.remove("hidden");

    try {
      const res = await fetch(
        `${API_BASE}/bookmarks/${bookmarkId}/history?range=${encodeURIComponent(range)}`,
        { headers: { Authorization: `Bearer ${accessToken}` } }
      );

      if (res.status === 401) {
        await chrome.storage.local.remove(["accessToken"]);
        window.location.href = "popup.html";
        return;
      }

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }

      const data = await res.json();
      titleEl.textContent = data.name || data.url || "Price History";
      titleEl.title = data.url || "";

      const points = data.history || [];
      if (!points.length) {
        contentEl.classList.add("hidden");
        statusEl.className = "status-muted";
        statusEl.textContent = "No price history recorded in this range yet.";
        return;
      }

      const prices = points.map((p) => p.price);
      const low = Math.min(...prices);
      const high = Math.max(...prices);
      const avg = prices.reduce((sum, val) => sum + val, 0) / prices.length;

      document.getElementById("statLow").textContent = `$${low.toFixed(2)}`;
      document.getElementById("statAvg").textContent = `$${avg.toFixed(2)}`;
      document.getElementById("statHigh").textContent = `$${high.toFixed(2)}`;

      const latestPrice = prices[prices.length - 1];
      const allTimeLowWrap = document.getElementById("allTimeLowWrap");
      if (points.length > 1 && latestPrice <= low) {
        allTimeLowWrap.classList.remove("hidden");
      } else {
        allTimeLowWrap.classList.add("hidden");
      }

      renderChart(points, data.target_price, data.granularity);
      statusEl.classList.add("hidden");
      contentEl.classList.remove("hidden");
    } catch (err) {
      contentEl.classList.add("hidden");
      statusEl.className = "status-error";
      statusEl.textContent = `Error: ${err.message}`;
    }
  }

  document.querySelectorAll(".range-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document
        .querySelectorAll(".range-btn")
        .forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      loadHistory(btn.getAttribute("data-range"));
    });
  });

  await loadHistory("30d");
});