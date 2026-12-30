"use strict";

const $ = (id) => document.getElementById(id);
const AGENTS = { GENERAL: "Documentation", ANALYSIS: "Data analysis", WORKFLOW: "Workflow", DIAGNOSTIC: "Diagnostics" };
const EXAMPLES = [
  ["GENERAL", "How do I submit a WorkChain to the daemon?"],
  ["DIAGNOSTIC", "Why did calculation 1042 fail?"],
  ["ANALYSIS", "Show calculations with a band gap above 1.2 eV"],
  ["WORKFLOW", "Relax the silicon structure with a 60 Ry cutoff"],
];

let sessionId = null;
let request = null; // AbortController of the answer being written

/* ---------- helpers ---------- */

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Can't reach the server. Check that `python -m api.server` is still running.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `The server returned an error (${response.status}).`);
  }
  return response;
}

const postJSON = (body, extra = {}) => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...extra,
});

function renderMarkdown(target, text) {
  target.innerHTML = DOMPurify.sanitize(marked.parse(text), { FORBID_TAGS: ["img", "style", "form", "input", "button"], FORBID_ATTR: ["style"] });
  for (const link of target.querySelectorAll("a")) Object.assign(link, { target: "_blank", rel: "noopener noreferrer" });
  for (const table of target.querySelectorAll("table")) {
    const wrap = el("div", { className: "table-wrap" });
    table.replaceWith(wrap);
    wrap.append(table);
  }
  for (const pre of target.querySelectorAll("pre")) {
    const copy = el("button", { type: "button", textContent: "Copy" });
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(pre.textContent);
        copy.textContent = "Copied";
      } catch {
        copy.textContent = "Copy failed";
      }
      setTimeout(() => (copy.textContent = "Copy"), 1500);
    };
    const box = el("div", { className: "code" });
    pre.replaceWith(box);
    box.append(pre, copy);
  }
}

function nearBottom() {
  const s = $("scroller");
  return s.scrollHeight - s.scrollTop - s.clientHeight < 80;
}
const scrollDown = () => { $("scroller").scrollTop = $("scroller").scrollHeight; };

/* ---------- message parts ---------- */

function buildTable({ columns, rows }) {
  const numeric = columns.map((_, c) => rows.every((r) => r[c] === "–" || !isNaN(r[c])));
  const body = el("tbody");
  const heads = columns.map((name, c) => {
    const button = el("button", { type: "button", textContent: name });
    const head = el("th", { className: numeric[c] ? "number" : "" }, button);
    button.onclick = () => {
      const up = head.getAttribute("aria-sort") !== "ascending";
      heads.forEach((h) => h.removeAttribute("aria-sort"));
      head.setAttribute("aria-sort", up ? "ascending" : "descending");
      fill([...rows].sort((a, b) => {
        if (a[c] === "–" || b[c] === "–") return (a[c] === "–") - (b[c] === "–"); // empty values last
        return (numeric[c] ? a[c] - b[c] : String(a[c]).localeCompare(b[c])) * (up ? 1 : -1);
      }));
    };
    return head;
  });
  const isProcess = columns.includes("Status");
  function fill(sorted) {
    body.replaceChildren(...sorted.map((row) => el("tr", {}, ...row.map((value, c) => {
      const cell = el("td", { className: numeric[c] ? "number" : "" });
      const failed = String(value).startsWith("Failed");
      if (failed) cell.classList.add("failed");
      if (isProcess && columns[c] === "PK") {
        const hasFailed = row.some((v) => String(v).startsWith("Failed"));
        const question = hasFailed ? `Why did calculation ${value} fail?` : `Show the status of calculation ${value}`;
        cell.append(el("button", { type: "button", className: "pk", textContent: value, title: question, onclick: () => send(question) }));
      } else {
        cell.textContent = value;
      }
      return cell;
    }))));
  }
  fill(rows);
  return el("div", { className: "table-wrap" }, el("table", {}, el("thead", {}, el("tr", {}, ...heads)), body));
}

