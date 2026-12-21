const fileInput = document.querySelector("#file-input");
const dropZone = document.querySelector("#drop-zone");
const demoButton = document.querySelector("#demo-button");
const demoWbButton = document.querySelector("#demo-wb-button");
const exportButton = document.querySelector("#export-button");
const printButton = document.querySelector("#print-button");
const statusMessage = document.querySelector("#status-message");
const results = document.querySelector("#results");
const resultsBody = document.querySelector("#results-body");
const emptyResults = document.querySelector("#empty-results");

const MAX_FILE_BYTES = 10 * 1024 * 1024;
let analyzedFile = null;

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
  exportButton.disabled = isBusy || !analyzedFile;
  printButton.disabled = isBusy || !analyzedFile;
  exportButton.textContent = isBusy ? "Готовим XLSX…" : "Скачать XLSX";
  printButton.textContent = "Печать / PDF";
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


const reconciliationLabels = {
  retailAmountSum: "Розничная сумма (контрольное значение)",
  forPaySum: "К перечислению за товар (продажи − возвраты)",
  deliveryServiceSum: "Логистика",
  paidStorageSum: "Хранение",
  paidAcceptanceSum: "Приёмка",
  penaltySum: "Штрафы",
  deductionSum: "Прочие удержания и выплаты",
  additionalPaymentSum: "Дополнительные выплаты / списания",
  cashbackAmountSum: "Компенсация кешбэка",
  cashbackDiscountSum: "Скидка за счёт кешбэка",
  cashbackCommissionChangeSum: "Изменение комиссии кешбэка",
  bankPaymentSum: "Итого к выплате по формуле",
};

const reconciliationStatusLabels = {
  matched: "Суммы сходятся",
  mismatch: "Есть расхождения",
  partial: "Сверка частичная",
  not_ready: "Полнота не подтверждена",
  not_checked: "Сверка не проводилась",
};

const integrityStatusLabels = {
  complete: "Структурная полнота подтверждена по манифесту",
  incomplete: "Полнота выгрузки не подтверждена",
  not_verified: "Полнота выгрузки не проверена",
};

function renderReconciliation(integrity, reconciliation) {
  const panel = document.querySelector("#reconciliation-panel");
  if (!integrity && !reconciliation) {
    panel.classList.add("hidden");
    return;
  }

  panel.classList.remove("hidden");
  const integrityStatus = integrity?.status || "not_verified";
  const reconcileStatus = reconciliation?.status || "not_checked";
  const statusElement = document.querySelector("#reconciliation-status");
  statusElement.className = "reconciliation-status status-" + reconcileStatus;
  statusElement.textContent =
    (integrityStatusLabels[integrityStatus] || integrityStatusLabels.not_verified) +
    " · " +
    (reconciliationStatusLabels[reconcileStatus] || reconciliationStatusLabels.not_checked);

  document.querySelector("#reconciliation-note").textContent =
    reconciliation?.notice ||
    "Для сравнения сумм со сводкой WB загрузите пакет RXB с детализацией и списком отчётов.";
  document.querySelector("#reconciliation-source-note").textContent =
    integrity?.metadata_note ||
    "Используйте одинаковый период и валюту. Строки с quantity = 2 показываются отдельно.";

  const meta = [];
  if (integrity?.details_final_http_status !== undefined) {
    meta.push("Детализация: HTTP " + integrity.details_final_http_status);
  }
  if (integrity?.reports_final_http_status !== undefined) {
    meta.push("Список отчётов: HTTP " + integrity.reports_final_http_status);
  }
  if (integrity?.requested_date_from && integrity?.requested_date_to) {
    meta.push("Период: " + integrity.requested_date_from + " — " + integrity.requested_date_to);
  }
  if (integrity?.reports_in_summary !== undefined) {
    meta.push("Отчётов в сводке: " + formatNumber(integrity.reports_in_summary));
  }
  if (integrity?.reports_pages_received !== undefined) {
    meta.push("Страниц списка: " + formatNumber(integrity.reports_pages_received));
  }
  if (integrity?.details_pages_received !== undefined) {
    meta.push("Страниц детализации: " + formatNumber(integrity.details_pages_received));
  }
  if (integrity?.details_rows_received !== undefined) {
    meta.push("Строк получено: " + formatNumber(integrity.details_rows_received));
  }
  if (integrity?.details_rows_unique !== undefined) {
    meta.push("Уникальных строк: " + formatNumber(integrity.details_rows_unique));
  }
  for (const report of reconciliation?.reports || []) {
    if (report.quantity_two_rows_status === "checked") {
      meta.push(
        report.report_id + ": строки quantity=2 — " +
        formatNumber(report.quantity_two_rows_count)
      );
    } else {
      meta.push(report.report_id + ": quantity=2 не проверено");
    }
  }
  document.querySelector("#reconciliation-meta").textContent = meta.join(" · ");

  const issues = [
    ...(integrity?.issues || []),
    ...(integrity?.warnings || []),
  ];
  const issuesElement = document.querySelector("#reconciliation-issues");
  issuesElement.innerHTML = issues.map((issue) => "<li>" + escapeHtml(issue) + "</li>").join("");
  issuesElement.classList.toggle("hidden", issues.length === 0);

  const rows = [];
  for (const report of reconciliation?.reports || []) {
    for (const check of report.checks || []) {
      const label = reconciliationLabels[check.field] || check.field;
      const checkStatus = check.status || "not_checked";
      const checkLabel = checkStatus === "match"
        ? "Совпадает"
        : checkStatus === "mismatch"
          ? "Расхождение"
          : "Не проверено";
      rows.push(
        "<tr>" +
        "<td>" + escapeHtml(report.report_id) + "<span class=\"reconciliation-currency\">" +
        escapeHtml(report.currency) + "</span></td>" +
        "<td>" + escapeHtml(label) + "</td>" +
        "<td>" + formatNumber(check.actual) + "</td>" +
        "<td>" + formatNumber(check.expected) + "</td>" +
        "<td>" + formatNumber(check.difference) + "</td>" +
        '<td><span class="reconciliation-check status-' + escapeHtml(checkStatus) + '">' +
        checkLabel + "</span></td>" +
        "</tr>"
      );
    }
  }

  const body = document.querySelector("#reconciliation-body");
  body.innerHTML = rows.join("");
  document.querySelector("#reconciliation-table-wrap").classList.toggle("hidden", rows.length === 0);
}

