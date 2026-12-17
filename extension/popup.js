const SERVER = "http://127.0.0.1:8765";
const statusEl = document.getElementById("status");
const outputEl = document.getElementById("output");
const btnPreview = document.getElementById("btn-preview");
const btnApply = document.getElementById("btn-apply");
const btnUndo = document.getElementById("btn-undo");
const btnRedo = document.getElementById("btn-redo");

function updateHistoryButtons(canUndo, canRedo) {
  btnUndo.disabled = !canUndo;
  btnRedo.disabled = !canRedo;
}

async function checkStatus() {
  chrome.runtime.sendMessage({ type: "ensure_connected" });
  try {
    const resp = await fetch(`${SERVER}/status`);
    const data = await resp.json();
    if (data.connected) {
      statusEl.textContent = "Conectado ao servidor local";
      statusEl.className = "ok";
      btnPreview.disabled = false;
      btnApply.disabled = false;
      updateHistoryButtons(Boolean(data.can_undo), Boolean(data.can_redo));
    } else {
      statusEl.textContent = "Servidor ativo, conectando extensão...";
      statusEl.className = "err";
      setTimeout(checkStatus, 1000);
    }
  } catch {
    statusEl.textContent = "Servidor local offline (rode: freetab serve)";
    statusEl.className = "err";
  }
}

function formatPlan(plan) {
  const lines = [];
  lines.push(`Grupos: ${plan.groups.length}`);
  for (const g of plan.groups) {
    lines.push(`  • [${g.color}] ${g.group_name} (${g.tabs.length} guias)`);
  }
  lines.push("");
  lines.push(`Arquivar: ${plan.archives.length} guia(s)`);
  for (const a of plan.archives) {
    lines.push(`  • [${a.category}] ${a.tab.title || a.tab.url}`);
  }
  lines.push("");
  lines.push(`Ignoradas: ${plan.skipped.length}`);
  return lines.join("\n");
}

btnPreview.addEventListener("click", async () => {
  outputEl.textContent = "Gerando preview...";
  try {
    const resp = await fetch(`${SERVER}/preview`, { method: "POST" });
    const plan = await resp.json();
    if (!resp.ok) throw new Error(plan.error || resp.statusText);
    outputEl.textContent = formatPlan(plan);
  } catch (err) {
    outputEl.textContent = `Erro: ${err.message}`;
  }
});

btnApply.addEventListener("click", async () => {
  outputEl.textContent = "Aplicando plano...";
  try {
    const resp = await fetch(`${SERVER}/apply`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || resp.statusText);
    const files = (data.archived_files || []).join("\n  ");
    updateHistoryButtons(Boolean(data.can_undo), Boolean(data.can_redo));
    outputEl.textContent =
      `Aplicado com sucesso!\n\n` +
      formatPlan(data.plan) +
      (files ? `\n\nArquivos Markdown:\n  ${files}` : "");
  } catch (err) {
    outputEl.textContent = `Erro: ${err.message}`;
  }
});

btnUndo.addEventListener("click", async () => {
  outputEl.textContent = "Desfazendo último apply...";
  try {
    const resp = await fetch(`${SERVER}/undo`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || resp.statusText);
    updateHistoryButtons(Boolean(data.can_undo), Boolean(data.can_redo));
    const res = data.extension_result || {};
    outputEl.textContent =
      `Undo concluído!\n` +
      `• Guias desagrupadas: ${res.ungrouped ?? 0}\n` +
      `• Guias reabertas: ${res.reopened ?? 0}\n` +
      `• Arquivos restaurados: ${(data.restored_files || []).length}`;
  } catch (err) {
    outputEl.textContent = `Erro: ${err.message}`;
  }
});

btnRedo.addEventListener("click", async () => {
  outputEl.textContent = "Refazendo último undo...";
  try {
    const resp = await fetch(`${SERVER}/redo`, { method: "POST" });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || resp.statusText);
    updateHistoryButtons(Boolean(data.can_undo), Boolean(data.can_redo));
    const res = data.extension_result || {};
    outputEl.textContent =
      `Redo concluído!\n` +
      `• Guias agrupadas: ${res.grouped?.tabs ?? 0}\n` +
      `• Guias fechadas: ${res.closed ?? 0}\n` +
      `• Arquivos atualizados: ${(data.archived_files || []).length}`;
  } catch (err) {
    outputEl.textContent = `Erro: ${err.message}`;
  }
});

checkStatus();