function buildDraft(draft) {
  const list = el("dl");
  for (const [name, value] of draft.summary) list.append(el("dt", { textContent: name }), el("dd", { textContent: value }));
  const footer = el("footer");
  const owner = sessionId;

  function showState(state) {
    if (state.status === "submitted") {
      footer.replaceChildren(`Submitted to the demo database with PK ${state.pk}`);
    } else if (state.status === "discarded") {
      footer.replaceChildren("Discarded. Nothing was submitted.");
    } else {
      const submit = el("button", { type: "button", className: "primary", textContent: "Submit calculation" });
      const discard = el("button", { type: "button", textContent: "Discard" });
      const decide = async (action) => {
        submit.disabled = discard.disabled = true;
        try {
          const response = await api(`/api/sessions/${owner}/drafts/${draft.id}`, postJSON({ action }));
          showState(await response.json());
        } catch (error) {
          submit.disabled = discard.disabled = false;
          footer.querySelector(".error")?.remove();
          footer.append(el("span", { className: "error", role: "alert", textContent: error.message }));
        }
      };
      submit.onclick = () => decide("submit");
      discard.onclick = () => decide("discard");
      footer.replaceChildren(submit, discard);
    }
  }
  showState(draft);
  return el("div", { className: "draft" }, list, footer);
}