function formatCandidateTotal(report) {
  const totals = Object.entries(report.candidate_amount_totals_by_currency || {});
  if (totals.length > 1) {
    return totals
      .map(([currency, amount]) => formatNumber(amount) + " " + currency)
      .join(" · ");
  }
  if (totals.length === 1) {
    return formatNumber(totals[0][1]) + " " + totals[0][0];
  }
  return formatNumber(report.candidate_amount_total);
}

function renderReport(report, sourceFile = null) {
  analyzedFile = sourceFile;
  exportButton.classList.toggle("hidden", !analyzedFile);
  printButton.classList.toggle("hidden", !analyzedFile);
  printButton.disabled = !analyzedFile;
  exportButton.disabled = !analyzedFile;
  const items = Array.isArray(report.items) ? report.items : [];
  document.querySelector("#rows-total").textContent = formatNumber(report.rows_total);
  document.querySelector("#candidate-rows").textContent = formatNumber(report.candidate_rows);
  document.querySelector("#candidate-total").textContent = formatCandidateTotal(report);

  const platformLabel = report.platform === "wildberries" ? "Wildberries · " : "";
  document.querySelector("#source-name").textContent =
    platformLabel + (report.source?.filename || "Отчёт без названия");
  document.querySelector("#rule-version").textContent =
    "Правила " + (report.rules_version || "—");
  document.querySelector("#result-notice").textContent =
    report.notice || "Проверьте каждую отмеченную строку вручную.";
  renderReconciliation(report.integrity, report.reconciliation);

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
    renderReport(report, null);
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
    renderReport(report, file);
    setBusy(false, "Проверка завершена. Все отмеченные строки нужно сверить вручную.");
  } catch (error) {
    setBusy(false, error.message);
  } finally {
    fileInput.value = "";
  }
}

async function exportCurrentReport() {
  if (!analyzedFile) return;

  const file = analyzedFile;
  setBusy(true, "Повторно проверяем локальный файл и собираем XLSX…");
  try {
    const filename = encodeURIComponent(file.name);
    const response = await fetch("/api/export/xlsx?filename=" + filename, {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || "Не удалось сформировать XLSX.");
    }

    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = "rxb-analysis.xlsx";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    setBusy(false, "XLSX-отчёт сформирован и передан браузеру.");
  } catch (error) {
    setBusy(false, error.message);
  }
}


function printCurrentReport() {
  if (!analyzedFile) return;

  const generatedAt = new Intl.DateTimeFormat("ru-RU", {
    dateStyle: "long",
    timeStyle: "short",
  }).format(new Date());
  document.querySelector("#print-generated-at").textContent =
    "Сформировано локально: " + generatedAt;
  window.print();
}

exportButton.addEventListener("click", exportCurrentReport);
printButton.addEventListener("click", printCurrentReport);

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
