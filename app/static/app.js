const state = {
  refreshSeconds: 5,
  processSort: { key: "cpu_percent", direction: "desc" },
  processes: [],
};

function formatPercent(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${Number(value).toFixed(1)}%`;
}

function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = Number(bytes);
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 10 || index === 0 ? 0 : 1)} ${units[index]}`;
}

function formatTemp(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${Number(value).toFixed(1)} °C`;
}

function formatDate(value) {
  if (!value) return "-";
  return new Date(value).toLocaleString("pt-BR");
}

function formatPower(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${Number(value).toFixed(1)} W`;
}

function progressClass(percent) {
  if (percent >= 85) return "danger";
  if (percent >= 70) return "warn";
  return "";
}

function progressRow(label, percent, detail) {
  const cssClass = progressClass(percent || 0);
  return `
    <div class="metric-row">
      <strong>${label}</strong>
      <div class="progress ${cssClass}">
        <span style="width:${Math.min(percent || 0, 100)}%"></span>
      </div>
      <span class="metric-value">${detail}</span>
    </div>
  `;
}

function infoRow(label, detail) {
  return `
    <div class="metric-row">
      <strong>${label}</strong>
      <div></div>
      <span class="metric-value">${detail}</span>
    </div>
  `;
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSummary(data) {
  const summary = data.summary;
  document.getElementById("summaryGrid").innerHTML = `
    <div class="summary-item">
      <span>CPU</span>
      <strong>${formatPercent(summary.cpu_usage_percent)}</strong>
    </div>
    <div class="summary-item">
      <span>Temperatura CPU</span>
      <strong>${formatTemp(summary.cpu_temperature_c)}</strong>
    </div>
    <div class="summary-item">
      <span>Memória</span>
      <strong>${formatPercent(summary.memory_usage_percent)}</strong>
    </div>
    <div class="summary-item">
      <span>RAM usada</span>
      <strong>${summary.memory_used_gib ?? "-"} / ${summary.memory_total_gib ?? "-"} GiB</strong>
    </div>
  `;
}

function renderCpu(snapshot) {
  const cpu = snapshot.cpu;
  document.getElementById("cpuModel").textContent = cpu.model_name || "-";
  document.getElementById("cpuPanel").innerHTML = `
    ${progressRow("Uso", cpu.usage_percent, formatPercent(cpu.usage_percent))}
    ${progressRow("Carga 1m", Math.min((cpu.load_avg?.[0] || 0) * 100 / Math.max(cpu.logical_cores || 1, 1), 100), cpu.load_avg?.[0]?.toFixed(2) ?? "-")}
    ${infoRow("Núcleos lógicos", cpu.logical_cores ?? "-")}
    ${infoRow("Temperatura", formatTemp(cpu.temperature_c))}
  `;
}

function renderMemory(snapshot) {
  const memory = snapshot.memory;
  document.getElementById("memoryPanel").innerHTML = `
    ${progressRow("RAM", memory.usage_percent, `${formatBytes(memory.used_bytes)} / ${formatBytes(memory.total_bytes)}`)}
    ${progressRow("Swap", memory.swap_usage_percent, `${formatBytes(memory.swap_used_bytes)} / ${formatBytes(memory.swap_total_bytes)}`)}
    ${infoRow("Disponível", formatBytes(memory.available_bytes))}
  `;
}

function renderNetwork(snapshot) {
  const totals = snapshot.network?.totals || {};
  document.getElementById("networkPanel").innerHTML = `
    ${infoRow("Entrada total", formatBytes(totals.rx_bytes))}
    ${infoRow("Saída total", formatBytes(totals.tx_bytes))}
  `;
}

function renderGpu(snapshot) {
  const gpus = snapshot.gpu || [];
  const gpuModel = document.getElementById("gpuModel");

  if (!gpus.length) {
    gpuModel.textContent = "driver indisponível";
    document.getElementById("gpuPanel").innerHTML = "<div class='muted'>Nenhuma GPU detectada ou driver indisponível.</div>";
    return;
  }

  gpuModel.textContent = gpus.length === 1 ? (gpus[0].name || "GPU") : `${gpus.length} placas`;

  const sections = gpus.map((gpu, index) => {
    const memoryPercent = gpu.memory_total_mb ? ((gpu.memory_used_mb || 0) * 100) / gpu.memory_total_mb : 0;
    const title = gpus.length === 1 ? (gpu.name || "GPU") : `GPU ${index + 1}`;
    const subtitle = gpus.length === 1 ? "placa principal" : (gpu.name || "modelo não identificado");

    return `
      <section class="panel-section">
        <div class="panel-section-header">
          <h3>${title}</h3>
          <span class="muted">${subtitle}</span>
        </div>
        ${progressRow("Uso", gpu.utilization_percent, formatPercent(gpu.utilization_percent))}
        ${progressRow("Memória", memoryPercent, `${gpu.memory_used_mb ?? "-"} / ${gpu.memory_total_mb ?? "-"} MB`)}
        ${infoRow("Temperatura", formatTemp(gpu.temperature_c))}
        ${infoRow("Potência", formatPower(gpu.power_w))}
      </section>
    `;
  }).join("");

  document.getElementById("gpuPanel").innerHTML = `<div class="panel-stack">${sections}</div>`;
}

function processSortIndicator(key) {
  if (state.processSort.key !== key) return "";
  return state.processSort.direction === "asc" ? "▲" : "▼";
}

function sortProcesses(processes) {
  const { key, direction } = state.processSort;
  const factor = direction === "asc" ? 1 : -1;
  return [...processes].sort((left, right) => {
    const a = left[key];
    const b = right[key];
    if (typeof a === "string" || typeof b === "string") {
      return String(a).localeCompare(String(b)) * factor;
    }
    return ((Number(a) || 0) - (Number(b) || 0)) * factor;
  });
}

function renderProcesses(processes) {
  state.processes = processes || [];
  document.getElementById("processMeta").textContent = `${state.processes.length} processos monitorados`;

  const rows = sortProcesses(state.processes).map((item) => {
    const name = escapeHtml(item.name);
    return `
      <tr>
        <td class="process-name" title="${name}">${name}</td>
        <td>${item.pid}</td>
        <td>${formatPercent(item.cpu_percent)}</td>
        <td>${formatBytes(item.memory_bytes)}</td>
        <td>${item.gpu_memory_mb ? `${item.gpu_memory_mb} MB` : "-"}</td>
      </tr>
    `;
  }).join("");

  document.getElementById("processPanel").innerHTML = `
    <div class="scroll-card-body">
      <table>
        <thead>
          <tr>
            <th class="sortable process-name-col"><button type="button" data-sort-key="name">Processo <span class="sort-indicator">${processSortIndicator("name")}</span></button></th>
            <th class="sortable"><button type="button" data-sort-key="pid">PID <span class="sort-indicator">${processSortIndicator("pid")}</span></button></th>
            <th class="sortable"><button type="button" data-sort-key="cpu_percent">CPU <span class="sort-indicator">${processSortIndicator("cpu_percent")}</span></button></th>
            <th class="sortable"><button type="button" data-sort-key="memory_bytes">Memória <span class="sort-indicator">${processSortIndicator("memory_bytes")}</span></button></th>
            <th class="sortable"><button type="button" data-sort-key="gpu_memory_mb">GPU <span class="sort-indicator">${processSortIndicator("gpu_memory_mb")}</span></button></th>
          </tr>
        </thead>
        <tbody>
          ${rows || "<tr><td colspan='5'>Nenhum processo disponível.</td></tr>"}
        </tbody>
      </table>
    </div>
  `;

  document.querySelectorAll("[data-sort-key]").forEach((button) => {
    button.addEventListener("click", () => {
      const key = button.getAttribute("data-sort-key");
      if (state.processSort.key === key) {
        state.processSort.direction = state.processSort.direction === "asc" ? "desc" : "asc";
      } else {
        state.processSort.key = key;
        state.processSort.direction = key === "name" ? "asc" : "desc";
      }
      renderProcesses(state.processes);
    });
  });
}

function renderStorage(snapshot) {
  const items = snapshot.storage.filesystems || [];
  const rows = items.map((item) => `
    <tr>
      <td>${item.mountpoint}</td>
      <td>${item.filesystem}</td>
      <td>${formatBytes(item.used_bytes)}</td>
      <td>${formatBytes(item.total_bytes)}</td>
      <td>${formatPercent(item.usage_percent)}</td>
    </tr>
  `).join("");

  document.getElementById("storagePanel").innerHTML = `
    <div class="scroll-card-body">
      <table>
        <thead>
          <tr>
            <th>Mount</th>
            <th>FS</th>
            <th>Usado</th>
            <th>Total</th>
            <th>Uso</th>
          </tr>
        </thead>
        <tbody>
          ${rows || "<tr><td colspan='5'>Nenhum filesystem útil detectado.</td></tr>"}
        </tbody>
      </table>
    </div>
  `;
}

function renderTemperatures(snapshot) {
  const groups = snapshot.temperatures || {};
  const items = Object.values(groups)
    .flat()
    .filter(Boolean)
    .sort((left, right) => {
      const leftChip = left.chip_display || left.chip || "";
      const rightChip = right.chip_display || right.chip || "";
      if (leftChip !== rightChip) {
        return leftChip.localeCompare(rightChip);
      }
      return (left.display_label || left.label || "").localeCompare(right.display_label || right.label || "");
    });

  const html = items.map((item) => `
    <div class="temp-chip">
      <strong>${item.display_label || item.label}</strong>
      <div class="muted">${item.chip_display || item.chip}</div>
      <div>${formatTemp(item.temp_c)}</div>
    </div>
  `).join("");

  document.getElementById("temperaturePanel").innerHTML = html || "<div class='muted'>Sem sensores disponíveis.</div>";
}

function showError(message) {
  const card = document.getElementById("errorCard");
  card.textContent = message;
  card.classList.remove("hidden");
}

function hideError() {
  document.getElementById("errorCard").classList.add("hidden");
}

async function loadConfig() {
  const response = await fetch("/api/config", { cache: "no-store" });
  const config = await response.json();
  state.refreshSeconds = config.refresh_seconds || 5;
  document.getElementById("targetName").textContent = config.target || "Ubuntu Host";
  document.getElementById("modeBadge").textContent = config.mode || "-";
  document.getElementById("refreshBadge").textContent = `${state.refreshSeconds}s`;
}

async function refresh() {
  try {
    const response = await fetch("/api/metrics", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Falha ao coletar métricas.");
    }

    hideError();
    document.getElementById("targetName").textContent = data.target || "Ubuntu Host";
    document.getElementById("modeBadge").textContent = data.mode || "-";
    document.getElementById("collectedAt").textContent = formatDate(data.collected_at);

    renderSummary(data);
    renderCpu(data.snapshot);
    renderGpu(data.snapshot);
    renderMemory(data.snapshot);
    renderNetwork(data.snapshot);
    renderProcesses(data.snapshot.processes || []);
    renderStorage(data.snapshot);
    renderTemperatures(data.snapshot);
  } catch (error) {
    showError(error.message);
  }
}

async function boot() {
  await loadConfig();
  await refresh();
  setInterval(refresh, state.refreshSeconds * 1000);
}

boot();