function buildSources(sources) {
  const items = sources.map((s) => el("li", {},
    s.url ? el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", textContent: s.title }) : el("strong", { textContent: s.title }),
    el("p", { textContent: s.text.replace(/[`#*]+/g, "") })));
  return el("details", { className: "sources" },
    el("summary", { textContent: `${sources.length} source${sources.length === 1 ? "" : "s"}` }), el("ol", {}, ...items));
}

function addUserMessage(text) {
  $("messages").append(el("li", { className: "message user" }, el("div", { className: "content", textContent: text })));
}

/** Adds an assistant message and returns functions that fill in its parts. */
function addAssistantMessage() {
  const name = el("div", { className: "agent-name" });
  const progress = el("div", { className: "progress", role: "status", textContent: "Choosing an agent…" });
  const notices = el("div");
  const body = el("div", { className: "markdown" });
  const extras = el("div");
  const root = el("li", { className: "message assistant" }, name, notices, body, progress, extras);
  $("messages").append(root);
  let text = "", frame = 0;

  const view = {
    agent(value) {
      if (!value) return;
      root.dataset.agent = value;
      name.textContent = AGENTS[value];
      progress.textContent = value === "ANALYSIS" ? "Querying the database…" : "Searching the documentation…";
    },
    details({ sources, table, draft }) {
      progress.textContent = "Writing the answer. This can take a minute on a computer without a GPU…";
      extras.replaceChildren(...[table && buildTable(table), draft && buildDraft(draft), sources.length && buildSources(sources)].filter(Boolean));
    },
    token(value) {
      progress.hidden = true;
      text += value;
      frame ||= requestAnimationFrame(() => {
        frame = 0;
        const follow = nearBottom();
        renderMarkdown(body, text);
        if (follow) scrollDown();
      });
    },
    notice(value) {
      notices.append(el("div", { className: "notice", role: "alert", textContent: value }));
    },
    finish() {
      progress.hidden = true;
      cancelAnimationFrame(frame);
      if (text) renderMarkdown(body, text);
    },
  };
  return view;
}

/* ---------- chat ---------- */

function setBusy(controller) {
  request = controller;
  $("send").textContent = controller ? "Stop" : "Send";
  $("send").classList.toggle("stop", Boolean(controller));
}

async function send(message) {
  message = message.trim();
  if (!message || request) return;
  const controller = new AbortController();
  setBusy(controller);
  $("welcome").hidden = true;
  addUserMessage(message);
  const view = addAssistantMessage();
  scrollDown();
  // Ignore events that arrive after the user has moved to another conversation.
  const active = () => request === controller;
  try {
    const response = await api("/api/chat", postJSON({ message, session_id: sessionId }, { signal: controller.signal }));
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "", finished = false;
    while (true) {
      const { value, done } = await reader.read();
      if (done || !active()) break;
      buffer += value;
      const events = buffer.split("\n\n");
      buffer = events.pop();
      for (const event of events) {
        const { type, data } = JSON.parse(event.slice("data: ".length));
        if (type === "session") {
          openedSession(data.id, data.title);
          loadSessions();
        } else if (type === "done") {
          finished = true;
        } else {
          const follow = nearBottom();
          view[type](data);
          if (follow) scrollDown();
        }
      }
    }
    if (!finished && active()) view.notice("The connection closed before the answer was complete.");
  } catch (error) {
    view.notice(error.name === "AbortError" ? "Stopped." : error.message);
  } finally {
    view.finish();
    if (active()) setBusy(null);
    refreshStatus();
  }
}

/* ---------- conversations ---------- */

function openedSession(id, title) {
  sessionId = id;
  $("title").textContent = title;
  history.replaceState(null, "", id ? `#${id}` : location.pathname);
}

function clearChat() {
  request?.abort();
  setBusy(null);
  $("messages").replaceChildren();
  toggleMenu(false);
}

function newChat() {
  clearChat();
  openedSession(null, "New conversation");
  $("welcome").hidden = false;
  loadSessions();
  $("input").focus();
}

async function openSession(id) {
  let record;
  try {
    record = await (await api(`/api/sessions/${id}`)).json();
  } catch (error) {
    newChat();
    showStatusError(error.message);
    return;
  }
  clearChat();
  openedSession(record.id, record.title);
  $("welcome").hidden = true;
  for (const m of record.messages) {
    if (m.role === "user") {
      addUserMessage(m.content);
      continue;
    }
    const view = addAssistantMessage();
    view.agent(m.agent);
    view.details(m);
    if (m.notice) view.notice(m.notice);
    if (m.content) view.token(m.content);
    view.finish();
  }
  scrollDown();
  loadSessions();
}

async function loadSessions() {
  let sessions;
  try {
    sessions = await (await api("/api/sessions")).json();
  } catch (error) {
    showStatusError(error.message);
    return;
  }
  $("sessions").replaceChildren(...sessions.map((s) => {
    const open = el("button", { type: "button", className: "open", textContent: s.title, title: s.title, onclick: () => openSession(s.id) });
    if (s.id === sessionId) open.setAttribute("aria-current", "true");
    const remove = el("button", { type: "button", className: "delete", textContent: "×", title: "Delete conversation" });
    remove.setAttribute("aria-label", `Delete conversation: ${s.title}`);
    remove.onclick = async () => {
      if (!confirm(`Delete "${s.title}"?`)) return;
      try {
        await api(`/api/sessions/${s.id}`, { method: "DELETE" });
      } catch (error) {
        showStatusError(error.message);
      }
      if (s.id === sessionId) newChat();
      else loadSessions();
    };
    return el("div", { className: `session${s.id === sessionId ? " current" : ""}` }, open, remove);
  }));
}

/* ---------- status ---------- */

function showStatus(rows) {
  $("status").replaceChildren(...rows.map(([name, value, bad]) =>
    el("div", {}, el("dt", { textContent: name }), el("dd", { textContent: value, className: bad ? "bad" : "" }))));
}
const showStatusError = (message) => showStatus([["Problem", message, true]]);

let statusTimer = 0;
async function refreshStatus() {
  clearTimeout(statusTimer);
  try {
    const { llm, index } = await (await api("/api/health")).json();
    showStatus([
      ["Model", llm.available ? llm.model : llm.detail, !llm.available],
      ["Knowledge base", index.ready ? `${index.passages.toLocaleString()} passages` : "Loading…"],
    ]);
    statusTimer = setTimeout(refreshStatus, index.ready ? 60000 : 2000);
  } catch (error) {
    showStatusError(error.message);
    statusTimer = setTimeout(refreshStatus, 10000);
  }
}

/* ---------- wiring ---------- */

function toggleMenu(open) {
  document.body.classList.toggle("menu-open", open);
  $("menu").setAttribute("aria-expanded", String(open));
  $("scrim").hidden = !open;
}

function submitInput() {
  const message = $("input").value;
  if (!message.trim() || request) return;
  $("input").value = "";
  resizeInput();
  send(message);
}

function resizeInput() {
  $("input").style.height = "auto";
  $("input").style.height = `${$("input").scrollHeight}px`;
}

$("composer").onsubmit = (event) => {
  event.preventDefault();
  if (request) request.abort();
  else submitInput();
};
$("input").onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submitInput();
  }
};
$("input").oninput = resizeInput;
$("new-chat").onclick = newChat;
$("menu").onclick = () => toggleMenu(true);
$("scrim").onclick = () => toggleMenu(false);
document.addEventListener("keydown", (event) => { if (event.key === "Escape") toggleMenu(false); });
$("examples").append(...EXAMPLES.map(([agent, text]) => {
  const button = el("button", { type: "button", textContent: text, onclick: () => send(text) });
  button.dataset.agent = agent;
  return button;
}));

refreshStatus();
if (/^#[0-9a-f]{32}$/.test(location.hash)) openSession(location.hash.slice(1));
else loadSessions();
$("input").focus();
