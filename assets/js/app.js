"use strict";

const $ = id => document.getElementById(id);
const states = ["DISCOVERED", "MATCHED", "FLAGGED", "SKIPPED", "PREPARING", "READY_FOR_REVIEW",
  "SUBMITTED", "FAILED", "SUBMISSION_UNKNOWN", "INTERVIEW", "REJECTED"];
const headings = {
  jobs: ["Job pipeline", "Review opportunities, evidence, and application progress."],
  flags: ["Review queue", "Resolve uncertainties and review flagged evidence."],
  applications: ["Applications", "Review prepared materials and track application outcomes."],
  discovery: ["Discovery", "Plan and track a bounded job search."],
  profile: ["Profile & documents", "Review your verified profile and master documents."],
};
const label = value => value ? value.toLowerCase().replaceAll("_", " ").replace(/^./, s => s.toUpperCase()) : "Unknown";
const localDate = new Intl.DateTimeFormat("en-IN", {timeZone: "Asia/Kolkata", dateStyle: "medium"});
let view = "jobs", demo = false, page = 1, lastPage = 1, workspace, jobsRequest = 0;
let reviewedBoards = [];
const sessionTab = new URLSearchParams(location.search).get("session") === "1";
$("open-sign-in").hidden = sessionTab;

function el(name, content, className) {
  const node = document.createElement(name);
  if (content != null) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function button(content, callback, className) {
  const node = el("button", content, className);
  node.type = "button";
  node.addEventListener("click", callback);
  return node;
}

function link(content, value) {
  const node = el("a", content);
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return el("span", "URL unavailable");
    node.href = url.href;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
  } catch {
    return el("span", "URL unavailable");
  }
  return node;
}

function pathWithMode(path, query = new URLSearchParams()) {
  if (demo) query.set("demo", "1");
  return path + (query.size ? "?" + query : "");
}

async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": workspace.token},
    body: JSON.stringify(data),
  };
  const response = await fetch(pathWithMode(path), options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The local operation failed.");
  return body;
}

function feedback(message, failed = false, id = "feedback") {
  const node = $(id);
  node.textContent = message;
  node.hidden = !message;
  node.classList.toggle("error", failed);
}

function asDate(value) {
  return value ? localDate.format(new Date(value)) : "Unknown";
}

function providerName(id) {
  return workspace.providers.find(provider => provider.id === id)?.name || id;
}

function chip(value) {
  const color = ["CONFIRMED", "MATCHED", "READY_FOR_REVIEW", "SUBMITTED", "INTERVIEW"].includes(value) ? "good" :
    ["UNKNOWN", "POSSIBLE", "RESTRICTED", "FLAGGED", "SUBMISSION_UNKNOWN"].includes(value) ? "warn" :
    ["NO_SPONSORSHIP", "SKIPPED", "FAILED", "REJECTED"].includes(value) ? "bad" : "";
  return el("span", label(value), "chip " + color);
}

function filters() {
  const query = new URLSearchParams(new FormData($("filters")));
  query.set("page_size", $("rows-per-page").value);
  if (view === "flags") query.set("flagged", "1");
  if (view === "applications") query.set("applications", "1");
  return query;
}

function countCards(counts) {
  const keys = {
    discovered: "Discovered", evaluated: "Evaluated", MATCHED: "Matched", prepared: "Prepared",
    READY_FOR_REVIEW: "Ready", FLAGGED: "Flagged", SKIPPED: "Skipped", submitted: "Submitted",
    FAILED: "Failed", SUBMISSION_UNKNOWN: "Unconfirmed", INTERVIEW: "Interviews", REJECTED: "Rejections",
  };
  $("counters").replaceChildren(...Object.entries(keys).map(([key, name]) => {
    const card = el("div", null, "counter");
    card.append(el("span", name), el("strong", counts[key] || 0));
    return card;
  }));
}

function drawJobs(data) {
  countCards(data.counts);
  $("bulk-review").hidden = view !== "flags" || !data.total;
  $("select-jobs").hidden = view !== "flags";
  const rows = data.jobs.map(job => {
    const tr = el("tr");
    const title = el("td");
    title.append(button(job.title, () => openDetail(job.id)), el("small", job.employer));
    const location = el("td", [job.city, job.country].filter(Boolean).join(", "));
    const sponsorship = el("td");
    sponsorship.append(chip(job.sponsorship));
    const status = el("td");
    status.append(chip(job.status));
    if (job.flag) status.append(el("small", label(job.flag)));
    const dates = el("td", "Posted " + (job.posted_date?.length === 10 ? job.posted_date : asDate(job.posted_at)));
    dates.append(el("small", "Found " + asDate(job.discovered_at)));
    if (job.applied_at) dates.append(el("small", "Applied " + asDate(job.applied_at)));
    const source = el("td", providerName(job.provider));
    if (job.channel) source.append(el("small", job.channel));
    if (view === "flags") {
      const cell = el("td");
      const checked = el("input");
      checked.type = "checkbox";
      checked.value = job.id;
      checked.setAttribute("aria-label", "Select " + job.title + " at " + job.employer);
      cell.append(checked);
      tr.append(cell);
    }
    const posting = el("td");
    if (job.url) posting.append(link("Open posting", job.url));
    tr.append(title, location, sponsorship, el("td", job.score ?? "—"), status,
      el("td", job.reason || "—"), dates, source, posting);
    return tr;
  });
  $("jobs").replaceChildren(...rows);
  $("empty").hidden = data.total !== 0;
  lastPage = data.page_size ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  $("page-summary").textContent = data.total ? "Page " + data.page + " of " + lastPage + " · " + data.total + " jobs" : "0 jobs";
  $("previous").disabled = data.page <= 1;
  $("next").disabled = data.page >= lastPage;
  $("export-csv").href = pathWithMode("/api/export.csv", filters());
  $("export-json").href = pathWithMode("/api/export.json", filters());
  $("breakdown").replaceChildren(...Object.entries(data.breakdown).map(([key, rows]) => {
    const part = el("div");
    part.append(el("h3", label(key)), textList(rows.map(row =>
      (key === "provider" ? providerName(row.label) : row.label) + " · " + row.value)));
    return part;
  }));
}

