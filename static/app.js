const form = document.querySelector("#measureForm");
const targetUrlInput = document.querySelector("#targetUrl");
const exampleSelect = document.querySelector("#exampleSelect");
const submitButton = document.querySelector("#submitButton");
const loader = document.querySelector("#loader");
const loaderText = document.querySelector("#loaderText");
const errorBox = document.querySelector("#errorBox");
const historyBody = document.querySelector("#historyBody");
const cacheStatus = document.querySelector("#cacheStatus");
const refreshHistoryButton = document.querySelector("#refreshHistory");

const downloadSpeed = document.querySelector("#downloadSpeed");
const downloadMeta = document.querySelector("#downloadMeta");
const totalVolume = document.querySelector("#totalVolume");
const averageTime = document.querySelector("#averageTime");

let loaderTimer = null;

function formatSpeed(value) {
  return typeof value === "number" ? `${value.toFixed(2)} MB/s` : "-";
}

function formatVolume(value) {
  return typeof value === "number" ? `${value.toFixed(2)} MB` : "-";
}

function formatAverageMs(value) {
  return typeof value === "number" ? `${Math.round(value)} ms` : "-";
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "-";
  }

  return new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function hostFromUrl(value) {
  try {
    return new URL(value).host;
  } catch {
    return value;
  }
}

function setBusy(isBusy) {
  submitButton.disabled = isBusy;
  targetUrlInput.disabled = isBusy;
  exampleSelect.disabled = isBusy;
  loader.classList.toggle("hidden", !isBusy);

  if (!isBusy) {
    clearInterval(loaderTimer);
    loaderTimer = null;
    loaderText.textContent = "Идет замер";
    return;
  }

  const frames = ["Идет замер", "Идет замер.", "Идет замер..", "Идет замер..."];
  let frame = 0;
  loaderText.textContent = frames[frame];
  loaderTimer = setInterval(() => {
    frame = (frame + 1) % frames.length;
    loaderText.textContent = frames[frame];
  }, 450);
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.classList.remove("hidden");
}

function clearError() {
  errorBox.textContent = "";
  errorBox.classList.add("hidden");
}

function renderResult(item) {
  if (!item) {
    return;
  }

  downloadSpeed.textContent = formatSpeed(item.download?.speed_mbps);
  downloadMeta.textContent = `${item.download?.requests ?? 0} запросов, ${hostFromUrl(item.download_url)}`;
  totalVolume.textContent = formatVolume(item.download?.total_mb);
  averageTime.textContent = formatAverageMs(item.download?.average_ms);
}

function renderHistory(items) {
  historyBody.innerHTML = "";

  if (!items.length) {
    const row = document.createElement("tr");
    row.innerHTML = '<td colspan="5" class="empty-cell">История пока пустая</td>';
    historyBody.append(row);
    return;
  }

  for (const item of items) {
    const row = document.createElement("tr");

    const dateCell = document.createElement("td");
    dateCell.textContent = formatDate(item.created_at);

    const urlCell = document.createElement("td");
    const link = document.createElement("a");
    link.href = item.download_url;
    link.target = "_blank";
    link.rel = "noreferrer";
    link.title = item.download_url;
    link.textContent = hostFromUrl(item.download_url);
    urlCell.append(link);

    const downloadCell = document.createElement("td");
    downloadCell.textContent = formatSpeed(item.download?.speed_mbps);

    const volumeCell = document.createElement("td");
    volumeCell.textContent = formatVolume(item.download?.total_mb);

    const averageCell = document.createElement("td");
    averageCell.textContent = formatAverageMs(item.download?.average_ms);

    row.append(dateCell, urlCell, downloadCell, volumeCell, averageCell);

    historyBody.append(row);
  }
}

async function loadExamples() {
  const response = await fetch("/api/examples");
  if (!response.ok) {
    return;
  }

  const data = await response.json();
  for (const item of data.examples ?? []) {
    const option = document.createElement("option");
    option.value = item.url;
    option.textContent = item.label;
    exampleSelect.append(option);
  }
}

async function loadHistory() {
  const response = await fetch("/api/history");
  if (!response.ok) {
    cacheStatus.textContent = "История недоступна";
    return;
  }

  const data = await response.json();
  const items = data.items ?? [];
  renderHistory(items);
  renderResult(items[0]);
  cacheStatus.textContent = items.length ? `В кеше: ${items.length}` : "Кеш пуст";
}

exampleSelect.addEventListener("change", () => {
  if (exampleSelect.value) {
    targetUrlInput.value = exampleSelect.value;
  }
});

refreshHistoryButton.addEventListener("click", async () => {
  clearError();
  await loadHistory();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();
  setBusy(true);

  const payload = {
    url: targetUrlInput.value.trim(),
  };

  try {
    const response = await fetch("/api/measure", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Замер не удался");
    }

    renderResult(data.result);
    renderHistory(data.history ?? []);
    cacheStatus.textContent = `В кеше: ${(data.history ?? []).length}`;
  } catch (error) {
    showError(error.message || "Замер не удался");
  } finally {
    setBusy(false);
  }
});

loadExamples().catch(() => {});
loadHistory().catch(() => {
  cacheStatus.textContent = "История недоступна";
});
