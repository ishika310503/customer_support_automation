// Shared helpers + sidebar shell for every page.

const AUTHOR = {
  name: "Ishika Gupta",
  github: "https://github.com/ishika310503/customer_support_automation",
};

const ICONS = {
  dashboard: '<path d="M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  kb: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  docs: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
};
const GITHUB_SVG = '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>';

const icon = name =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;

function renderShell(active) {
  const saved = localStorage.getItem("theme");
  if (saved) document.documentElement.dataset.theme = saved;
  const links = [
    ["dashboard", "/dashboard", "Dashboard"],
    ["inbox", "/inbox", "Agent Inbox"],
    ["chat", "/chat", "Customer Chat"],
    ["kb", "/knowledge", "Knowledge Base"],
    ["docs", "/docs", "API Docs"],
  ];
  document.getElementById("sidebar").innerHTML = `
    <div class="brand">
      <div class="brand-logo">AI</div>
      <div><div class="brand-name">SupportPilot</div><div class="brand-sub">AI Customer Support Automation</div></div>
    </div>
    <nav class="nav">
      ${links.map(([k, href, label]) =>
        `<a href="${href}" class="${k === active ? "active" : ""}">${icon(k)}<span>${label}</span>${k === "inbox" ? '<span class="count" id="nav-count" hidden></span>' : ""}</a>`).join("")}
    </nav>
    <div class="sidebar-footer">
      <div class="stack-chips">${["FastAPI", "PostgreSQL", "pgvector", "Redis", "arq", "Claude", "RAG", "Docker"].map(s => `<span>${s}</span>`).join("")}</div>
      <button class="btn btn-sm theme-toggle" id="theme-toggle">${icon("moon")} Theme</button>
      <a class="github-card" href="${AUTHOR.github}" target="_blank" rel="noopener">
        ${GITHUB_SVG}
        <div><div class="gh-title">View source on GitHub</div><div class="gh-sub">Built by ${esc(AUTHOR.name)}</div></div>
      </a>
    </div>`;
  document.getElementById("theme-toggle").onclick = () => {
    const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    window.dispatchEvent(new Event("themechange"));
  };
  refreshNavCount();
  setInterval(refreshNavCount, 15000);
}

async function refreshNavCount() {
  try {
    const pending = await api("/api/handoffs?status=pending");
    const el = document.getElementById("nav-count");
    if (el) { el.hidden = !pending.length; el.textContent = pending.length; }
  } catch { /* ignore */ }
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: opts.body ? { "Content-Type": "application/json" } : {},
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(detail);
  }
  return res.status === 204 ? null : res.json();
}

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = n => (n == null ? "–" : Number(n).toLocaleString());
const pct = n => (n == null ? "–" : `${(n * 100).toFixed(1)}%`);
const label = s => String(s ?? "–").replace(/_/g, " ").replace(/^./, c => c.toUpperCase());

function timeAgo(iso) {
  if (!iso) return "–";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  const future = s < 0, a = Math.abs(s);
  const v = a < 60 ? `${Math.round(a)}s` : a < 3600 ? `${Math.round(a / 60)}m` : a < 86400 ? `${Math.round(a / 3600)}h` : `${Math.round(a / 86400)}d`;
  return future ? `in ${v}` : `${v} ago`;
}

const PRIORITY_CLASS = { urgent: "b-critical", high: "b-serious", medium: "b-info", low: "" };
const STATUS_CLASS = { open: "b-accent", ai_responded: "b-info", awaiting_human: "b-warning", human_assigned: "b-serious", resolved: "b-good" };
const SENTIMENT_CLASS = { angry: "b-critical", negative: "b-serious", neutral: "", positive: "b-good" };
const badge = (map, v) => `<span class="badge ${map[v] ?? ""}">${esc(label(v))}</span>`;
const priorityBadge = v => badge(PRIORITY_CLASS, v);
const statusBadge = v => badge(STATUS_CLASS, v);
const sentimentBadge = v => (v ? badge(SENTIMENT_CLASS, v) : "");

function toast(text) {
  let t = document.querySelector(".toast");
  if (!t) { t = document.createElement("div"); t.className = "toast"; document.body.appendChild(t); }
  t.textContent = text;
  t.classList.add("show");
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove("show"), 2400);
}

function renderThread(messages, { showSystem = true } = {}) {
  const who = { customer: "Customer", ai: "AI assistant", agent: "Agent", system: "System" };
  return messages
    .filter(m => showSystem || m.role !== "system")
    .map(m => {
      const name = m.role === "agent" && m.author ? `${who.agent} · ${esc(m.author)}` : who[m.role];
      const sources = m.sources?.length
        ? `<div class="sources">${m.sources.map(s => `<span class="source-chip">📄 ${esc(s.title)}</span>`).join("")}</div>` : "";
      if (m.role === "system") return `<div class="msg system"><div class="bubble">${esc(m.content)}</div></div>`;
      return `<div class="msg ${m.role}"><div class="who">${name} · ${timeAgo(m.created_at)}</div><div class="bubble">${esc(m.content)}</div>${sources}</div>`;
    })
    .join("");
}
