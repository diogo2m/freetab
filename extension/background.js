const WS_URL = "ws://127.0.0.1:8765/ws";
let socket = null;

function connect() {
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
    return;
  }

  try {
    socket = new WebSocket(WS_URL);
  } catch (err) {
    return;
  }

  socket.onopen = () => {
    console.log("[FreeTab] Conectado ao servidor local.");
  };

  socket.onmessage = async (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch {
      return;
    }

    const { id, type } = msg;
    try {
      let data = null;
      if (type === "get_tabs") {
        data = await getAllTabs();
      } else if (type === "apply_commands") {
        data = await applyCommands(msg.commands || {});
      } else if (type === "undo_commands") {
        data = await undoCommands(msg.commands || {});
      } else {
        throw new Error(`Comando desconhecido: ${type}`);
      }
      socket.send(JSON.stringify({ id, ok: true, data }));
    } catch (err) {
      socket.send(JSON.stringify({ id, ok: false, error: String(err) }));
    }
  };

  socket.onclose = () => {
    socket = null;
  };

  socket.onerror = () => {
    if (socket) socket.close();
  };
}

async function getAllTabs() {
  const tabs = await chrome.tabs.query({});
  return tabs.map((t) => ({
    id: t.id,
    windowId: t.windowId,
    title: t.title || "",
    url: t.url || "",
    pinned: Boolean(t.pinned),
    active: Boolean(t.active),
    audible: Boolean(t.audible),
    groupId: typeof t.groupId === "number" ? t.groupId : -1,
  }));
}

async function applyCommands(commands) {
  const groupedCount = { groups: 0, tabs: 0 };
  const groups = commands.groups || [];

  for (const g of groups) {
    if (!g.tabIds || g.tabIds.length === 0) continue;

    // Reutiliza grupo existente com o mesmo nome na mesma janela, se houver
    const existing = await chrome.tabGroups.query({
      windowId: g.windowId,
      title: g.title,
    });

    let groupId;
    if (existing.length > 0) {
      groupId = await chrome.tabs.group({
        groupId: existing[0].id,
        tabIds: g.tabIds,
      });
    } else {
      groupId = await chrome.tabs.group({
        tabIds: g.tabIds,
        createProperties: { windowId: g.windowId },
      });
    }

    await chrome.tabGroups.update(groupId, {
      title: g.title,
      color: g.color || "grey",
      collapsed: Boolean(g.collapsed),
    });

    groupedCount.groups += 1;
    groupedCount.tabs += g.tabIds.length;
  }

  const closeTabIds = commands.closeTabIds || [];
  let closed = 0;
  if (closeTabIds.length > 0) {
    const openIds = new Set((await chrome.tabs.query({})).map((t) => t.id));
    const validCloseIds = closeTabIds.filter((id) => openIds.has(id));
    if (validCloseIds.length > 0) {
      await chrome.tabs.remove(validCloseIds);
      closed = validCloseIds.length;
    }
  }

  return {
    grouped: groupedCount,
    closed,
  };
}

async function undoCommands(commands) {
  const ungroupTabIds = commands.ungroupTabIds || [];
  const reopenTabs = commands.reopenTabs || [];

  let ungrouped = 0;
  if (ungroupTabIds.length > 0) {
    const openIds = new Set((await chrome.tabs.query({})).map((t) => t.id));
    const validIds = ungroupTabIds.filter((id) => openIds.has(id));
    if (validIds.length > 0) {
      await chrome.tabs.ungroup(validIds);
      ungrouped = validIds.length;
    }
  }

  const reopenedTabIds = [];
  for (const item of reopenTabs) {
    try {
      const created = await chrome.tabs.create({
        windowId: item.windowId,
        url: item.url,
        active: false,
      });
      if (created && typeof created.id === "number") {
        reopenedTabIds.push(created.id);
      }
    } catch {
      // Se a janela original foi fechada, abre na janela atual
      const created = await chrome.tabs.create({
        url: item.url,
        active: false,
      });
      if (created && typeof created.id === "number") {
        reopenedTabIds.push(created.id);
      }
    }
  }

  return {
    ungrouped,
    reopened: reopenedTabIds.length,
    reopenedTabIds,
  };
}

// Mantém a reconexão ativa periodicamente
chrome.alarms.create("freetab-reconnect", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "freetab-reconnect") {
    connect();
  }
});

chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg && msg.type === "ensure_connected") {
    connect();
    sendResponse({ ok: true });
  }
});

connect();
