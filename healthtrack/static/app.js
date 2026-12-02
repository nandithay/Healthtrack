const STORAGE_KEY = "healthtrack.saved.v1";

function readSaved() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function writeSaved(items) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function setupResultSave() {
  const button = document.getElementById("save-result");
  const dataElement = document.getElementById("result-data");
  const status = document.getElementById("save-status");
  if (!button || !dataElement || !status) return;

  let result;
  try {
    result = JSON.parse(dataElement.textContent);
  } catch {
    button.disabled = true;
    status.textContent = "This result could not be saved.";
    return;
  }

  button.addEventListener("click", () => {
    if (readSaved().some((saved) => saved.created_at === result.created_at && saved.symptoms === result.symptoms)) {
      button.disabled = true;
      button.textContent = "Result saved";
      status.innerHTML = "Already saved in this browser. <a href=\"/saved\">View saved results</a>";
      return;
    }
    const entry = {
      id: window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`,
      symptoms: result.symptoms,
      predictions: result.predictions,
      created_at: result.created_at,
    };
    try {
      writeSaved([entry, ...readSaved()]);
      button.disabled = true;
      button.textContent = "Result saved";
      status.innerHTML = "Saved in this browser. <a href=\"/saved\">View saved results</a>";
    } catch {
      status.textContent = "Could not save this result in your browser.";
    }
  });
}

function renderSaved() {
  const container = document.getElementById("saved-list");
  const template = document.getElementById("saved-item-template");
  if (!container || !template) return;

  const items = readSaved();
  container.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    const title = document.createElement("h2");
    title.textContent = "No saved results yet";
    const detail = document.createElement("p");
    detail.textContent = "Check your symptoms and select Save result to keep a copy here.";
    const link = document.createElement("a");
    link.className = "button button-primary";
    link.href = "/";
    link.textContent = "Check symptoms";
    empty.append(title, detail, link);
    container.append(empty);
    return;
  }

  items.forEach((item) => {
    const card = template.content.firstElementChild.cloneNode(true);
    card.querySelector(".saved-date").textContent = formatDate(item.created_at);
    card.querySelector(".saved-symptoms").textContent = item.symptoms;
    const predictions = card.querySelector(".saved-predictions");
    (Array.isArray(item.predictions) ? item.predictions : []).forEach((prediction) => {
      const row = document.createElement("li");
      const label = document.createElement("span");
      label.textContent = prediction.condition;
      const score = document.createElement("strong");
      score.textContent = `${(Number(prediction.confidence) * 100).toFixed(1)}%`;
      row.append(label, score);
      predictions.append(row);
    });
    card.querySelector(".delete-button").addEventListener("click", () => {
      writeSaved(readSaved().filter((saved) => saved.id !== item.id));
      renderSaved();
    });
    container.append(card);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupResultSave();
  renderSaved();
});
