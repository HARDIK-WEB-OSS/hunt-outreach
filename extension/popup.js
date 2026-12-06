// Save to Hunt: reads the active tab once, when you open this popup, and sends what you confirm to your Hunt server.
// It never runs in the background, never opens or visits pages, and Hunt enforces a daily limit on saves.
const $ = (id) => document.getElementById(id);
let cfg = { server: "", token: "" };
let kind = "person";
let pageUrl = "";

function say(text, cls = "") { const m = $("msg"); m.textContent = text; m.className = cls; }

async function call(path, body) {
  const r = await fetch(cfg.server.replace(/\/+$/, "") + path, {
    method: body ? "POST" : "GET",
    headers: { Authorization: `Bearer ${cfg.token}`, "Content-Type": "application/json", "X-Hunt": "1" },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await r.json(); } catch (e) { /* not JSON */ }
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `HTTP ${r.status}`);
  return data;
}

function quota(s) { $("quota").textContent = `${s.used_today}/${s.cap} saves today`; }

function setKind(k) {
  kind = k;
  document.querySelectorAll(".seg button").forEach((b) => b.classList.toggle("on", b.dataset.kind === k));
  document.querySelectorAll("label.p").forEach((l) => { l.hidden = k !== "person"; });
}

// Runs inside the page you are looking at, once.
function grab() {
  const t = (el) => (el ? el.innerText || el.textContent || "" : "").replace(/\s+/g, " ").trim();
  const host = location.hostname.replace(/^www\./, "");
  const out = { url: location.href, kind: "company", name: "", title: "", company: "", company_url: "", emails: [] };
  if (host.endsWith("linkedin.com") && location.pathname.startsWith("/in/")) {
    out.kind = "person";
    out.name = t(document.querySelector("main h1, h1"));
    out.title = t(document.querySelector("main .text-body-medium, .pv-text-details__left-panel .text-body-medium"));
    const cur = [...document.querySelectorAll("button[aria-label], a[aria-label]")]
      .map((b) => b.getAttribute("aria-label") || "").find((a) => /^current company:/i.test(a));
    if (cur) out.company = cur.replace(/^current company:\s*/i, "").replace(/\.\s*click.*$/i, "").trim();
    if (!out.company) { const m = out.title.match(/\s(?:at|@)\s+(.+?)(?:\s*[|·,]|$)/i); if (m) out.company = m[1].trim(); }
    return out;
  }
  if (host.endsWith("linkedin.com") && location.pathname.startsWith("/company/")) {
    out.company = t(document.querySelector("main h1, h1"));
    const site = [...document.querySelectorAll("a[href^='http']")].map((a) => a.href)
      .find((h) => !/linkedin\.com|lnkd\.in|bing\.com|google\./.test(h));
    out.company_url = site || "";
    return out;
  }
  const og = document.querySelector("meta[property='og:site_name']");
  out.company = (og && og.content) || document.title.split(/[|\-–—:]/).pop().trim() || host;
  out.company_url = location.origin;
  const found = new Set();
  document.querySelectorAll("a[href^='mailto:']").forEach((a) => found.add(a.href.slice(7).split("?")[0].toLowerCase()));
  (document.body.innerText.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g) || []).forEach((e) => found.add(e.toLowerCase()));
  out.emails = [...found].filter((e) => !/\.(png|jpe?g|gif|svg|webp)$/.test(e)).slice(0, 20);
  return out;
}

async function readTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  pageUrl = tab?.url || "";
  if (!/^https?:/.test(pageUrl)) { say("Open a LinkedIn profile, a company website or a team page first.", "bad"); $("save").disabled = true; return; }
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: grab });
    setKind(result.kind);
    for (const k of ["name", "title", "company", "company_url"]) $(k).value = result[k] || "";
    $("emails").value = (result.emails || []).join(", ");
  } catch (e) {
    say("Can't read this page (browser pages and the Chrome Web Store are off-limits). Type the details instead.", "bad");
  }
}

async function start() {
  cfg = await chrome.storage.local.get({ server: "http://127.0.0.1:8765", token: "" });
  $("server").value = cfg.server;
  if (!cfg.token) { $("setup").hidden = false; return; }
  try {
    quota(await call("/api/ext/status"));
    $("form").hidden = false;
    await readTab();
  } catch (e) {
    $("setup").hidden = false;
    say(`${e.message}. Is Hunt running at ${cfg.server}?`, "bad");
  }
}

$("connect").onclick = async () => {
  cfg = { server: $("server").value.trim() || "http://127.0.0.1:8765", token: $("token").value.trim() };
  await chrome.storage.local.set(cfg);
  say("");
  $("setup").hidden = true;
  start();
};
$("disconnect").onclick = async () => { await chrome.storage.local.remove("token"); location.reload(); };
document.querySelectorAll(".seg button").forEach((b) => { b.onclick = () => setKind(b.dataset.kind); });

$("save").onclick = async () => {
  $("save").disabled = true;
  say("Saving…");
  try {
    const r = await call("/api/ext/save", {
      kind, url: pageUrl, name: $("name").value.trim(), title: $("title").value.trim(), company: $("company").value.trim(),
      company_url: $("company_url").value.trim(), emails: $("emails").value.split(/[\s,;]+/).filter((x) => x.includes("@")),
    });
    quota(r);
    say(`Saved to ${r.company}${r.emails.length ? ` with ${r.emails.length} email(s)` : ""}. Find it in Hunt → Companies / People.`, "ok");
  } catch (e) {
    say(e.message, "bad");
    $("save").disabled = false;
  }
};

start();
