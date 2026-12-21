const fileInput = document.querySelector("#file-input");
const dropZone = document.querySelector("#drop-zone");
const demoButton = document.querySelector("#demo-button");
const demoWbButton = document.querySelector("#demo-wb-button");
const statusMessage = document.querySelector("#status-message");
const results = document.querySelector("#results");
const resultsBody = document.querySelector("#results-body");
const emptyResults = document.querySelector("#empty-results");

const MAX_FILE_BYTES = 10 * 1024 * 1024;

const severityLabels = {
  high: "Высокий",
  medium: "Средний",
  low: "Низкий",
};

const flagLabels = {
  suspicious_keyword: "маркер в описании",
  large_amount: "крупная сумма",
  possible_duplicate: "возможный дубль",
  missing_description: "нет описания",
  unreadable_amount: "сумма не распознана",
  wb_penalty_present: "поле penalty",
  wb_deduction_present: "поле deduction",
  wb_operation_marker: "маркер WB для сверки",
  wb_duplicate_rrd_id: "повтор rrdId",
  wb_unreadable_money: "денежное поле не распознано",
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

function formatNumber(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  return new Intl.NumberFormat("ru-RU", {
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function setBusy(isBusy, message = "") {
  demoButton.disabled = isBusy;
  demoWbButton.disabled = isBusy;
  fileInput.disabled = isBusy;
  demoButton.textContent = isBusy ? "Проверяем…" : "Общий пример ↗";
  demoWbButton.textContent = isBusy ? "Проверяем…" : "Пример WB API ↗";
  statusMessage.textContent = message;
}

async function requestReport(url, options = {}) {
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || "Не удалось обработать отчёт.");
  }
  return payload;
}

function renderReport(report) {
  const items = Array.isArray(report.items) ? report.items : [];
  document.querySelector("#rows-total").textContent = formatNumber(report.rows_total);
  document.querySelector("#candidate-rows").textContent = formatNumber(report.candidate_rows);
  document.querySelector("#candidate-total").textContent = formatNumber(report.candidate_amount_total);

  const platformLabel = report.platform === "wildberries" ? "Wildberries · " : "";
  document.querySelector("#source-name").textContent =
    platformLabel + (report.source?.filename || "Отчёт без названия");
  document.querySelector("#rule-version").textContent =
    "Правила " + (report.rules_version || "—");
  document.querySelector("#result-notice").textContent =
    report.notice || "Проверьте каждую отмеченную строку вручную.";

  document.querySelector("#demo-label").classList.toggle("hidden", !report.demo);
  resultsBody.innerHTML = items.map((item) => {
    const severity = Object.hasOwn(severityLabels, item.severity) ? item.severity : "low";
    const priority = severityLabels[severity];
    const reasons = (item.reasons || [])
      .map((reason) => "<span>" + escapeHtml(reason) + "</span>")
      .join("");
    const flags = (item.flags || [])
      .map((flag) => flagLabels[flag] || flag)
      .map(escapeHtml)
      .join(" · ");
    const dateAndReference = [item.date, item.reference].filter(Boolean).join(" · ");
    const amount = formatNumber(item.amount) + (item.currency ? " " + escapeHtml(item.currency) : "");

    return (
      "<tr>" +
      '<td class="row-number">#' + escapeHtml(item.row_number) + "</td>" +
      "<td><div class=\"operation-title\">" + escapeHtml(item.description || "Без описания") +
      "</div><div class=\"operation-ref\">" + escapeHtml(dateAndReference || "Нет даты / ссылки") +
      "</div></td>" +
      '<td class="amount-cell">' + amount + "</td>" +
      '<td><span class="priority priority-' + severity + '">' + priority + "</span></td>" +
      '<td><div class="reason-list">' + reasons +
      '<span class="flag-label">' + flags + "</span></div></td>" +
      "</tr>"
    );
  }).join("");

  emptyResults.classList.toggle("hidden", items.length > 0);
  document.querySelector(".table-scroll").classList.toggle("hidden", items.length === 0);
  results.classList.remove("hidden");
  results.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function showDemo(url, successMessage) {
  setBusy(true, "Загружаем синтетический пример…");
  try {
    const report = await requestReport(url);
    renderReport(report);
    setBusy(false, successMessage);
  } catch (error) {
    setBusy(false, error.message);
  }
}

async function analyzeFile(file) {
  if (!file) return;
  const extension = file.name.split(".").pop().toLowerCase();
  if (!["csv", "xlsx", "json"].includes(extension)) {
    setBusy(false, "Поддерживаются CSV, XLSX и JSON-ответ финансового API WB.");
    return;
  }
  if (file.size > MAX_FILE_BYTES) {
    setBusy(false, "Файл больше 10 МБ. Выберите файл меньшего размера.");
    return;
  }

  setBusy(true, "Проверяем файл «" + file.name + "»…");
  try {
    const filename = encodeURIComponent(file.name);
    const report = await requestReport("/api/analyze?filename=" + filename, {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    });
    renderReport(report);
    setBusy(false, "Проверка завершена. Все отмеченные строки нужно сверить вручную.");
  } catch (error) {
    setBusy(false, error.message);
  } finally {
    fileInput.value = "";
  }
}

demoButton.addEventListener("click", () => {
  showDemo("/api/demo", "Показан общий синтетический пример.");
});
demoWbButton.addEventListener("click", () => {
  showDemo(
    "/api/demo/wildberries",
    "Показан синтетический пример структуры Wildberries API."
  );
});
fileInput.addEventListener("change", (event) => {
  analyzeFile(event.target.files?.[0]);
});

["dragenter", "dragover"].forEach((eventName) => {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.add("is-dragging");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.remove("is-dragging");
  });
});

dropZone.addEventListener("drop", (event) => {
  const file = event.dataTransfer?.files?.[0];
  analyzeFile(file);
});
