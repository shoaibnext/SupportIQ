'use strict';

const apiKey = localStorage.getItem('apiKey') || '';

function apiHeaders(extra = {}) {
  if (apiKey) extra['Authorization'] = `Bearer ${apiKey}`;
  return extra;
}

async function apiFetch(url, options = {}) {
  options.headers = apiHeaders(options.headers || {});
  const resp = await fetch(url, options);
  if (resp.status === 401) {
    promptForApiKey();
    throw new Error('Unauthorized. Enter the API key to continue.');
  }
  return resp;
}

function promptForApiKey() {
  const key = window.prompt('Enter API key:');
  if (key === null) return;
  apiKey = key.trim();
  localStorage.setItem('apiKey', apiKey);
  loadCases();
  loadDocuments();
}

async function ensureAuthConfigured() {
  const health = await fetch('/health').then((r) => r.json());
  if (health.auth_required && !apiKey) promptForApiKey();
}

function el(id) {
  return document.getElementById(id);
}

function setView(name) {
  document.querySelectorAll('.nav__item').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === name);
  });
  document.querySelectorAll('.panel').forEach((p) => {
    p.classList.toggle('hidden', p.id !== `view-${name}`);
  });
  if (name === 'evaluations') loadBenchmarks();
  if (name === 'traces') loadTraces();
}

/* ---------------- Cases ---------------- */

let currentCaseId = null;

async function loadCases() {
  try {
    const resp = await apiFetch('/api/cases');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const cases = await resp.json();
    const list = el('cases');
    list.innerHTML = '';
    el('case-count').textContent = `${cases.length} open`;
    cases.forEach((c) => {
      const li = document.createElement('li');
      li.className = 'case-item';
      li.innerHTML = `
        <div class="case-item__id">#${c.id} <span class="case-item__status">${c.status}</span></div>
        <div class="case-item__customer">${escapeHtml(c.customer)}</div>
        <div class="case-item__issue">${escapeHtml(c.issue)} · ${escapeHtml(c.product)}</div>
        <div class="case-item__preview muted">${escapeHtml(c.preview)}</div>`;
      li.addEventListener('click', () => {
        document.querySelectorAll('.case-item').forEach((x) => x.classList.remove('active'));
        li.classList.add('active');
        selectCase(c.id);
      });
      list.appendChild(li);
    });
  } catch (err) {
    el('cases').innerHTML = `<li class="status error">Error: ${escapeHtml(err.message)}</li>`;
  }
}