async function refreshJobs() {
  const request = ++jobsRequest;
  const query = filters();
  query.set("page", page);
  try {
    const response = await fetch(pathWithMode("/api/jobs", query));
    const result = await response.json();
    if (request !== jobsRequest) return;
    if (!response.ok) throw new Error(result.error);
    drawJobs(result);
  } catch (error) {
    if (request === jobsRequest) feedback(error.message, true);
  }
}

function textList(items) {
  const list = el("ul", null, "list");
  list.append(...items.map(item => el("li", item)));
  return list;
}

function section(title, ...content) {
  const node = el("section");
  node.append(el("h3", title), ...content);
  return node;
}

async function openDetail(id) {
  try {
    const job = await api("/api/jobs/" + id);
    $("detail-title").textContent = job.title;
    const body = $("detail-body");
    const meta = el("div", null, "row");
    meta.append(el("span", [job.employer, job.city, job.country].filter(Boolean).join(" · ")),
      chip(job.status), chip(job.sponsorship));
    if (job.url) meta.append(link("Original posting", job.url));
    if (job.requisition) meta.append(el("span", "Requisition " + job.requisition));
    body.replaceChildren(meta);
    if (job.evaluation) {
      body.append(section("Match and eligibility", el("p", "Score " + job.score + " / 100 · " + job.evaluation.priority),
        textList(Object.entries(job.evaluation.components).map(([name, value]) => label(name) + " · " + value)),
        ...(job.evaluation.sponsorship_evidence || []).map(item => el("p", item.quote))));
    }
    if (job.flags.length) {
      body.append(section("Review flags", ...job.flags.map(flag => {
        const item = el("div");
        item.append(el("strong", label(flag.code)), el("p", flag.explanation + " · " + flag.action));
        if (flag.evidence) item.append(el("pre", flag.evidence));
        return item;
      })));
    }
    const snapshots = job.snapshots.map((snapshot, index) => {
      const item = el("details");
      item.open = index === 0;
      item.append(el("summary", providerName(snapshot.provider) + " · " + asDate(snapshot.captured_at)),
        el("pre", snapshot.payload.description || "Link-only record"));
      if (snapshot.url) item.append(link("Snapshot source", snapshot.url));
      return item;
    });
    body.append(section("Source snapshots", ...snapshots),
      section("Timeline", textList(job.events.map(event => asDate(event.at) + " · " + label(event.kind)))));
    if (typeof drawJobActions === "function") drawJobActions(job, body);
    if (!$("detail-dialog").open) $("detail-dialog").showModal();
  } catch (error) {
    feedback(error.message, true);
  }
}

function formData(form) {
  const data = Object.fromEntries(new FormData(form));
  for (const checkbox of form.querySelectorAll("input[type=checkbox]")) data[checkbox.name] = checkbox.checked;
  return data;
}

function switchView(next) {
  view = next;
  page = 1;
  jobsRequest++;
  feedback("");
  document.querySelectorAll("#views button").forEach(node => {
    if (node.dataset.view === view) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  });
  $("page-title").textContent = headings[view][0];
  $("page-description").textContent = headings[view][1];
  $("filters").reset();
  $("filters").elements.date_field.value = view === "applications" ? "applied" : "discovered";
  const feature = ["discovery", "profile"].includes(view);
  $("feature-view").hidden = !feature;
  $("job-view").hidden = feature;
  if (feature && typeof drawFeature === "function") drawFeature(view);
  else if (!feature) refreshJobs();
}

function addOptions(select, values) {
  for (const [value, title] of values) select.add(new Option(title, value));
}

