"use strict";

const dateTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short",
});
let currentRunId = null;
let featureSequence = 0;
const selectedScreening = new Map();

function formControl(spec) {
  const {name, title, type = "text", values, value = "", required = false, min, max} = spec;
  const wrapper = el("label", title);
  const node = el(values ? "select" : type === "textarea" ? "textarea" : "input");
  node.name = name;
  node.required = required;
  if (values) addOptions(node, values);
  if (node.tagName === "INPUT") node.type = type;
  if (type === "checkbox") {
    wrapper.classList.add("toggle");
    node.value = "1";
    node.checked = !!value;
    wrapper.prepend(node);
  } else {
    if (type !== "file") node.value = value;
    if (type === "textarea") node.rows = 3;
    if (min != null) node.min = min;
    if (max != null) node.max = max;
    wrapper.append(node);
  }
  return wrapper;
}

function actionForm(fields, submitLabel, callback) {
  const form = el("form", null, "stack");
  const grid = el("div", null, "form-grid");
  grid.append(...fields.map(formControl));
  const submit = el("button", submitLabel);
  submit.type = "submit";
  const message = el("p");
  message.setAttribute("role", "status");
  message.hidden = true;
  const say = (text, failed = false) => {
    message.textContent = text;
    message.hidden = !text;
    message.className = failed ? "feedback error" : "feedback";
  };
  form.append(grid, el("div", null, "row"), message);
  form.children[1].append(submit);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    say("Working…");
    try {
      await callback(formData(form), say, form);
    } catch (error) {
      say(error.message, true);
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function collapsible(title, ...nodes) {
  const item = el("details");
  item.append(el("summary", title), ...nodes);
  return item;
}

function downloadArtifact(artifact, title) {
  const node = el("a", title);
  node.href = pathWithMode("/api/artifacts/" + artifact);
  return node;
}

function timeText(value) {
  return value ? dateTime.format(new Date(value)) + " IST" : "Unknown";
}

async function drawFeature(name) {
  const seq = ++featureSequence;
  const root = $("feature-view");
  root.replaceChildren(el("p", "Loading…"));
  try {
    if (name === "profile") {
      if (demo) {
        root.replaceChildren(el("p", "Demo packages use a synthetic profile.", "panel"));
        return;
      }
      const profile = await api("/api/profile");
      if (seq !== featureSequence || view !== name) return;
      drawProfile(root, profile);
    } else {
      const data = await api("/api/runs");
      if (seq !== featureSequence || view !== name) return;
      drawDiscovery(root, data);
    }
  } catch (error) {
    if (seq === featureSequence && view === name) root.replaceChildren(el("p", error.message, "feedback error"));
  }
}

function drawProfile(root, profile) {
  const summary = el("section", null, "panel");
  const source = profile.source;
  summary.append(el("h2", profile.approved ? "Baseline approved" : "Baseline approval pending"),
    textList(profile.review), el("p", source.master_checks.resume.pages + " resume pages and " +
      source.master_checks.cover.pages + " cover letter page verified for selectable text."));
  const evidence = collapsible("Review verified profile content",
    ...(profile.baseline_summary ? [el("p", profile.baseline_summary),
      el("p", profile.work_bullet_count + " work experience bullets included in the baseline.")] : []),
    textList(source.roles.map(role => [role.title, role.employer, role.dates].join(" · "))),
    el("p", [source.education.degree, source.education.university, source.education.college,
      source.education.location, source.education.dates].join(" · ")),
    el("p", "Production skills · " + source.production.join(", ")),
    el("p", "Knowledge and practice · " + source.knowledge.join(", ")));
  summary.append(evidence);
  const samples = el("section", null, "panel");
  samples.append(el("h2", "Resume previews"));
  if (profile.example_jd) {
    samples.append(el("p", "The baseline uses your verified profile and work history. The example shows how the same resume adapts to a sample posting."),
      collapsible("Read the example job requirements", el("pre", profile.example_jd)));
  }
  const links = Object.entries(source.possible_links);
  for (const [name, url] of links) {
    const row = el("p");
    row.append(link("Inspect " + name + " profile", url));
    samples.append(row);
  }
  samples.append(actionForm(links.map(([name]) => ({
    name, title: "I verified my " + name + " profile link", type: "checkbox",
    value: profile.selected_links?.includes(name) ?? !!profile.preview.links?.[name],
  })), "Generate previews", async data => {
    await api("/api/profile/preview", {links: Object.keys(data).filter(name => data[name])});
    await drawFeature("profile");
  }));
  if (profile.preview.artifacts) {
    const downloads = el("div", null, "row");
    downloads.append(downloadArtifact(profile.preview.artifacts["baseline-preview"], "Download baseline preview"),
      downloadArtifact(profile.preview.artifacts["tailored-preview"], "Download JD-tailored example"));
    samples.append(downloads);
    if (!profile.approved) {
      samples.append(actionForm([
        {name: "facts_verified", title: "I verified the factual content", type: "checkbox", required: true},
        {name: "visual_verified", title: "I reviewed both PDF layouts", type: "checkbox", required: true},
      ], "Approve baseline and layout", async data => {
        await api("/api/profile/approve", {...data, artifacts: profile.preview.artifacts});
        await drawFeature("profile");
      }));
    }
  }
  root.replaceChildren(summary, samples);
}

function drawDiscovery(root, info) {
  currentRunId = info.active_id ?? null;
  $("stop-run").hidden = !currentRunId;
  const account = el("section", null, "panel");
  const active = info.runs.find(run => ["RUNNING", "PAUSED"].includes(run.status));
  const recent = active || info.runs[0];
  account.append(el("h2", "Run controls"));
  if (!active) {
    const startForm = actionForm([
      {name: "minutes", title: "Runtime in minutes", type: "number", min: 1, max: 720,
        value: workspace.preferences.run_minutes, required: true},
      {name: "country", title: "Country scope", values: [["", "All configured countries"],
        ...[...workspace.countries.priority, ...workspace.countries.additional].map(name => [name, name])]},
      {name: "role", title: "Role scope", values: [["", "All configured roles"], ...info.roles.map(name => [name, name])]},
      ...workspace.providers.filter(p => p.id !== "manual").map(provider => ({
        name: "source-" + provider.id, title: provider.name, type: "checkbox", value: provider.id === "linkedin",
      })),
      ...(!demo ? info.options.boards : []).map(board => ({
        name: "board-" + board.id, title: "Opt in to Lever read · " + board.employer, type: "checkbox",
      })),
    ], "Review run scope", async (data, say) => {
      const scope = {
        minutes: data.minutes, providers: Object.keys(data).filter(key => key.startsWith("source-") && data[key]).map(key => key.slice(7)),
        boards: Object.keys(data).filter(key => key.startsWith("board-") && data[key]).map(key => key.slice(6)),
      };
      if (data.country) scope.countries = [data.country];
      if (data.role) scope.roles = [data.role];
      const plan = await api("/api/runs/plan", scope);
      const content = el("div", null, "panel");
      content.append(el("h3", "Approve dry-run scope"), textList([
        plan.providers.map(providerName).join(", "),
        plan.countries.length + " countries · " + plan.roles.length + " roles",
        plan.minutes + " minutes · " + plan.submission_cap + " submissions",
        plan.domains.length ? "Approved read domains · " + plan.domains.join(", ") : "Manual discovery",
        "Document profile · " + (demo ? "synthetic demo" : "local profile, with approval required for handoff"),
      ]), button("Start dry run", async () => {
        try {
          await api("/api/runs", {...scope, approved: true});
          await drawFeature("discovery");
        } catch (error) {
          feedback(error.message, true);
        }
      }, "primary"));
      account.querySelector(".run-approval")?.remove();
      content.classList.add("run-approval");
      account.append(content);
      say("");
    });
    account.append(startForm);
    if (info.options.notice && !demo) account.append(el("p", info.options.notice));
  }
  if (recent) account.append(runReport(recent, info.now, active));
  const policies = el("section", null, "panel");
  policies.append(el("h2", "Source permissions"));
  for (const provider of workspace.providers) {
    const row = el("p");
    row.append(el("strong", provider.name + " · "), document.createTextNode(provider.notes));
    if (provider.terms) row.append(document.createTextNode(" "), link("Policy", provider.terms));
    policies.append(row);
  }
  const history = info.runs.slice(1).map(run =>
    "Run " + run.id + " · " + label(run.status) + " · " + timeText(run.start_at));
  root.replaceChildren(account, policies);
  if (history.length) root.append(el("h2", "Recent runs"), textList(history));
  if (!demo) {
    const sponsor = el("section", null, "panel");
    sponsor.append(el("h2", "UK sponsor register"),
      link("Download the official CSV", "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers"),
      actionForm([
        {name: "as_of", title: "Official publication date", type: "date", required: true},
        {name: "file", title: "Public sponsor CSV", type: "file", required: true},
      ], "Import register", async (data, say, form) => {
        const file = form.elements.file.files[0];
        if (file.size > 23_000_000) throw new Error("The register exceeds the local import limit.");
        const result = await api("/api/sponsor-register", {as_of: data.as_of, csv: await file.text()});
        say(result.duplicate ? "This register is already saved." : result.imported + " register entries imported.");
      }));
    root.insertBefore(sponsor, policies);
  }
}

function runReport(run, now, active) {
  const box = el("section", null, "run-report");
  box.append(el("h3", "Run " + run.id + " · " + label(run.status)), el("p", timeText(run.start_at)));
  const remaining = Math.max(0, Math.ceil((new Date(run.deadline) - new Date(now)) / 60_000));
  const elapsed = Math.max(0, Math.floor((new Date(run.ended_at || now) - new Date(run.start_at)) / 60_000));
  box.append(textList([
    (run.counts.CHECKED || 0) + " search tasks checked · " + (run.counts.PENDING || 0) + " pending · " +
      (run.counts.BLOCKED || 0) + " blocked · " + (run.counts.SKIPPED || 0) + " skipped",
    elapsed + " minutes elapsed" + (active ? " · " + remaining + " minutes remaining" : ""),
    "Last checkpoint · " + timeText(run.updated_at),
    "Run job outcomes · " + (Object.entries(run.jobs).map(([key, count]) => label(key) + " " + count).join(", ") || "No jobs imported"),
  ]));
  if (active) {
    const transition = action => async () => {
      try {
        await api("/api/runs/action", {id: run.id, action, position: run.next_task?.position});
        await drawFeature("discovery");
      } catch (error) { feedback(error.message, true); }
    };
    const controls = el("div", null, "row");
    controls.append(button(run.status === "RUNNING" ? "Pause run" : "Resume run",
      transition(run.status === "RUNNING" ? "pause" : "resume")), button("Stop run", transition("stop"), "danger"),
      button("Refresh", () => drawFeature("discovery"), "secondary"));
    box.append(controls);
    if (run.next_task && run.status === "RUNNING") {
      const {task} = run.next_task;
      const taskBox = el("section", null, "panel");
      taskBox.append(el("h3", providerName(task.provider) + " · " + task.country));
      if (task.kind === "manual") {
        taskBox.append(el("pre", task.query));
        const provider = workspace.providers.find(row => row.id === task.provider);
        if (provider.home) taskBox.append(link("Open " + provider.name + " manually", provider.home));
        const actions = el("div", null, "row");
        actions.append(button("Mark checked", transition("checked")), button("Skip search", transition("skip"), "secondary"));
        taskBox.append(actions);
      } else taskBox.append(el("p", "Reading an approved public employer board."));
      box.append(taskBox);
    }
  }
  if (Object.keys(run.coverage).length) {
    box.append(collapsible("Run coverage and provider stops",
      textList(Object.entries(run.coverage).map(([scope, result]) => scope + " · " +
        result.checked + " checked, " + result.blocked + " blocked, " + result.skipped + " skipped" +
        (result.errors.length ? " · " + [...new Set(result.errors)].join(" ") : "")))));
  }
  return box;
}

async function refreshRunBadge() {
  try {
    const run = await api("/api/runs/status");
    const wasActive = currentRunId;
    currentRunId = run.active_id;
    $("stop-run").hidden = !currentRunId;
    $("start-agent").disabled = !reviewedBoards.length || Boolean(currentRunId);
    const clock = $("run-clock");
    clock.hidden = !currentRunId;
    if (currentRunId) {
      const seconds = Math.max(0, Math.ceil((Date.parse(run.deadline) - Date.parse(run.now)) / 1000));
      const remaining = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
      const display = label(run.status) + " · " + remaining +
        (run.browser === "failed" ? " · Chrome could not open" : "");
      if (clock.textContent !== display) clock.textContent = display;
    }
    return (wasActive || currentRunId) && run.demo === demo;
  } catch {}
}

$("stop-run").addEventListener("click", async () => {
  try {
    await api("/api/emergency-stop", {});
    await refreshRunBadge();
    if (view === "discovery") await drawFeature("discovery");
    if (!$("job-view").hidden) await refreshJobs();
    feedback("Run stopped.");
  } catch (error) { feedback(error.message, true); }
});
setInterval(async () => {
  if (!workspace || document.hidden) return;
  if (await refreshRunBadge() && !$("job-view").hidden && !$("jobs").querySelector("input:checked") &&
      !$("detail-dialog").open && !$("import-dialog").open) await refreshJobs();
}, 3500);

function drawJobActions(job, root) {
  const base = "/api/jobs/" + job.id;
  const refresh = async () => {
    if (!$("job-view").hidden) await refreshJobs();
    await openDetail(job.id);
  };
  const review = el("div", null, "row");
  review.append(button("Re-evaluate job", async () => {
    try { await api(base + "/review", {action: "reevaluate"}); await refresh(); }
    catch (error) { feedback(error.message, true); }
  }));
  for (const flag of job.flags.filter(row => !row.acknowledged)) {
    review.append(button("Acknowledge " + label(flag.code), async () => {
      try { await api(base + "/review", {action: "acknowledge", id: flag.id}); await refresh(); }
      catch (error) { feedback(error.message, true); }
    }, "secondary"));
  }
  if (job.flags.some(flag => flag.origin === "identity")) {
    review.append(button("Verify as distinct vacancy", async () => {
      if (!confirm("Confirm you checked the other record and this is a distinct requisition.")) return;
      try { await api(base + "/review", {action: "resolve-duplicate", verified_distinct: true}); await refresh(); }
      catch (error) { feedback(error.message, true); }
    }));
  }
  if (["MATCHED", "FLAGGED", "DISCOVERED", "READY_FOR_REVIEW"].includes(job.status)) {
    review.append(button("Skip job", async () => {
      try { await api(base + "/review", {action: "skip"}); await refresh(); }
      catch (error) { feedback(error.message, true); }
    }, "secondary"));
  }
  root.append(section("Review actions", review, collapsible("Add verified vacancy evidence", actionForm([
    {name: "url", title: "Evidence URL", type: "url", required: true},
    {name: "quote", title: "Exact sponsorship statement", type: "textarea", required: true},
    {name: "verified", title: "I verified this statement with the employer or recruiter", type: "checkbox", required: true},
  ], "Save evidence", async data => { await api(base + "/evidence", data); await refresh(); }))));
  if (job.evaluation) {
    root.append(collapsible("Requirements and interview prep",
      el("p", "These practice prompts are generated from the saved posting."),
      textList(job.evaluation.required),
      el("p", "Matched skills · " + (job.evaluation.matched_skills.join(", ") || "None verified")),
      el("p", "Skills to review · " + (job.evaluation.skills.filter(name => !job.evaluation.matched_skills.includes(name)).join(", ") || "None identified")),
      textList(job.evaluation.matched_skills.slice(0, 6).map(skill =>
        "Prepare a verified example of how you used " + skill + ", including your decisions and how you checked the result.")),
      ...job.evaluation.salary.map(line => el("p", line))));
  }
  if (["MATCHED", "FLAGGED", "PREPARING", "READY_FOR_REVIEW"].includes(job.status) && !job.evaluation?.hard_exclusions.length) {
    root.append(collapsible("Prepare application documents", actionForm([
      {name: "mode", title: "Resume mode", values: [["smart", "Smart"], ["default", "Default only"], ["tailor", "Always tailor"]], value: "smart"},
      {name: "letter_pdf", title: "The portal requests a cover letter attachment", type: "checkbox"},
    ], "Prepare package", async data => { await api(base + "/package", data); await refresh(); })));
  }
  for (const package_ of job.packages) {
    const head = "Package " + package_.id + " · " + timeText(package_.created_at) + (package_.approved ? "" : " · Preview");
    let content;
    content = collapsible(head, button("View package", async () => {
      try {
        const query = new URLSearchParams({id: package_.id});
        const response = await fetch(pathWithMode(base + "/package", query));
        const pkg = await response.json();
        if (!response.ok) throw new Error(pkg.error);
        content.querySelector(".package-body")?.remove();
        content.append(drawPackage(job, pkg, base));
      } catch (error) { content.append(el("p", error.message, "feedback error")); }
    }));
    root.append(content);
  }
  if (!demo) root.append(screeningPanel(job, base));
  if (job.application) root.append(applicationArchive(job, base));
  root.append(applicationForm(job, base, refresh));
  root.append(collapsible("Job notes", actionForm([
    {name: "note", title: "Private notes", type: "textarea", value: job.notes},
  ], "Save notes", async (data, say) => {
    await api(base + "/application", {...data, action: "note"});
    say("Notes saved.");
  })));
  root.append(button("Delete local job record", async () => {
    if (!confirm("Permanently delete this job and its local snapshots, documents, and history?")) return;
    try {
      await api(base + "/delete", {confirmed: true});
      $("detail-dialog").close();
      if (!$("job-view").hidden) await refreshJobs();
    } catch (error) {
      root.append(el("p", error.message, "feedback error"));
    }
  }, "danger"));
}

function drawPackage(job, pkg, base) {
  const node = el("div", null, "package-body stack");
  const downloads = el("div", null, "row");
  for (const artifact of pkg.artifacts) {
    downloads.append(downloadArtifact(artifact.id, "Download " + label(artifact.kind.replaceAll("-", "_"))));
  }
  node.append(el("p", pkg.content.reason));
  if (pkg.content.summary && (pkg.content.skill_groups || pkg.content.display_skills)) {
    const changes = pkg.content.tailoring;
    const areas = [["summary_changed", "Summary"], ["skills_changed", "Skills and keywords"],
      ["work_reordered", "Experience bullet order"], ["projects_reordered", "Project order"]];
    const changed = areas.filter(([key]) => changes?.[key]).map(([, name]) => name);
    const groups = pkg.content.skill_groups ?? [{ heading: "Frontend skills", items: pkg.content.display_skills }];
    const skills = groups.map(group => {
      const paragraph = el("p");
      paragraph.append(el("strong", group.heading), el("br"), document.createTextNode(group.items.join(", ")));
      return paragraph;
    });
    node.append(collapsible("Resume content",
      ...(changed.length ? [el("p", "Tailored sections · " + changed.join(", "))] : []),
      el("p", pkg.content.summary), ...skills));
  }
  node.append(downloads);
  if (pkg.content.cover_letter) {
    node.append(el("pre", pkg.content.cover_letter), button("Copy cover letter", async () => {
      try { await navigator.clipboard.writeText(pkg.content.cover_letter); }
      catch { node.append(el("p", "Select and copy the displayed text.")); }
    }));
  }
  if (demo) {
    node.append(button("Open synthetic form in dedicated Chrome", async () => {
      try {
        await api(base + "/assist", {});
        watchBrowser(node);
      } catch (error) { node.append(el("p", error.message, "feedback error")); }
    }));
  } else if (pkg.approved && !job.application) {
    node.append(actionForm([
      {name: "rechecked", title: "I verified the posting is open and the employer URL is current", type: "checkbox", required: true},
    ], "Review manual handoff", async (data, say, form) => {
      const handoff = await api(base + "/handoff", {...data, package_id: pkg.id});
      say("Handoff recorded locally.");
      form.after(link("Open employer portal manually", handoff.url));
    }));
  }
  return node;
}

async function watchBrowser(node) {
  const status = el("p", "Opening dedicated browser…");
  node.append(status, button("Close browser preview", async () => {
    try { await api("/api/browser", {}); }
    catch (error) { status.textContent = error.message; }
  }));
  for (let check = 0; check < 30 && node.isConnected; check++) {
    try {
      const data = await api("/api/browser");
      status.textContent = label(data.state);
      if (data.state !== "OPENING") return;
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

function screeningPanel(job, base) {
  const selected = selectedScreening.get(job.id) || new Map();
  selectedScreening.set(job.id, selected);
  const container = collapsible("Look up a confirmed screening answer");
  container.addEventListener("toggle", async () => {
    if (!container.open || container.querySelector("form")) return;
    try {
      const fields = await api("/api/screening-fields");
      const form = actionForm([
        {name: "field", title: "Question type", values: Object.entries(fields), value: "notice"},
        {name: "required", title: "Question is mandatory", type: "checkbox"},
        {name: "lawful_verified", title: "I verified mandatory current-pay disclosure is lawful and asks for this basis", type: "checkbox"},
        {name: "negotiable_accepted", title: "Portal accepts Negotiable", type: "checkbox"},
        {name: "amount", title: "Researched expected figure or range"},
        {name: "currency", title: "Currency code"},
        {name: "unit", title: "Time unit", values: [["", "Choose"], ...["annual", "monthly", "day", "hour"].map(v => [v, label(v)])]},
        {name: "basis", title: "Expected pay basis", values: [["", "Choose"], ...["gross base", "gross total", "net base", "net total"].map(v => [v, label(v)])]},
        {name: "employment_type", title: "Employment type", values: [["", "Choose"], ["permanent", "Permanent"], ["contract", "Contract"]]},
        {name: "market_url", title: "Market evidence URL", type: "url"},
        {name: "advertised_url", title: "Advertised pay URL, if available", type: "url"},
        {name: "market_date", title: "Evidence date", type: "date"},
        {name: "visa_url", title: "Official visa threshold evidence URL", type: "url"},
        {name: "rationale", title: "Market comparison and pay basis", type: "textarea"},
        {name: "salary_reviewed", title: "I reviewed the local market and comparable pay", type: "checkbox"},
        {name: "visa_checked", title: "I checked the applicable visa salary rules", type: "checkbox"},
        {name: "visa_threshold_applies", title: "A visa salary threshold applies", type: "checkbox"},
      ], "Look up answer", async (data, say) => {
        const result = await api(base + "/screening", data);
        const display = result.value === null ? "" : Array.isArray(result.value) ? result.value.join(", ") : String(result.value);
        say([display, result.explanation].filter(Boolean).join(" · "), !!result.flag);
        form.querySelector(".save-answer")?.remove();
        if (result.revision) {
          form.append(button("Use in application archive if disclosed", () => {
            selected.set(data.field, result.revision);
            say("Selected for the application archive.");
          }, "save-answer"));
        }
      });
      const fieldSelect = form.elements.field;
      const showRelevant = () => {
        const expected = fieldSelect.value === "expected";
        const current = fieldSelect.value.startsWith("current_");
        for (const name of ["lawful_verified", "currency", "unit", "negotiable_accepted", "amount", "basis", "employment_type",
          "market_url", "advertised_url", "market_date", "visa_url", "rationale", "salary_reviewed", "visa_checked", "visa_threshold_applies"]) {
          form.elements[name].closest("label").hidden = ["currency", "unit"].includes(name) ? !(expected || current) :
            name === "lawful_verified" ? !current : !expected;
        }
      };
      fieldSelect.addEventListener("change", showRelevant);
      showRelevant();
      container.append(form);
    } catch (error) { container.append(el("p", error.message, "feedback error")); }
  });
  return container;
}

function applicationArchive(job, base) {
  const box = el("div");
  box.append(el("p", label(job.application.outcome) + " · " + timeText(job.application.recorded_at)),
    el("pre", job.application.evidence));
  box.append(button("View recorded package and answers", async () => {
    try {
      const archive = await api(base + "/application");
      const details = el("div", null, "stack");
      if (archive.externally_prepared) details.append(el("p", "External materials were recorded without a local package."));
      if (archive.cover_letter) details.append(el("pre", archive.cover_letter));
      if (archive.answers.length) details.append(textList(archive.answers.map(row => row.label + " · " + row.value)));
      for (const item of archive.artifacts) details.append(downloadArtifact(item.id, "Download used " + item.kind));
      box.querySelector(".stack")?.remove();
      box.append(details);
    } catch (error) { box.append(el("p", error.message, "feedback error")); }
  }));
  return collapsible("Application archive", box);
}

function applicationForm(job, base, refresh) {
  if (job.applied_at) {
    return collapsible("Review application outcome", actionForm([
      {name: "action", title: "Outcome", values: [["interview", "Interview"], ["rejected", "Rejected"]], value: "interview"},
      {name: "date", title: "Interview date if scheduled", type: "date"},
    ], "Save outcome", async data => { await api(base + "/application", data); await refresh(); }));
  }
  const fields = [
    {name: "action", title: "Observed outcome", values: [["submitted", "Confirmed submitted"], ["unconfirmed", "Submission uncertain"], ["failed", "Failed"]], value: "submitted"},
    {name: "evidence", title: "Confirmation, reference ID, or observed outcome", type: "textarea", required: true},
    {name: "channel", title: "Application channel", value: "Manual"},
    {name: "date", title: "Application date", type: "date"},
  ];
  if (!job.application) {
    fields.push({name: "package_id", title: "Materials used", values: [
      ["", "Choose package or confirm external materials"],
      ...job.packages.map(pkg => [pkg.id, "Package " + pkg.id]),
    ]}, {name: "external_package", title: "I used materials prepared outside this workspace", type: "checkbox"},
    {name: "letter_format", title: "Cover letter format used", values: [
      ["none", "None"], ["text", "Pasted text"], ["attachment", "PDF attachment"],
    ], value: "none"},
    {name: "cover_letter_used", title: "Exact pasted text if edited or prepared externally", type: "textarea"});
  }
  fields.push({name: "confirmed", title: "I verified and recorded this outcome myself", type: "checkbox", required: true});
  return collapsible("Record manual application outcome", actionForm(fields, "Record outcome", async data => {
    await api(base + "/application", {...data, screening: [...(selectedScreening.get(job.id)?.values() || [])]});
    await refresh();
  }));
}

$("alert-file").addEventListener("change", async event => {
  try {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > 500_000) throw new Error("The alert exceeds the local import limit.");
    const result = await api("/api/alert", {message: await file.text()});
    $("import-form").elements.description.value = result.text;
    feedback("Alert text loaded. Verify job details and permission to retain it before importing.", false, "import-feedback");
  } catch (error) { feedback(error.message, true, "import-feedback"); }
});