async function selectCase(id) {
  currentCaseId = id;
  try {
    const resp = await apiFetch(`/api/cases/${id}`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    el('case-empty').classList.add('hidden');
    el('case-thread').classList.remove('hidden');
    el('case-head').innerHTML = `
      <div class="case-head__title">Case #${data.id}</div>
      <div class="case-head__meta">
        <span><b>Customer</b> ${escapeHtml(data.customer)}</span>
        <span><b>Product</b> ${escapeHtml(data.product)}</span>
        <span><b>Issue</b> ${escapeHtml(data.issue)}</span>
        <span class="case-item__status">${data.status}</span>
      </div>`;
    renderThread(data.messages);
  } catch (err) {
    el('thread').innerHTML = `<div class="status error">Error: ${escapeHtml(err.message)}</div>`;
  }
}

function renderThread(messages) {
  const thread = el('thread');
  thread.innerHTML = '';
  messages.forEach((m) => {
    const isUser = m.role === 'user';
    const wrap = document.createElement('div');
    wrap.className = `bubble ${isUser ? 'bubble--customer' : 'bubble--assistant'}`;
    const label = document.createElement('div');
    label.className = 'bubble__label';
    label.textContent = isUser ? 'Customer' : 'SupportIQ';
    const body = document.createElement('div');
    body.className = 'bubble__body';
    body.innerHTML = renderMarkdown(m.content || '');
    wrap.append(label, body);

    if (!isUser && m.meta) {
      wrap.appendChild(renderAssistantMeta(m.meta));
    }
    thread.appendChild(wrap);
  });
  thread.scrollTop = thread.scrollHeight;
}

function renderAssistantMeta(meta) {
  const box = document.createElement('div');
  box.className = 'assistant-meta';

  if (meta.tool) {
    const tool = document.createElement('div');
    tool.className = 'tool-call';
    tool.innerHTML = `
      <div class="tool-call__head">✓ ${escapeHtml(meta.tool.name)} ·
        ${meta.tool.execution_ms} ms</div>
      <div class="tool-call__args">ticket_id: ${escapeHtml(meta.tool.arguments.ticket_id)}</div>
      <div class="tool-call__result">${escapeHtml(meta.tool.result)}</div>`;
    box.appendChild(tool);
  }

  if (meta.sources && meta.sources.length) {
    const src = document.createElement('details');
    src.className = 'sources';
    src.open = true;
    const summary = document.createElement('summary');
    summary.textContent = `Sources (${meta.sources.length})`;
    src.appendChild(summary);
    meta.sources.forEach((s) => {
      const d = document.createElement('div');
      d.className = 'source';
      d.innerHTML = `<b>${escapeHtml(s.document_title)}</b> · p.${s.page_number} ·
        score ${s.score.toFixed(2)}<div class="source__text">${escapeHtml(s.content)}</div>`;
      src.appendChild(d);
    });
    box.appendChild(src);
  }

  const conf = document.createElement('div');
  const level = meta.confidence >= 0.6 ? 'high' : 'low';
  conf.className = `confidence confidence--${level}`;
  conf.textContent = `Confidence: ${level === 'high' ? 'High' : 'Low'} (${meta.confidence.toFixed(2)})`;
  box.appendChild(conf);

  if (meta.escalate) {
    const esc = document.createElement('div');
    esc.className = 'escalate';
    esc.textContent = '⚠ Insufficient evidence — recommend escalating to a support agent.';
    box.appendChild(esc);
  }

  const actions = document.createElement('div');
  actions.className = 'msg-actions';
  actions.innerHTML = `<button type="button">Send Reply</button><button type="button" class="ghost">Escalate</button>`;
  box.appendChild(actions);

  return box;
}

el('case-composer').addEventListener('submit', async (e) => {
  e.preventDefault();
  const input = el('case-input');
  const message = input.value.trim();
  if (!message || !currentCaseId) return;

  const messages = JSON.parse(JSON.stringify(currentCaseMessages));
  renderThread([...messages, { role: 'user', content: message }]);
  input.value = '';
  input.disabled = true;

  const pending = appendPending('SupportIQ');
  try {
    const resp = await apiFetch(`/api/cases/${currentCaseId}/assistant`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message,
        history: messages.map((m) => ({ role: m.role, content: m.content })),
      }),
    });
    if (!resp.ok) {
      const detail = (await resp.json().catch(() => ({}))).detail || `HTTP ${resp.status}`;
      throw new Error(detail);
    }
    const data = await resp.json();
    messages.push({ role: 'user', content: message });
    messages.push({ role: 'assistant', content: data.reply, meta: data });
    currentCaseMessages = messages;
    renderThread(messages);
  } catch (err) {
    pending.body.innerHTML = `<span class="status error">Error: ${escapeHtml(err.message)}</span>`;
  } finally {
    input.disabled = false;
    input.focus();
  }
});

let currentCaseMessages = [];

function appendPending(labelText) {
  const thread = el('thread');
  const wrap = document.createElement('div');
  wrap.className = 'bubble bubble--assistant typing';
  const label = document.createElement('div');
  label.className = 'bubble__label';
  label.textContent = labelText;
  const body = document.createElement('div');
  body.className = 'bubble__body';
  body.textContent = 'Analyzing…';
  wrap.append(label, body);
  thread.appendChild(wrap);
  thread.scrollTop = thread.scrollHeight;
  return { body };
}

/* ---------------- Knowledge ---------------- */

let scopedDocumentIds = [];