async function launch() {
  if (location.protocol === "file:") {
    $("offline").hidden = false;
    return;
  }
  try {
    workspace = await api("/api/workspace");
    document.querySelectorAll("[data-providers]").forEach(node => addOptions(node, workspace.providers.map(p => [p.id, p.name])));
    for (const provider of workspace.providers) {
      const option = el("label", null, "toggle");
      const checkbox = el("input");
      checkbox.type = "checkbox";
      checkbox.name = "provider";
      checkbox.value = provider.id;
      option.append(checkbox, document.createTextNode(provider.name));
      $("site-filters").append(option);
    }
    const countries = [...workspace.countries.priority, ...workspace.countries.additional];
    document.querySelectorAll("[data-countries]").forEach(node => addOptions(node, countries.map(c => [c, c])));
    $("known-countries").append(...countries.map(c => new Option(c)));
    addOptions($("statuses"), states.map(state => [state, label(state)]));
    $("workspace").hidden = false;
    await refreshAgentScope();
    await refreshRunBadge();
    await refreshJobs();
  } catch (error) {
    $("offline").hidden = false;
  }
}

async function refreshAgentScope() {
  $("agent-controls").hidden = demo;
  if (demo) return;
  try {
    const scope = await api("/api/agent/scope");
    reviewedBoards = scope.boards.map(board => board.id);
    $("agent-scope").textContent = reviewedBoards.length ?
      scope.boards.map(board => board.employer + " (" + board.country + ")").join(", ") +
        " · " + scope.minutes + " minutes · Senior Developer PDF · Manual submission" :
      "Add a reviewed public employer board to start automatic discovery.";
    $("start-agent").disabled = !reviewedBoards.length || !$("stop-run").hidden;
  } catch (error) {
    $("agent-scope").textContent = error.message;
  }
}

$("start-agent").addEventListener("click", async () => {
  $("start-agent").disabled = true;
  try {
    const result = await api("/api/agent/start", {approved: true, boards: reviewedBoards, session_tab: sessionTab});
    await refreshRunBadge();
    feedback(result.window_error || "Run started. Matches and flags will appear below.", Boolean(result.window_error));
    await refreshJobs();
  } catch (error) {
    feedback(error.message, true);
    await refreshAgentScope();
  }
});

$("open-sign-in").addEventListener("click", async () => {
  try {
    const result = await api("/api/manual-sign-in", {});
    feedback("Opened the dashboard with " + result.opened + " manual job-site tabs.");
  } catch (error) { feedback(error.message, true); }
});

$("views").addEventListener("click", event => {
  const selected = event.target.closest("button[data-view]");
  if (selected) switchView(selected.dataset.view);
});
$("filters").addEventListener("submit", event => {
  event.preventDefault();
  page = 1;
  feedback("");
  refreshJobs();
});
$("filters").addEventListener("reset", () => setTimeout(() => {
  page = 1;
  $("filters").elements.date_field.value = view === "applications" ? "applied" : "discovered";
  if (!$("job-view").hidden) refreshJobs();
}, 0));
$("previous").addEventListener("click", () => { if (page > 1) { page--; refreshJobs(); } });
$("next").addEventListener("click", () => { if (page < lastPage) { page++; refreshJobs(); } });
$("rows-per-page").addEventListener("change", () => { page = 1; refreshJobs(); });
$("site-filters").addEventListener("change", () => { page = 1; refreshJobs(); });
for (const [id, action] of [["bulk-ack", "acknowledge"], ["bulk-skip", "skip"]]) {
  $(id).addEventListener("click", async () => {
    const ids = [...$("jobs").querySelectorAll("input:checked")].map(field => field.value);
    if (!ids.length) { feedback("Select one or more jobs first."); return; }
    if (action === "skip" && !confirm("Skip the selected jobs?")) return;
    try {
      let changed = 0;
      for (let start = 0; start < ids.length; start += 25) {
        const result = await api("/api/jobs/review", {ids: ids.slice(start, start + 25), action});
        changed += result.changed;
      }
      feedback(changed + " jobs updated.");
      page = 1;
      await refreshJobs();
    } catch (error) { feedback(error.message, true); }
  });
}
$("demo").addEventListener("change", event => {
  demo = event.target.checked;
  $("demo-banner").hidden = !demo;
  $("load-demo").hidden = !demo;
  refreshAgentScope();
  switchView(view);
});
$("load-demo").addEventListener("click", async () => {
  try {
    await api("/api/demo", {});
    switchView("jobs");
  } catch (error) { feedback(error.message, true); }
});
$("open-import").addEventListener("click", () => {
  $("import-form").reset();
  $("import-form").elements.provider.value = "manual";
  feedback("", false, "import-feedback");
  $("import-dialog").showModal();
});
document.querySelectorAll("[data-close]").forEach(node => node.addEventListener("click", () => $(node.dataset.close).close()));
$("import-form").addEventListener("submit", async event => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector("[type=submit]");
  submit.disabled = true;
  try {
    const result = await api("/api/jobs", formData(event.currentTarget));
    $("import-dialog").close();
    feedback(result.duplicate ? "Updated the existing job record." : "Job imported.");
    if (!$("job-view").hidden) await refreshJobs();
    await openDetail(result.id);
  } catch (error) { feedback(error.message, true, "import-feedback"); }
  finally { submit.disabled = false; }
});

launch();
