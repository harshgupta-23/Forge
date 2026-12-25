const BACKEND_WS_URL = window.__FORGE_BACKEND_URL__ || localStorage.getItem('forge_backend_url') || 'ws://localhost:8765/ws';
const socket = new WebSocket(BACKEND_WS_URL);

const $ = (id) => document.getElementById(id);
const logsDiv              = $('logs');
const statusBar            = $('agent-status-bar');
const userInput            = $('user-input');
const sendBtn              = $('send-btn');
const btnStop              = $('btn-stop');
const settingsPanel        = $('settings-panel');
const treeViewPanel        = $('tree-view-panel');
const treeContainer        = $('tree-container');
const sessionListContainer = $('session-list-container');
const appSidebar           = $('app-sidebar');
const dragDropOverlay      = $('drag-drop-overlay');
const attachedChipsTray    = $('attached-chips-tray');
const unifiedConsole       = $('unified-console');
const activeBranchLabel    = $('active-branch-label');
const btnBranchPrev        = $('btn-branch-prev');

let latestTreeNodes = {};
let latestActiveNodeId = 'node_root';
let currentAgentBubble = null;
let currentAgentText = '';
let sessionTotalTokens = 0;
const SESSION_START = new Date();

const ICONS = {
  CHECK:   `<svg class="icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`,
  GEAR:    `<svg class="icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>`,
  EDIT:    `<svg class="icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>`,
  TRASH:   `<svg class="icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>`,
  PLAY:    `<svg class="icon" width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"/></svg>`,
  ZAP:     `<svg class="icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>`,
  CLIP:    `<svg class="icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>`,
  ALERT:   `<svg class="icon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
  USER:    `<svg class="icon" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
  BOT:     `<svg class="icon" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg>`,
  EYE:     `<svg class="icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>`,
  EYE_OFF: `<svg class="icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><line x1="1" y1="1" x2="23" y2="23"/></svg>`,
};

function sendEvent(type, payload = {}) {
  if (socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type, ...payload }));
  }
}