async function loadDocuments() {
  try {
    const resp = await apiFetch('/api/documents');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    const list = el('document-list');
    list.innerHTML = '';
    el('doc-count').textContent = `${data.documents.length} docs`;
    if (!data.documents.length) {
      list.innerHTML = '<li class="muted">No documents yet</li>';
      return;
    }
    data.documents.forEach((doc) => {
      const li = document.createElement('li');
      const title = document.createElement('div');
      title.className = 'doc-title';
      title.textContent = `${doc.title} — ${doc.chunk_count} chunks (${doc.status})`;
      const del = document.createElement('button');
      del.className = 'delete';
      del.textContent = '✕';
      del.addEventListener('click', async () => {
        await apiFetch(`/api/documents/${doc.id}`, { method: 'DELETE' });
        loadDocuments();
      });
      li.append(title, del);
      list.appendChild(li);
    });
  } catch (err) {
    el('document-list').innerHTML = `<li class="status error">Error: ${escapeHtml(err.message)}</li>`;
  }
}

el('upload-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const file = el('file').files[0];
  if (!file) return;
  el('upload-status').textContent = 'Ingesting…';
  el('upload-status').className = 'status';
  const formData = new FormData();
  formData.append('file', file);
  const title = el('title').value.trim();
  if (title) formData.append('title', title);
  try {
    const resp = await apiFetch('/api/documents/upload', { method: 'POST', body: formData });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    el('upload-status').textContent = `Ingesting ${data.filename}…`;
    el('upload-form').reset();
    const poll = setInterval(async () => {
      const d = await apiFetch(`/api/documents/${data.document_id}`).then((r) => r.json());
      if (d.status === 'ready') {
        clearInterval(poll);
        el('upload-status').textContent = `Ingested: ${d.chunk_count} chunk(s)`;
        loadDocuments();
      } else if (d.status === 'failed') {
        clearInterval(poll);
        el('upload-status').textContent = `Failed: ${d.error_message || 'unknown'}`;
        el('upload-status').className = 'status error';
      }
    }, 1000);
  } catch (err) {
    el('upload-status').textContent = `Error: ${err.message}`;
    el('upload-status').className = 'status error';
  }
});

/* ---------------- Evaluations ---------------- */

async function loadBenchmarks() {
  try {
    const resp = await apiFetch('/api/evaluations/benchmarks');
    const data = await resp.json();
    if (!data) {
      el('eval-status').textContent = 'No evaluation run yet. Click "Run Evaluation".';
      el('eval-cards').innerHTML = '';
      el('eval-detail').innerHTML = '';
      return;
    }
    renderEvaluation(data);
  } catch (err) {
    el('eval-status').textContent = `Error: ${err.message}`;
  }
}

