const messagesEl = document.getElementById("messages");
const chatForm = document.getElementById("chat-form");
const chatInput = document.getElementById("chat-input");
const uploadForm = document.getElementById("upload-form");
const uploadStatus = document.getElementById("upload-status");
const docList = document.getElementById("document-list");
const scopeHint = document.getElementById("scope-hint");
const convList = document.getElementById("conversation-list");
const newConvBtn = document.getElementById("new-conversation");

let history = [];
let currentConversationId = null;
let scopedDocumentIds = [];
let apiKey = localStorage.getItem("apiKey") || "";

function apiHeaders(extra = {}) {
  if (apiKey) extra["Authorization"] = `Bearer ${apiKey}`;
  return extra;
}

async function apiFetch(url, options = {}) {
  options.headers = apiHeaders(options.headers || {});
  const resp = await fetch(url, options);
  if (resp.status === 401) {
    promptForApiKey();
    throw new Error("Unauthorized. Enter the API key to continue.");
  }
  return resp;
}

function promptForApiKey() {
  const key = window.prompt("Enter API key:");
  if (key === null) return;
  apiKey = key.trim();
  localStorage.setItem("apiKey", apiKey);
  loadDocuments();
  renderConversations();
}

async function ensureAuthConfigured() {
  const health = await fetch("/health").then((r) => r.json());
  if (health.auth_required && !apiKey) promptForApiKey();
}

function addMessage(role, text) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  const label = document.createElement("div");
  label.className = "msg-label";
  label.textContent = role === "user" ? "You" : "SupportIQ";
  const body = document.createElement("div");
  if (role === "assistant") {
    body.innerHTML = renderMarkdown(text);
  } else {
    body.textContent = text;
  }
  el.append(label, body);
  messagesEl.appendChild(el);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return el;
}

function addSources(el, sources) {
  if (!sources || !sources.length) return;
  const wrap = document.createElement("div");
  wrap.className = "sources";
  const details = document.createElement("details");
  details.open = false;
  const summary = document.createElement("summary");
  summary.textContent = `${sources.length} source(s)`;
  details.appendChild(summary);
  sources.forEach((s, i) => {
    const div = document.createElement("div");
    div.className = "source";
    div.textContent = `[${i + 1}] (p.${s.page_number}) score ${s.score.toFixed(2)}: ${s.content}`;
    details.appendChild(div);
  });
  wrap.appendChild(details);
  el.appendChild(wrap);
}

async function sendChat(message, onToken) {
  const resp = await apiFetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      history,
      top_k: 5,
      conversation_id: currentConversationId,
      document_ids: scopedDocumentIds.length ? scopedDocumentIds : null,
    }),
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      detail = (await resp.json()).detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }

  let sources = [];
  let reply = "";

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "";
  let data = "";

  const flushEvent = () => {
    if (event === "sources") {
      sources = JSON.parse(data).sources || [];
    } else if (event === "token") {
      reply += JSON.parse(data).text;
      onToken && onToken(reply);
    } else if (event === "error") {
      const err = new Error(JSON.parse(data).message);
      err.providerError = true;
      throw err;
    } else if (event === "done") {
      return JSON.parse(data);
    }
    return null;
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (line === "") {
        const meta = flushEvent();
        if (meta) return { reply, sources, meta };
        event = "";
        data = "";
      } else if (line.startsWith("event:")) {
        event = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        data += line.slice(5).trim();
      }
    }
  }
  if (event && data) {
    const meta = flushEvent();
    if (meta) return { reply, sources, meta };
  }
  return { reply, sources, meta: null };
}

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = chatInput.value.trim();
  if (!message) return;

  addMessage("user", message);
  chatInput.value = "";
  chatInput.disabled = true;
  const pending = addMessage("assistant", "");
  pending.classList.add("typing");

  const bodyEl = pending.querySelector("div:last-child");
  let sources = [];
  let reply = "";

  try {
    if (!currentConversationId) {
      const created = await apiFetch("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      }).then((r) => r.json());
      currentConversationId = created.id;
      renderConversations();
    }
    const result = await sendChat(message, (text) => {
      bodyEl.innerHTML = renderMarkdown(text);
      messagesEl.scrollTop = messagesEl.scrollHeight;
    });
    sources = result.sources;
    reply = result.reply;
  } catch (err) {
    const hint =
      err && err.name === "TypeError"
        ? ". Is the backend running?"
        : "";
    reply = `Error: ${err.message}${hint}`;
  } finally {
    pending.classList.remove("typing");
    bodyEl.innerHTML = renderMarkdown(reply);
    addSources(pending, sources);
    if (reply && !reply.startsWith("Error")) {
      history.push({ role: "user", content: message });
      history.push({ role: "assistant", content: reply });
    }
    chatInput.disabled = false;
    chatInput.focus();
  }
});

uploadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = document.getElementById("file").files[0];
  if (!file) return;

  uploadStatus.textContent = "Ingestingâ€¦";
  uploadStatus.className = "status";
  const formData = new FormData();
  formData.append("file", file);
  const title = document.getElementById("title").value.trim();
  if (title) formData.append("title", title);

  try {
    const resp = await apiFetch("/api/documents/upload", { method: "POST", body: formData });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    uploadStatus.textContent = `Ingesting ${data.filename}â€¦`;
    uploadForm.reset();

    const poll = setInterval(async () => {
      try {
        const d = await apiFetch(`/api/documents/${data.document_id}`).then((r) => r.json());
        if (d.status === "ready") {
          clearInterval(poll);
          uploadStatus.textContent = `Ingested: ${d.chunk_count} chunk(s)`;
          uploadStatus.className = "status";
          loadDocuments();
        } else if (d.status === "failed") {
          clearInterval(poll);
          uploadStatus.textContent = `Failed: ${d.error_message || "unknown error"}`;
          uploadStatus.className = "status error";
          loadDocuments();
        }
      } catch (err) {
        clearInterval(poll);
        uploadStatus.textContent = `Error: ${err.message}`;
        uploadStatus.className = "status error";
      }
    }, 1000);
  } catch (err) {
    uploadStatus.textContent = `Error: ${err.message}`;
    uploadStatus.className = "status error";
  }
});

async function loadDocuments() {
  try {
    const resp = await apiFetch("/api/documents");
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    docList.innerHTML = "";
    if (!data.documents.length) {
      const li = document.createElement("li");
      li.textContent = "No documents yet";
      li.className = "muted";
      docList.appendChild(li);
      return;
    }
    data.documents.forEach((doc) => {
      const li = document.createElement("li");

      const check = document.createElement("input");
      check.type = "checkbox";
      check.title = "Scope chat to this document";
      check.checked = scopedDocumentIds.includes(doc.id);
      check.addEventListener("change", () => {
        if (check.checked) {
          scopedDocumentIds.push(doc.id);
        } else {
          scopedDocumentIds = scopedDocumentIds.filter((id) => id !== doc.id);
        }
        updateScopeHint();
      });

      const info = document.createElement("div");
      info.style.flex = "1";
      const title = document.createElement("div");
      title.className = "doc-title";
      title.textContent = doc.title;
      title.title = doc.title;
      const meta = document.createElement("div");
      meta.className = "doc-meta";
      meta.textContent = `${doc.chunk_count} chunk(s) Â· ${doc.status}`;
      info.append(title, meta);

      const del = document.createElement("button");
      del.className = "delete";
      del.textContent = "âœ•";
      del.title = "Delete document";
      del.addEventListener("click", async () => {
        const resp = await apiFetch(`/api/documents/${doc.id}`, { method: "DELETE" });
        if (resp.ok) {
          scopedDocumentIds = scopedDocumentIds.filter((id) => id !== doc.id);
          updateScopeHint();
          loadDocuments();
        }
      });

      li.append(check, info, del);
      docList.appendChild(li);
    });
    updateScopeHint();
  } catch (err) {
    const li = document.createElement("li");
    li.textContent = `Error: ${err.message}`;
    li.className = "status error";
    docList.appendChild(li);
  }
}

function updateScopeHint() {
  scopeHint.textContent = scopedDocumentIds.length
    ? `${scopedDocumentIds.length} scoped`
    : "all docs";
}

function clearMessages() {
  messagesEl.innerHTML = "";
  history = [];
}

async function newConversation() {
  currentConversationId = null;
  clearMessages();
  chatInput.disabled = false;
  chatInput.focus();
  renderConversations();
}

async function loadConversation(id) {
  const resp = await apiFetch(`/api/conversations/${id}`);
  if (!resp.ok) return;
  const data = await resp.json();
  currentConversationId = id;
  clearMessages();
  data.messages.forEach((m) => addMessage(m.role === "assistant" ? "assistant" : "user", m.content));
  history = data.messages.map((m) => ({ role: m.role, content: m.content }));
  renderConversations();
}

async function renderConversations() {
  try {
    const resp = await apiFetch("/api/conversations");
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    convList.innerHTML = "";
    if (!data.length) {
      const li = document.createElement("li");
      li.textContent = "No conversations yet";
      li.className = "muted";
      convList.appendChild(li);
      return;
    }
    data.forEach((conv) => {
      const li = document.createElement("li");
      if (conv.id === currentConversationId) li.classList.add("active");
      const title = document.createElement("div");
      title.className = "doc-title";
      title.textContent = conv.title;
      title.title = conv.title;
      const meta = document.createElement("div");
      meta.className = "doc-meta";
      meta.textContent = `${conv.message_count} message(s)`;
      const del = document.createElement("button");
      del.className = "delete";
      del.textContent = "âœ•";
      del.title = "Delete conversation";
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        await apiFetch(`/api/conversations/${conv.id}`, { method: "DELETE" });
        if (currentConversationId === conv.id) {
          currentConversationId = null;
          clearMessages();
        }
        renderConversations();
      });
      li.append(title, meta, del);
      li.addEventListener("click", () => loadConversation(conv.id));
      convList.appendChild(li);
    });
  } catch (err) {
    const li = document.createElement("li");
    li.textContent = `Error: ${err.message}`;
    li.className = "status error";
    convList.appendChild(li);
  }
}

newConvBtn.addEventListener("click", newConversation);

(async () => {
  await ensureAuthConfigured();
  renderConversations();
  loadDocuments();
})();