function escHtml(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function applyTheme(theme) {
  document.body.classList.toggle('light-theme', theme === 'light');
  document.body.classList.toggle('dark-theme', theme !== 'light');
  const hljs = $('hljs-theme');
  if (hljs) hljs.href = theme === 'light' ? 'vendor/hljs-light.min.css' : 'vendor/hljs-dark.min.css';
}

// ── Tree Canvas Pan & Zoom ───────────────────────────────────────────────────
let panX = 40, panY = 40, zoomScale = 1.0, isDragging = false, startX = 0, startY = 0;
let currentResizeListener = null;

function updateTreeTransform() {
  const layout = $('tree-layout');
  if (layout) layout.style.transform = `translate(${panX}px, ${panY}px) scale(${zoomScale})`;
}

treeContainer.style.overflow = 'hidden';
treeContainer.style.cursor = 'grab';
treeContainer.style.position = 'relative';

treeContainer.addEventListener('wheel', (e) => {
  if (!$('tree-layout')) return;
  e.preventDefault();
  const rect = treeContainer.getBoundingClientRect();
  const mx = e.clientX - rect.left, my = e.clientY - rect.top;
  const lx = (mx - panX) / zoomScale, ly = (my - panY) / zoomScale;
  zoomScale = Math.min(Math.max(0.3, zoomScale - e.deltaY * 0.001), 3.0);
  panX = mx - lx * zoomScale;
  panY = my - ly * zoomScale;
  updateTreeTransform();
}, { passive: false });

treeContainer.addEventListener('mousedown', (e) => {
  if (e.button !== 0 || e.target.closest('.node-btn, input, .tree-node-card')) return;
  isDragging = true;
  treeContainer.style.cursor = 'grabbing';
  startX = e.clientX - panX;
  startY = e.clientY - panY;
  e.preventDefault();
});

window.addEventListener('mousemove', (e) => {
  if (!isDragging) return;
  panX = e.clientX - startX;
  panY = e.clientY - startY;
  updateTreeTransform();
});

window.addEventListener('mouseup', () => {
  if (isDragging) {
    isDragging = false;
    treeContainer.style.cursor = 'grab';
  }
});

// ── Chat Bubbles & Streaming ─────────────────────────────────────────────────
function appendOutputMessage(text, className, labelText = '', tokens = null) {
  const el = document.createElement('div');
  el.className = `msg-bubble ${className}`;
  if (labelText) {
    const header = document.createElement('div');
    header.className = 'bubble-header';
    const label = document.createElement('span');
    label.className = 'bubble-label';
    label.textContent = labelText;
    header.appendChild(label);

    const toks = tokens ?? (text ? Math.max(1, Math.floor(text.length / 4)) : 0);
    if (toks > 0) {
      const badge = document.createElement('span');
      badge.className = `token-pill ${className === 'user-query' ? 'user-token-pill' : 'agent-token-pill'}`;
      badge.textContent = `~${Number(toks).toLocaleString()} tok`;
      header.appendChild(badge);
    }
    el.appendChild(header);

    const body = document.createElement('span');
    body.className = 'bubble-body';
    if (className === 'agent-response') body.innerHTML = renderMarkdown(text);
    else body.textContent = text;
    el.appendChild(body);
  } else if (className === 'status-msg' || className === 'error-response') {
    el.innerHTML = text;
  } else {
    el.textContent = text;
  }
  logsDiv.appendChild(el);
  logsDiv.scrollTop = logsDiv.scrollHeight;
}

function addToolRow(icon, text, className, tokens = null) {
  const row = document.createElement('div');
  row.className = `tool-row ${className}`;
  const badge = tokens > 0 ? `<span class="token-pill tool-token-pill">~${Number(tokens).toLocaleString()} tok</span>` : '';
  row.innerHTML = `<span class="tool-icon">${icon}</span><span class="tool-text">${escHtml(text)}</span>${badge}`;
  logsDiv.appendChild(row);
  logsDiv.scrollTop = logsDiv.scrollHeight;
}

function appendToken(token) {
  if (!currentAgentBubble) {
    currentAgentText = '';
    currentAgentBubble = document.createElement('div');
    currentAgentBubble.className = 'msg-bubble agent-response';
    currentAgentBubble.innerHTML = `<div class="bubble-header"><span class="bubble-label">Agent: </span><span class="token-pill agent-token-pill agent-live-token-pill">~0 tok</span></div><span class="bubble-body"></span>`;
    logsDiv.appendChild(currentAgentBubble);
  }
  currentAgentText += token;
  currentAgentBubble.querySelector('.bubble-body').textContent = currentAgentText;
  const badge = currentAgentBubble.querySelector('.agent-live-token-pill');
  if (badge) badge.textContent = `~${Math.max(1, Math.floor(currentAgentText.length / 4)).toLocaleString()} tok`;
  logsDiv.scrollTop = logsDiv.scrollHeight;
}

function finaliseAgentBubble() {
  if (currentAgentBubble) {
    currentAgentBubble.querySelector('.bubble-body').innerHTML = renderMarkdown(currentAgentText);
    const badge = currentAgentBubble.querySelector('.agent-live-token-pill');
    if (badge) badge.classList.remove('agent-live-token-pill');
  }
  currentAgentBubble = null;
  currentAgentText = '';
}

function renderChatHistory(messages) {
  logsDiv.innerHTML = '';
  (messages || []).forEach((msg) => {
    if (msg.type === 'human') {
      appendOutputMessage(msg.content, 'user-query', 'You: ', msg.tokens);
    } else if (msg.type === 'ai' && msg.content) {
      appendOutputMessage(msg.content, 'agent-response', 'Agent: ', msg.tokens);
    } else if (msg.type === 'tool') {
      const firstLine = (msg.content || '').split('\n')[0].trim();
      const summary = firstLine.slice(0, 80) + (firstLine.length > 80 ? '…' : '');
      addToolRow(ICONS.CHECK, `${msg.name} → ${summary}`, 'tool-done', msg.tokens);
    }
  });
  const chat = $('terminal-chat');
  if (chat) chat.scrollTop = chat.scrollHeight;
}

// ── Visual Tree Renderer ─────────────────────────────────────────────────────
function updateHeaderBranchState(nodeId) {
  if (activeBranchLabel) {
    const label = latestTreeNodes[nodeId]?.label || nodeId;
    activeBranchLabel.textContent = nodeId === 'node_root' ? 'main' : (label.length > 20 ? label.slice(0, 18) + '…' : label);
  }
  if (btnBranchPrev) {
    const canBranch = Boolean(nodeId && nodeId !== 'node_root' && latestTreeNodes[nodeId]?.parent_id);
    btnBranchPrev.disabled = !canBranch;
    btnBranchPrev.style.opacity = canBranch ? '1' : '0.45';
  }
}

function renderTreeView(nodes, rootId, activeNodeId) {
  latestTreeNodes = nodes || {};
  latestActiveNodeId = activeNodeId || 'node_root';
  updateHeaderBranchState(latestActiveNodeId);

  treeContainer.innerHTML = '';
  const layout = document.createElement('div');
  layout.id = 'tree-layout';
  Object.assign(layout.style, {
    position: 'absolute', transformOrigin: '0 0',
    transform: `translate(${panX}px, ${panY}px) scale(${zoomScale})`,
    display: 'inline-block', minWidth: '100%', minHeight: '100%',
  });

  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.id = 'tree-svg';
  Object.assign(svg.style, { position: 'absolute', top: '0', left: '0', width: '100%', height: '100%', pointerEvents: 'none', zIndex: '1' });
  layout.appendChild(svg);

  const nodesRoot = document.createElement('div');
  nodesRoot.id = 'tree-nodes-root';
  Object.assign(nodesRoot.style, { display: 'flex', padding: '40px', position: 'relative', zIndex: '2' });
  layout.appendChild(nodesRoot);
  treeContainer.appendChild(layout);

  const activePath = new Set();
  for (let curr = activeNodeId; curr; curr = nodes[curr]?.parent_id) activePath.add(curr);

  function buildBranch(nodeId) {
    const node = nodes[nodeId];
    if (!node) return null;

    const branch = document.createElement('div');
    branch.className = 'tree-branch';

    const card = document.createElement('div');
    card.id = `card-${nodeId}`;
    card.className = `tree-node-card ${nodeId === activeNodeId ? 'active-tip' : activePath.has(nodeId) ? 'active-path' : 'inactive-branch'}`;

    const labelHtml = node.label ? `<span class="node-label-badge" title="${escHtml(node.label)}">${escHtml(node.label)}</span>` : '';
    const excerptHtml = node.type === 'root'
      ? `${ICONS.PLAY} Start of Session`
      : escHtml((node.user_message?.content || '').slice(0, 32) + ((node.user_message?.content || '').length > 32 ? '…' : ''));

    const tok = node.tokens || { user: 0, tools: 0, agent: 0, total: 0 };
    const tokenHtml = node.type === 'root' ? '' : `
      <div class="node-token-breakdown">
        <span class="node-token-total">~${tok.total.toLocaleString()} tok</span>
        <span class="node-token-detail">
          <span>${ICONS.USER} ${tok.user}</span>
          ${tok.tools > 0 ? `<span>${ICONS.GEAR} ${tok.tools}</span>` : ''}
          <span>${ICONS.BOT} ${tok.agent}</span>
        </span>
      </div>`;

    card.innerHTML = `
      <div class="node-meta"><span class="node-type-badge ${node.type}">${node.type}</span>${labelHtml}</div>
      <div class="node-content-excerpt">${excerptHtml}</div>
      ${tokenHtml}
      <div class="node-actions">
        <button class="node-btn btn-label">${ICONS.EDIT} Label</button>
        ${node.type !== 'root' ? `<button class="node-btn node-btn-delete btn-undo-node">${ICONS.TRASH} Undo</button>` : ''}
      </div>`;

    card.querySelector('.btn-label').addEventListener('click', (e) => {
      e.stopPropagation();
      const val = prompt('Label for this node:', node.label || '');
      if (val !== null) sendEvent('set_label', { data: { node_id: nodeId, label: val.trim() } });
    });

    card.querySelector('.btn-undo-node')?.addEventListener('click', (e) => {
      e.stopPropagation();
      if (confirm('Remove this node and its side branch?')) sendEvent('undo', { data: { node_id: nodeId } });
    });

    card.addEventListener('click', (e) => {
      e.stopPropagation();
      if (nodeId === latestActiveNodeId) return;
      latestActiveNodeId = nodeId;
      document.querySelectorAll('#tree-container .tree-node-card').forEach((c) => c.classList.remove('active-tip'));
      card.classList.add('active-tip');
      updateHeaderBranchState(nodeId);
      sendEvent('set_active', { content: nodeId });
    });

    branch.appendChild(card);

    if (node.children_ids?.length) {
      const col = document.createElement('div');
      col.className = 'tree-children-column';
      node.children_ids.forEach((cid) => {
        const child = buildBranch(cid);
        if (child) col.appendChild(child);
      });
      branch.appendChild(col);
    }
    return branch;
  }

  const rootEl = buildBranch(rootId);
  if (rootEl) nodesRoot.appendChild(rootEl);

  function drawConnections() {
    svg.innerHTML = '';
    svg.setAttribute('width', layout.scrollWidth);
    svg.setAttribute('height', layout.scrollHeight);
    const lRect = layout.getBoundingClientRect();

    Object.entries(nodes).forEach(([nid, node]) => {
      const pCard = $(`card-${nid}`);
      if (!pCard || !node.children_ids?.length) return;
      const pRect = pCard.getBoundingClientRect();
      const x1 = (pRect.right - lRect.left) / zoomScale;
      const y1 = (pRect.top - lRect.top + pRect.height / 2) / zoomScale;

      node.children_ids.forEach((cid) => {
        const cCard = $(`card-${cid}`);
        if (!cCard) return;
        const cRect = cCard.getBoundingClientRect();
        const x2 = (cRect.left - lRect.left) / zoomScale;
        const y2 = (cRect.top - lRect.top + cRect.height / 2) / zoomScale;
        const dx = Math.abs(x2 - x1) / 2;
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`);
        path.setAttribute('fill', 'none');
        const active = activePath.has(nid) && activePath.has(cid);
        path.setAttribute('stroke', active ? 'var(--accent)' : 'var(--border-color)');
        path.setAttribute('stroke-width', active ? '3' : '1.5');
        path.setAttribute('style', active ? 'filter: drop-shadow(0 0 3px var(--accent)); opacity: 0.95;' : 'opacity: 0.6;');
        svg.appendChild(path);
      });
    });
  }

  setTimeout(drawConnections, 50);
  if (currentResizeListener) window.removeEventListener('resize', currentResizeListener);
  currentResizeListener = drawConnections;
  window.addEventListener('resize', currentResizeListener);
}

// ── Session List Sidebar ─────────────────────────────────────────────────────
function renderSessionList(sessions) {
  sessionListContainer.innerHTML = '';
  if (!sessions?.length) {
    sessionListContainer.innerHTML = '<p style="opacity:0.7;">No previous sessions found.</p>';
    return;
  }
  const activeStored = localStorage.getItem('forge_active_session_id');
  sessions.forEach((s) => {
    const item = document.createElement('div');
    item.className = `tree-node-card${activeStored === s.session_id ? ' active-session' : ''}`;
    item.style.cursor = 'pointer';
    item.style.marginBottom = '8px';
    const when = s.created_at ? new Date(s.created_at).toLocaleString() : '';
    item.innerHTML = `
      <div class="node-meta"><span class="node-type-badge">${s.node_count} nodes</span></div>
      <div class="node-content-excerpt">${escHtml(s.label || s.preview || '(empty)')}</div>
      <div style="font-size:11px; opacity:0.6; margin-top:4px;">${escHtml(when)}</div>
      <div class="node-actions">
        <button class="node-btn rename-session-btn">${ICONS.EDIT} Rename</button>
        <button class="node-btn delete-session-btn">${ICONS.TRASH} Delete</button>
      </div>`;

    item.addEventListener('click', () => {
      document.querySelectorAll('#session-list-container .tree-node-card').forEach((c) => c.classList.remove('active-session'));
      item.classList.add('active-session');
      localStorage.setItem('forge_active_session_id', s.session_id);
      sendEvent('load_session', { data: { session_id: s.session_id } });
    });
    item.querySelector('.rename-session-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      const val = prompt('Label for this session:', s.label || '');
      if (val !== null) sendEvent('rename_session', { data: { session_id: s.session_id, label: val.trim() } });
    });
    item.querySelector('.delete-session-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      if (confirm('Delete this saved session permanently?')) sendEvent('delete_session', { data: { session_id: s.session_id } });
    });
    sessionListContainer.appendChild(item);
  });
}

// ── WebSocket Lifecycle ──────────────────────────────────────────────────────
$('btn-reconnect').addEventListener('click', () => location.reload());
socket.addEventListener('close', () => {
  $('connection-banner').classList.remove('hidden');
  sendBtn.disabled = true;
  userInput.disabled = true;
});
socket.addEventListener('error', () => $('connection-banner').classList.remove('hidden'));

socket.onopen = () => {
  sendEvent('get_config');
  sendEvent('list_sessions');
};

socket.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  if (msg.type === 'config') {
    $('cfg-key').value   = msg.data.API_KEY || '';
    $('cfg-base').value  = msg.data.API_BASE || '';
    $('cfg-model').value = msg.data.MODEL || '';
    $('cfg-dir').value   = msg.data.AGENT_WORK_DIR || '';
    $('cfg-theme').value = msg.data.THEME || 'dark';
    applyTheme(msg.data.THEME);
  } else if (msg.type === 'chat_history') {
    renderChatHistory(msg.messages);
  } else if (msg.type === 'tree_data') {
    if (msg.session_id) localStorage.setItem('forge_active_session_id', msg.session_id);
    renderTreeView(msg.nodes, msg.root_id, msg.active_node_id);
  } else if (msg.type === 'session_list') {
    renderSessionList(msg.sessions);
  } else if (msg.type === 'status') {
    const clean = (msg.content || '').replace(/[\r\n]/g, '').trim();
    if (clean) {
      statusBar.textContent = clean;
      if (/^(File uploaded|File attached|Session saved)/.test(clean)) appendOutputMessage(`${ICONS.CHECK} ${clean}`, 'status-msg');
    }
  } else if (msg.type === 'indexing_progress') {
    statusBar.textContent = `${msg.filename}: ${msg.message} (${msg.progress_pct}%)`;
    if (msg.step === 'indexed') appendOutputMessage(`${ICONS.CHECK} Indexed <strong>${escHtml(msg.filename)}</strong> (${msg.chunks_count} chunks)`, 'status-msg');
    else if (msg.step === 'error') appendOutputMessage(`${ICONS.ALERT} ${escHtml(msg.message)}`, 'error-response');
  } else if (msg.type === 'summarised') {
    appendOutputMessage(`${ICONS.ZAP} Summary: ${msg.content}`, 'status-msg');
    statusBar.textContent = '';
  } else if (msg.type === 'tool_start') {
    statusBar.textContent = msg.content;
    addToolRow(ICONS.GEAR, msg.content, 'tool-start');
  } else if (msg.type === 'tool_done') {
    statusBar.textContent = '';
    addToolRow(ICONS.CHECK, msg.content, 'tool-done', msg.tokens);
  } else if (msg.type === 'token') {
    statusBar.textContent = '';
    appendToken(msg.content);
  } else if (msg.type === 'token_count') {
    sessionTotalTokens = msg.content;
    const b = msg.breakdown;
    if (b) {
      const saved = b.pruned_savings > 0 ? ` <span class="pruned-savings-pill">Saved ~${b.pruned_savings.toLocaleString()} tok</span>` : '';
      statusBar.innerHTML = `<span>Context: ~${b.context_total.toLocaleString()} tok</span>${saved} <span class="turn-token-summary">(Turn: ~${b.turn_total.toLocaleString()} tok)</span>`;
      const div = document.createElement('div');
      div.className = 'turn-summary-divider';
      div.textContent = `Turn • ~${b.turn_total.toLocaleString()} tok (You: ~${b.user} • Tools: ~${b.tools} • Agent: ~${b.agent}${b.pruned_savings > 0 ? ` • Saved ~${b.pruned_savings}` : ''})`;
      logsDiv.appendChild(div);
      logsDiv.scrollTop = logsDiv.scrollHeight;
    } else {
      statusBar.textContent = `Context: ~${Number(msg.content).toLocaleString()} tokens`;
    }
  } else if (msg.type === 'done') {
    finaliseAgentBubble();
    setGenerating(false);
    statusBar.textContent = '';
    sendEvent('list_sessions');
  } else if (msg.type === 'error') {
    finaliseAgentBubble();
    appendOutputMessage(`${ICONS.ALERT} ${escHtml(msg.content)}`, 'error-response');
    setGenerating(false);
    statusBar.textContent = '';
  }
};

// ── UI Controls & Modals ─────────────────────────────────────────────────────
function setGenerating(active) {
  btnStop.classList.toggle('hidden', !active);
  sendBtn.classList.toggle('hidden', active);
  unifiedConsole?.classList.toggle('generating', active);
}

$('toggle-settings').addEventListener('click', () => {
  settingsPanel.classList.toggle('hidden');
  treeViewPanel.classList.add('hidden');
});
$('close-settings').addEventListener('click', () => settingsPanel.classList.add('hidden'));
$('cancel-settings').addEventListener('click', () => settingsPanel.classList.add('hidden'));
settingsPanel.addEventListener('click', (e) => { if (e.target === settingsPanel) settingsPanel.classList.add('hidden'); });

$('toggle-key-visibility').addEventListener('click', () => {
  const input = $('cfg-key');
  const show = input.type === 'password';
  input.type = show ? 'text' : 'password';
  $('toggle-key-visibility').innerHTML = show ? ICONS.EYE_OFF : ICONS.EYE;
});

$('save-settings').addEventListener('click', () => {
  const data = {
    API_KEY:        $('cfg-key').value.trim(),
    API_BASE:       $('cfg-base').value.trim(),
    MODEL:          $('cfg-model').value.trim(),
    AGENT_WORK_DIR: $('cfg-dir').value.trim(),
    THEME:          $('cfg-theme').value,
  };
  sendEvent('save_config', { data });
  applyTheme(data.THEME);
  settingsPanel.classList.add('hidden');
  setTimeout(() => sendEvent('get_config'), 250);
});

$('btn-tree-view').addEventListener('click', () => {
  treeViewPanel.classList.toggle('hidden');
  settingsPanel.classList.add('hidden');
  if (!treeViewPanel.classList.contains('hidden')) {
    sendEvent('get_config');
    if (Object.keys(latestTreeNodes).length) renderTreeView(latestTreeNodes, 'node_root', latestActiveNodeId);
    panX = 40; panY = 40; zoomScale = 1.0;
    updateTreeTransform();
    window.dispatchEvent(new Event('resize'));
  }
});
$('close-tree-view').addEventListener('click', () => treeViewPanel.classList.add('hidden'));

$('btn-toggle-sidebar')?.addEventListener('click', () => appSidebar?.classList.toggle('collapsed'));
$('btn-fetch-session').addEventListener('click', () => sendEvent('list_sessions'));
$('btn-new-session').addEventListener('click', () => sendEvent('clear'));
$('btn-undo').addEventListener('click', () => { if (confirm('Remove active turn and its side branch?')) sendEvent('undo'); });
$('btn-summarise').addEventListener('click', () => {
  if (confirm('Summarise history to save tokens?')) {
    sendEvent('summarise');
    statusBar.textContent = 'Summarising history…';
  }
});

btnBranchPrev?.addEventListener('click', () => {
  const parentId = latestTreeNodes[latestActiveNodeId]?.parent_id;
  if (!parentId) {
    statusBar.textContent = 'Already at session root.';
    return;
  }
  sendEvent('set_active', { content: parentId });
  statusBar.textContent = 'Switched to previous turn. New messages will branch from here.';
});

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    settingsPanel.classList.add('hidden');
    treeViewPanel.classList.add('hidden');
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
    e.preventDefault();
    appSidebar?.classList.toggle('collapsed');
  }
});

// ── Prompt Input ─────────────────────────────────────────────────────────────
function dispatchMessage() {
  const txt = userInput.value.trim();
  if (!txt) return;
  appendOutputMessage(txt, 'user-query', 'You: ', Math.max(1, Math.floor(txt.length / 4)));
  sendEvent('user_message', { content: txt });
  setGenerating(true);
  userInput.value = '';
  userInput.style.height = 'auto';
  if (attachedChipsTray) attachedChipsTray.innerHTML = '';
}

userInput.addEventListener('input', () => {
  userInput.style.height = 'auto';
  userInput.style.height = `${Math.min(userInput.scrollHeight, 180)}px`;
  const chat = $('terminal-chat');
  if (chat) chat.scrollTop = chat.scrollHeight;
});
userInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    dispatchMessage();
  }
});
sendBtn.addEventListener('click', dispatchMessage);
btnStop.addEventListener('click', () => { sendEvent('stop_generation'); setGenerating(false); });

// ── File Attachment & Drag-and-Drop ──────────────────────────────────────────
const recentlyAttached = new Set();

function attachFile(name, path) {
  if (!name || !path) return;
  const key = `${name}::${path}`;
  if (recentlyAttached.has(key)) return;
  recentlyAttached.add(key);
  setTimeout(() => recentlyAttached.delete(key), 1500);
  if (socket.readyState !== WebSocket.OPEN) return;

  sendEvent('attach_file', { name, path });
  appendOutputMessage(`${ICONS.CLIP} Attaching: ${escHtml(name)}`, 'status-msg');
  if (attachedChipsTray) {
    const chip = document.createElement('span');
    chip.className = 'attached-chip';
    chip.innerHTML = `<span>${escHtml(name)}</span><button type="button" class="attached-chip-remove">×</button>`;
    chip.querySelector('.attached-chip-remove').addEventListener('click', () => chip.remove());
    attachedChipsTray.appendChild(chip);
  }
}

async function handleFiles(files) {
  for (const file of files || []) {
    if (file.path) { attachFile(file.name, file.path); continue; }
    try {
      const base64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(',') + 1));
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      const res = await fetch('http://localhost:8765/api/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: file.name, content_base64: base64 }),
      });
      if (!res.ok) throw new Error(res.statusText);
      const data = await res.json();
      attachFile(data.name, data.path);
    } catch (err) {
      appendOutputMessage(`${ICONS.ALERT} Upload failed for ${escHtml(file.name)}: ${escHtml(err.message)}`, 'error-response');
    }
  }
}

const filePicker = $('file-picker-input');
$('btn-attach-file')?.addEventListener('click', () => filePicker?.click());
filePicker?.addEventListener('change', () => {
  if (filePicker.files?.length) { handleFiles(filePicker.files); filePicker.value = ''; }
});

function attachPath() {
  const path = $('path-input')?.value.trim();
  if (!path) return;
  attachFile(path.split(/[\\/]/).pop(), path);
  $('path-input').value = '';
}
$('attach-path-btn')?.addEventListener('click', attachPath);
$('path-input')?.addEventListener('keypress', (e) => { if (e.key === 'Enter') attachPath(); });

let dragCounter = 0;
window.addEventListener('dragenter', (e) => { e.preventDefault(); dragCounter++; dragDropOverlay?.classList.remove('hidden'); });
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('dragleave', (e) => { e.preventDefault(); if (--dragCounter <= 0) { dragCounter = 0; dragDropOverlay?.classList.add('hidden'); } });
window.addEventListener('drop', (e) => {
  e.preventDefault();
  dragCounter = 0;
  dragDropOverlay?.classList.add('hidden');
  if (e.dataTransfer?.files?.length) handleFiles(e.dataTransfer.files);
});

if (window.__TAURI__) {
  try {
    const win = window.__TAURI__.webviewWindow?.getCurrentWebviewWindow?.();
    win?.onDragDropEvent?.((ev) => {
      const t = ev?.payload?.type;
      if (t === 'drop') {
        dragDropOverlay?.classList.add('hidden');
        (ev.payload.paths || []).forEach((p) => attachFile(p.split(/[\\/]/).pop(), p));
      } else if (t === 'enter' || t === 'over') dragDropOverlay?.classList.remove('hidden');
      else dragDropOverlay?.classList.add('hidden');
    });
  } catch (_) {}
}

window.addEventListener('beforeunload', () => {
  if (socket.readyState !== WebSocket.OPEN) return;
  const lines = Array.from(logsDiv.querySelectorAll('.msg-bubble, .tool-row')).map((el) => el.innerText);
  sendEvent('save_session', {
    filename: `session_${SESSION_START.toISOString().replace(/[:.]/g, '-')}.txt`,
    content: `Session: ${SESSION_START.toLocaleString()} (~${sessionTotalTokens} tok)\n` + lines.join('\n'),
  });
});