async function runEvaluation() {
  el('eval-status').textContent = 'Running evaluation…';
  el('run-eval').disabled = true;
  try {
    const resp = await apiFetch('/api/evaluations/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ top_k: 5 }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    renderEvaluation(data);
    el('eval-status').textContent = `Run complete · ${data.run_at}`;
  } catch (err) {
    el('eval-status').textContent = `Error: ${err.message}`;
  } finally {
    el('run-eval').disabled = false;
  }
}

function renderEvaluation(data) {
  const cards = [
    ['Retrieval Recall', `${data.retrieval_recall_pct}%`],
    ['Groundedness', `${data.grounded_pct}%`],
    ['Task Success', `${data.task_success_pct}%`],
    ['Tool Correctness', `${data.tool_correctness_pct}%`],
    ['P50 Latency', `${data.p50_latency_ms} ms`],
    ['P95 Latency', `${data.p95_latency_ms} ms`],
  ];
  el('eval-cards').innerHTML = cards
    .map(
      (c) => `<div class="eval-card"><div class="eval-card__value">${c[1]}</div>
        <div class="eval-card__label">${c[0]}</div></div>`
    )
    .join('');

  el('eval-detail').innerHTML = `
    <h3>Per-case detail (${data.cases} questions)</h3>
    <table class="eval-table">
      <thead><tr><th>Question</th><th>Hit</th><th>Top score</th><th>Answer F1</th><th>Latency</th></tr></thead>
      <tbody>
        ${data.detail
          .map(
            (d) => `<tr><td>${escapeHtml(d.question)}</td>
              <td>${d.hit ? '✓' : '✗'}</td>
              <td>${d.top_score.toFixed(2)}</td>
              <td>${d.answer_f1.toFixed(2)}</td>
              <td>${d.latency_ms} ms</td></tr>`
          )
          .join('')}
      </tbody>
    </table>`;
}

el('run-eval').addEventListener('click', runEvaluation);

/* ---------------- Traces ---------------- */

let currentTraceId = null;

async function loadTraces() {
  try {
    const resp = await apiFetch('/api/traces');
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const traces = await resp.json();
    const list = el('trace-items');
    list.innerHTML = '';
    if (!traces.length) {
      list.innerHTML = '<li class="muted">No traces yet</li>';
      return;
    }
    traces.forEach((t) => {
      const li = document.createElement('li');
      li.className = 'case-item';
      li.innerHTML = `
        <div class="case-item__id">${t.id}
          <span class="case-item__status case-item__status--${t.result}">${t.result}</span></div>
        <div class="case-item__preview muted">${escapeHtml(t.question || '')}</div>
        <div class="case-item__issue">${t.provider} · ${t.total_ms} ms</div>`;
      li.addEventListener('click', () => selectTrace(t.id));
      list.appendChild(li);
    });
  } catch (err) {
    el('trace-items').innerHTML = `<li class="status error">Error: ${escapeHtml(err.message)}</li>`;
  }
}

async function selectTrace(id) {
  currentTraceId = id;
  try {
    const resp = await apiFetch(`/api/traces/${id}`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const t = await resp.json();
    const steps = [
      ['Request', t.request_ms],
      ['Retrieval', t.retrieval_ms],
      ['LLM', t.llm_ms],
      ['Tool', t.tool ? t.tool.execution_ms : 0],
      ['Response', t.response_ms],
    ];
    const chunks = (t.chunks || [])
      .map(
        (c, i) => `<li><b>${escapeHtml(c.document_title)}</b> · p.${c.page_number} ·
          score ${c.score.toFixed(2)}</li>`
      )
      .join('');
    el('trace-detail').innerHTML = `
      <div class="trace-head">
        <div class="case-item__id">${t.id}</div>
        <div class="case-item__status case-item__status--${t.result}">${t.result}</div>
      </div>
      <div class="trace-meta">${t.provider} · ${t.model} · ${t.total_ms} ms total</div>
      <h3>Timeline</h3>
      <div class="trace-steps">
        ${steps
          .map((s) => `<div class="trace-step"><span>${s[0]}</span><b>${s[1]} ms</b></div>`)
          .join('')}
      </div>
      ${t.tool ? `<h3>Tool call</h3><div class="tool-call">
        <div class="tool-call__head">✓ ${escapeHtml(t.tool.name)}</div>
        <div class="tool-call__result">${escapeHtml(t.tool.result)}</div></div>` : ''}
      <h3>Retrieved context (${t.chunks ? t.chunks.length : 0})</h3>
      <ul class="trace-chunks">${chunks || '<li class="muted">No chunks retrieved</li>'}</ul>
      <h3>Answer</h3>
      <div class="bubble__body">${renderMarkdown(t.answer || '')}</div>`;
  } catch (err) {
    el('trace-detail').innerHTML = `<div class="status error">Error: ${escapeHtml(err.message)}</div>`;
  }
}

/* ---------------- Provider ---------------- */

async function loadProvider() {
  try {
    const resp = await apiFetch('/api/provider');
    if (!resp.ok) return;
    const data = await resp.json();
    el('provider-select').value = data.provider;
  } catch (_) {}
}

el('provider-select').addEventListener('change', async (e) => {
  try {
    const resp = await apiFetch('/api/provider', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ provider: e.target.value }),
    });
    if (!resp.ok) throw new Error('switch failed');
    el('system-status').textContent = `● ${e.target.value} active`;
  } catch (err) {
    el('system-status').textContent = '● switch error';
  }
});

/* ---------------- Utils ---------------- */

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

document.querySelectorAll('.nav__item').forEach((b) => {
  b.addEventListener('click', () => setView(b.dataset.view));
});

(async () => {
  await ensureAuthConfigured();
  await loadProvider();
  loadCases();
  loadDocuments();
})();
