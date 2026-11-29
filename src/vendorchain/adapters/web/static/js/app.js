const state = {
  me: null,
  orgId: null,
  vendors: [],
  edges: [],
  catalog: [],
  lastRun: null,
  realOrgId: localStorage.getItem("vc_real_org") || null,
  addingOrg: false, // true while the "Add a business" form is open
};

function csvEscape(value) {
  const s = String(value ?? "");
  if (/[",\n]/.test(s)) return `"${s.replaceAll('"', '""')}"`;
  return s;
}

function downloadCsv(filename, headers, rows) {
  const lines = [
    headers.map(csvEscape).join(","),
    ...rows.map((row) => row.map(csvEscape).join(",")),
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function isExampleOrg(name) {
  return typeof name === "string" && name.startsWith("Example —");
}

// Display names for stored values (the API keeps the raw values).
const ROLE_LABELS = {
  payments: "Payments", payroll: "Payroll", it_support: "IT support", email: "Email",
  website: "Website", billing: "Billing", cloud: "Cloud", hvac: "HVAC", other: "Other",
};
const ACCESS_LABELS = {
  read: "Look only", write: "Change things", admin: "Full admin", remote_admin: "Remote control",
};
function prettyLabel(map, value) {
  if (map[value]) return map[value];
  const s = String(value || "").replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function capFirst(msg) {
  return msg ? msg.charAt(0).toUpperCase() + msg.slice(1) : msg;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    credentials: "same-origin",
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? capFirst(data.detail) : "Request failed");
  return data;
}

function $(id) { return document.getElementById(id); }

async function showView(name) {
  document.querySelectorAll("main > section").forEach((s) => s.classList.add("hidden"));
  const setup = !state.orgId || state.addingOrg;
  if (setup) {
    $("view-setup").classList.remove("hidden");
    $("cancel-add-org").classList.toggle("hidden", !state.orgId);
  } else {
    $(`view-${name}`).classList.remove("hidden");
  }
  document.querySelectorAll(".nav button").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === name);
  });
  if (!setup && name === "rank") {
    await ensureRankLoaded();
  }
  if (!setup && (name === "home" || name === "links" || name === "rank")) {
    drawLiveChain(name === "rank" ? "rank-chain" : name === "links" ? "links-chain" : "home-chain");
  }
}

async function ensureRankLoaded() {
  if (!state.orgId) return;
  if (state.lastRun && state.lastRun.scores?.length) {
    renderRank(state.lastRun);
    return;
  }
  try {
    // Only real rankings: a "Try a fix" what-if must not replace the current ranking.
    const runs = await api(`/api/orgs/${state.orgId}/runs?kind=baseline`);
    if (runs.length) {
      renderRank(runs[0]);
      return;
    }
    // No saved run yet — compute chain ranking automatically
    const run = await api(`/api/orgs/${state.orgId}/assess`, { method: "POST", body: "{}" });
    renderRank(run);
  } catch (ex) {
    $("r-err").textContent = ex.message;
  }
}

function wrapLabel(name, maxLen = 16) {
  const words = String(name).split(/\s+/).filter(Boolean);
  if (!words.length) return [""];
  const lines = [];
  let cur = "";
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (next.length <= maxLen) {
      cur = next;
    } else {
      if (cur) lines.push(cur);
      // Hard-split very long tokens instead of ellipsis-cutting the whole name
      if (w.length > maxLen) {
        for (let i = 0; i < w.length; i += maxLen) {
          lines.push(w.slice(i, i + maxLen));
        }
        cur = "";
      } else {
        cur = w;
      }
    }
  }
  if (cur) lines.push(cur);
  return lines.slice(0, 3);
}

function drawLiveChain(targetId) {
  const el = $(targetId);
  if (!el) return;
  const vendors = state.vendors || [];
  const edges = state.edges || [];
  if (!vendors.length) {
    el.innerHTML = "";
    return;
  }

  const left = vendors.slice(0, 6);
  const rowH = left.length <= 3 ? 56 : 44;
  const top = 28;
  const H = Math.max(220, top * 2 + (left.length - 1) * rowH + 20);
  const W = 720;
  const nodeX = 210;
  const cx = 560;
  const cy = H / 2;
  const pts = left.map((v, i) => {
    const y =
      left.length === 1 ? cy : top + i * ((H - top * 2) / Math.max(1, left.length - 1));
    return { v, x: nodeX, y };
  });

  const byId = Object.fromEntries(vendors.map((v) => [v.id, v]));
  const uid = targetId.replace(/[^a-zA-Z0-9]/g, "");
  const paths = edges
    .map((e, i) => {
      const from = pts.find((p) => p.v.id === e.from_vendor_id);
      const toVendor = e.to_vendor_id ? byId[e.to_vendor_id] : null;
      const toPt = toVendor ? pts.find((p) => p.v.id === toVendor.id) : null;
      // Only draw edges that touch a visible node (or go to "You")
      if (!from && !toPt && e.to_vendor_id) return "";
      const x1 = from ? from.x : nodeX;
      const y1 = from ? from.y : cy;
      const x2 = toPt ? toPt.x : cx;
      const y2 = toPt ? toPt.y : cy;
      if (!from && toPt) {
        // inbound from off-screen vendor — skip clutter
        return "";
      }
      const midX = (x1 + x2) / 2;
      const d = `M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`;
      const color = i % 2 ? "#ffb86b" : "#9af0c8";
      const pid = `${uid}-lc${i}`;
      return `<path class="link" id="${pid}" d="${d}" />
        <circle r="4" fill="${color}">
          <animateMotion dur="${2 + (i % 3) * 0.35}s" begin="${i * 0.2}s" repeatCount="indefinite">
            <mpath href="#${pid}"/>
          </animateMotion>
        </circle>`;
    })
    .join("");

  const nodes = pts
    .map((p) => {
      const lines = wrapLabel(p.v.name, 18);
      const startY = p.y - ((lines.length - 1) * 12) / 2;
      const tspans = lines
        .map(
          (line, li) =>
            `<tspan x="${p.x - 28}" y="${startY + li * 12}" text-anchor="end">${escapeHtml(line)}</tspan>`
        )
        .join("");
      return `
      <circle class="node" cx="${p.x}" cy="${p.y}" r="14" />
      <text class="node-label">${tspans}</text>`;
    })
    .join("");

  const more =
    vendors.length > left.length
      ? `<text class="more-label" x="16" y="${H - 10}">+${vendors.length - left.length} more vendors</text>`
      : "";

  el.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Vendor connection diagram">
      ${paths}
      ${nodes}
      <circle class="hub" cx="${cx}" cy="${cy}" r="28" />
      <text class="hub-text" x="${cx}" y="${cy + 5}" text-anchor="middle">You</text>
      ${more}
    </svg>`;
}

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function loadMe() {
  state.me = await api("/api/me");
  $("user-email").textContent = state.me.email;
  const sel = $("org-select");
  sel.innerHTML = "";
  state.me.orgs.forEach((o) => {
    const opt = document.createElement("option");
    opt.value = o.id;
    opt.textContent = o.name;
    sel.appendChild(opt);
  });
  if (state.me.orgs.length) {
    const real = state.me.orgs.find((o) => !isExampleOrg(o.name));
    if (real) {
      state.realOrgId = real.id;
      localStorage.setItem("vc_real_org", real.id);
    }
    state.orgId = localStorage.getItem("vc_org") || (real ? real.id : state.me.orgs[0].id);
    if (!state.me.orgs.find((o) => o.id === state.orgId)) {
      state.orgId = real ? real.id : state.me.orgs[0].id;
    }
    sel.value = state.orgId;
  } else {
    state.orgId = null;
  }
}

async function loadCatalog() {
  state.catalog = await api("/api/catalog");
  const sel = $("v-catalog");
  sel.innerHTML = '<option value="">(Not in list)</option>';
  state.catalog.forEach((c) => {
    const opt = document.createElement("option");
    opt.value = c.slug;
    opt.textContent = c.name;
    sel.appendChild(opt);
  });
}

const CRIT_OPTIONS = { "0.35": "Not very bad", "0.6": "Somewhat bad", "0.85": "Very bad" };

// Show the business's current criticality; values set elsewhere (e.g. 0.95 in the
// Target sample) get their own "Custom" entry so they aren't silently changed.
function renderCritControl(org) {
  const sel = $("home-crit");
  const current = String(Number(org.data_criticality));
  sel.innerHTML = Object.entries(CRIT_OPTIONS)
    .map(([v, label]) => `<option value="${v}">${label}</option>`).join("");
  if (!CRIT_OPTIONS[current]) {
    const opt = document.createElement("option");
    opt.value = current;
    opt.textContent = `Custom (${current})`;
    sel.appendChild(opt);
  }
  sel.value = current;
  const role = state.me?.orgs.find((o) => o.id === org.id)?.role;
  const owner = role === "owner";
  sel.disabled = !owner;
  $("save-crit").disabled = !owner;
  $("crit-msg").textContent = owner ? "" : "Only the business owner can change this.";
  $("crit-err").textContent = "";
}

async function refreshOrgData(opts = {}) {
  const { keepView = false, clearRun = false } = opts;
  if (!state.orgId) {
    showView("home");
    return;
  }
  localStorage.setItem("vc_org", state.orgId);
  if (clearRun) {
    state.lastRun = null;
    const dlRank = $("dl-rank-csv");
    if (dlRank) dlRank.disabled = true;
  }
  const summary = await api(`/api/orgs/${state.orgId}/summary`);
  state.vendors = await api(`/api/orgs/${state.orgId}/vendors`);
  state.edges = await api(`/api/orgs/${state.orgId}/edges`);

  $("c1").textContent = (state.vendors.length ? "✓" : "○") + " Listed vendors";
  $("c1").classList.toggle("done", !!state.vendors.length);
  $("c2").textContent = (state.edges.length ? "✓" : "○") + " Mapped connections";
  $("c2").classList.toggle("done", !!state.edges.length);
  $("c3").textContent = (summary.has_run ? "✓" : "○") + " Saw ranking";
  $("c3").classList.toggle("done", !!summary.has_run);

  renderCritControl(summary.org);
  const example = isExampleOrg(summary.org.name);
  $("example-banner").classList.toggle("hidden", !example);
  $("home-title").textContent = summary.org.name;
  $("home-stats").innerHTML = `
    <div class="stat"><div class="l">Vendors</div><div class="v">${summary.vendor_count}</div></div>
    <div class="stat"><div class="l">Connections</div><div class="v">${summary.edge_count}</div></div>
    <div class="stat"><div class="l">Ranking</div><div class="v">${summary.has_run ? "Ready" : "—"}</div></div>
    <div class="stat"><div class="l">Top worry</div><div class="v" style="font-size:1.05rem;padding-top:.35rem">${summary.top ? escapeHtml(summary.top.name) : "—"}</div></div>`;
  if (example) {
    $("home-tip").textContent = "This is sample data for learning. Use “Back to my business” when you’re done.";
  } else if (!summary.vendor_count) {
    $("home-tip").textContent = "Next: add vendors, or upload a CSV with can_reach dependencies.";
  } else if (!summary.edge_count) {
    $("home-tip").textContent = "Next: map who can reach whom (or re-upload CSV with can_reach).";
  } else if (!summary.has_run) {
    $("home-tip").textContent = "Next: open Your ranking — chain scores load automatically.";
  } else {
    $("home-tip").textContent = "You’re set. Review the ranking or try a fix.";
  }

  renderVendors();
  renderEdges();
  fillVendorSelects();
  if (!keepView) {
    showView(document.querySelector(".nav button.on")?.dataset.view || "home");
  }
}

function renderVendors() {
  $("vendor-table").innerHTML = state.vendors.map((v) => `
    <tr>
      <td>${escapeHtml(v.name)}</td>
      <td>${prettyLabel(ROLE_LABELS, v.role_category)}</td>
      <td>${prettyLabel(ACCESS_LABELS, v.access_level)}</td>
      <td><button class="btn-quiet" data-del-v="${v.id}" type="button">Remove</button></td>
    </tr>`).join("");
}

function renderEdges() {
  $("edge-table").innerHTML = state.edges.map((e) => `
    <tr>
      <td>${escapeHtml(e.from_name)}</td>
      <td>${escapeHtml(e.to_name)}</td>
      <td>${e.strength}</td>
      <td><button class="btn-quiet" data-del-e="${e.id}" type="button">Remove</button></td>
    </tr>`).join("");
}

function fillVendorSelects() {
  const opts = state.vendors.map((v) => `<option value="${escapeHtml(v.id)}">${escapeHtml(v.name)}</option>`).join("");
  $("e-from").innerHTML = opts;
  $("e-to").innerHTML = `<option value="">Your business</option>` + opts;
  $("fix-vendor").innerHTML = opts;
}

function selectedMulti(sel) {
  return [...sel.selectedOptions].map((o) => o.value);
}

$("org-select").onchange = async (e) => {
  state.addingOrg = false;
  state.orgId = e.target.value;
  state.lastRun = null;
  const org = state.me.orgs.find((o) => o.id === state.orgId);
  if (org && !isExampleOrg(org.name)) {
    state.realOrgId = org.id;
    localStorage.setItem("vc_real_org", org.id);
  }
  await refreshOrgData({ clearRun: true });
};

$("back-to-mine").onclick = async () => {
  const real =
    state.realOrgId ||
    (state.me.orgs.find((o) => !isExampleOrg(o.name)) || {}).id;
  if (!real) return;
  state.orgId = real;
  $("org-select").value = real;
  localStorage.setItem("vc_org", real);
  await refreshOrgData();
  showView("home");
};

document.querySelectorAll(".nav button").forEach((b) => {
  b.onclick = () => {
    if (!state.orgId) return;
    state.addingOrg = false;
    showView(b.dataset.view);
  };
});

$("logout").onclick = async () => {
  await api("/api/auth/logout", { method: "POST", body: "{}" });
  location.href = "/";
};

$("save-crit").onclick = async () => {
  $("crit-err").textContent = "";
  $("crit-msg").textContent = "";
  const value = Number($("home-crit").value);
  try {
    const out = await api(`/api/orgs/${state.orgId}`, {
      method: "PATCH",
      body: JSON.stringify({ data_criticality: value }),
    });
    const org = state.me?.orgs.find((o) => o.id === state.orgId);
    if (org) org.data_criticality = out.data_criticality;
    await refreshOrgData({ clearRun: true, keepView: true });
    $("crit-msg").textContent = out.rescored
      ? "Saved. Your ranking has been updated."
      : "Saved. It will be used when you add vendors.";
  } catch (ex) {
    $("crit-err").textContent = ex.message;
  }
};

$("add-org").onclick = () => {
  state.addingOrg = true;
  $("setup-err").textContent = "";
  $("new-org-name").value = "";
  $("new-org-slug").value = "";
  showView("home");
};

$("cancel-add-org").onclick = () => {
  state.addingOrg = false;
  showView("home");
};

$("create-org").onclick = async () => {
  $("setup-err").textContent = "";
  try {
    const org = await api("/api/orgs", {
      method: "POST",
      body: JSON.stringify({
        name: $("new-org-name").value,
        slug: $("new-org-slug").value.trim() || null,
        industry: $("new-org-industry").value,
        data_criticality: Number($("new-org-crit").value),
      }),
    });
    state.addingOrg = false;
    localStorage.setItem("vc_org", org.id);
    await loadMe();
    state.orgId = org.id;
    $("org-select").value = org.id;
    state.realOrgId = org.id;
    localStorage.setItem("vc_real_org", org.id);
    state.lastRun = null;
    await refreshOrgData({ clearRun: true });
    showView("home");
  } catch (ex) {
    $("setup-err").textContent = ex.message;
  }
};

$("add-vendor").onclick = async () => {
  try {
    await api(`/api/orgs/${state.orgId}/vendors`, {
      method: "POST",
      body: JSON.stringify({
        name: $("v-name").value,
        role_category: $("v-role").value,
        access_level: $("v-access").value,
        data_classes: selectedMulti($("v-data")),
        catalog_slug: $("v-catalog").value || null,
        controls: [],
      }),
    });
    $("v-name").value = "";
    $("v-err").textContent = "";
    await refreshOrgData();
    showView("vendors");
  } catch (ex) {
    $("v-err").textContent = ex.message;
  }
};

document.body.addEventListener("click", async (e) => {
  const v = e.target.getAttribute("data-del-v");
  const ed = e.target.getAttribute("data-del-e");
  const fx = e.target.getAttribute("data-fixture");
  if (v) {
    await api(`/api/orgs/${state.orgId}/vendors/${v}`, { method: "DELETE" });
    await refreshOrgData();
    showView("vendors");
  }
  if (ed) {
    await api(`/api/orgs/${state.orgId}/edges/${ed}`, { method: "DELETE" });
    await refreshOrgData();
    showView("links");
  }
  if (fx) {
    // Keep your real business; open example as a separate labeled workspace.
    if (state.orgId) {
      const cur = state.me.orgs.find((o) => o.id === state.orgId);
      if (cur && !isExampleOrg(cur.name)) {
        state.realOrgId = cur.id;
        localStorage.setItem("vc_real_org", cur.id);
      }
    }
    state.addingOrg = false;
    const out = await api("/api/fixtures", {
      method: "POST",
      body: JSON.stringify({ fixture: fx, mode: "new", org_id: null }),
    });
    await loadMe();
    state.orgId = out.org_id;
    localStorage.setItem("vc_org", out.org_id);
    $("org-select").value = out.org_id;
    state.lastRun = null;
    await refreshOrgData();
    await showView("rank"); // auto-loads / runs chain ranking
  }
});

$("add-edge").onclick = async () => {
  try {
    await api(`/api/orgs/${state.orgId}/edges`, {
      method: "POST",
      body: JSON.stringify({
        from_vendor_id: $("e-from").value,
        to_vendor_id: $("e-to").value || null,
        strength: Number($("e-strength").value),
      }),
    });
    $("e-err").textContent = "";
    await refreshOrgData();
    showView("links");
  } catch (ex) {
    $("e-err").textContent = ex.message;
  }
};

function renderRank(run) {
  state.lastRun = run;
  $("dl-rank-csv").disabled = !(run && run.scores && run.scores.length);
  $("rank-table-wrap").classList.remove("hidden");
  $("rank-empty")?.classList.add("hidden");
  $("rank-table").innerHTML = run.scores.map((s, i) => {
    const delta = Number((s.chain - s.alone).toFixed(3));
    const deltaLabel = delta > 0 ? `+${delta}` : `${delta}`;
    return `
    <tr>
      <td>${i + 1}</td>
      <td>${escapeHtml(s.name)}</td>
      <td>${s.alone}</td>
      <td><strong>${s.chain}</strong></td>
      <td>${deltaLabel}</td>
      <td>${escapeHtml(s.path || "—")}</td>
    </tr>`;
  }).join("");
  $("advice").innerHTML = run.advice.map((a) => `
    <div class="panel">
      <span class="tag ${a.action}">${a.action_label}</span>
      <h3 style="margin:.35rem 0;font-family:Newsreader,Georgia,serif">${escapeHtml(a.vendor)}</h3>
      <p style="margin:0;color:var(--muted)">${escapeHtml(a.why)}</p>
    </div>`).join("");
  drawLiveChain("rank-chain");
}

$("run-assess").onclick = async () => {
  try {
    const run = await api(`/api/orgs/${state.orgId}/assess`, { method: "POST", body: "{}" });
    $("r-err").textContent = "";
    renderRank(run);
    await refreshOrgData({ keepView: true });
    await showView("rank");
  } catch (ex) {
    $("r-err").textContent = ex.message;
  }
};

$("dl-vendors-csv").onclick = () => {
  const byId = Object.fromEntries(state.vendors.map((v) => [v.id, v.name]));
  const reachByFrom = {};
  for (const e of state.edges) {
    const key = e.from_vendor_id;
    if (!reachByFrom[key]) reachByFrom[key] = [];
    reachByFrom[key].push(e.to_vendor_id ? byId[e.to_vendor_id] || "" : "Your business");
  }
  downloadCsv(
    "vendorchain-vendors.csv",
    ["name", "role_category", "access_level", "data_classes", "catalog_slug", "can_reach", "strength"],
    state.vendors.map((v) => [
      v.name,
      v.role_category,
      v.access_level,
      (v.data_classes || []).join("|"),
      "",
      (reachByFrom[v.id] || ["Your business"]).join("|"),
      "0.7",
    ])
  );
};

const CSV_HEADERS = [
  "name",
  "role_category",
  "access_level",
  "data_classes",
  "catalog_slug",
  "can_reach",
  "strength",
];

$("dl-sample-csv").onclick = () => {
  // Empty template for the user's real vendors — placeholders only.
  downloadCsv("vendorchain-vendors-template.csv", CSV_HEADERS, [
    ["My POS vendor", "payments", "admin", "financial|customer", "", "Your business", "1.0"],
    ["My payroll vendor", "payroll", "write", "pii|financial", "", "Your business", "0.7"],
    ["My IT helper", "it_support", "remote_admin", "credentials|internal", "", "My POS vendor|Your business", "0.85"],
  ]);
};

$("clear-vendors").onclick = async () => {
  if (!state.orgId) return;
  const org = state.me?.orgs?.find((o) => o.id === state.orgId);
  const label = org?.name || "this business";
  if (!confirm(`Remove all vendors and connections from “${label}”?`)) return;
  try {
    await api(`/api/orgs/${state.orgId}/vendors`, { method: "DELETE" });
    state.lastRun = null;
    $("csv-err").textContent = "";
    $("csv-ok").textContent = "Cleared. Add your own vendors or upload your CSV.";
    await refreshOrgData({ clearRun: true, keepView: true });
    await showView("vendors");
  } catch (ex) {
    $("csv-err").textContent = ex.message;
  }
};

$("load-demo-csv").onclick = async () => {
  // Never dump demo vendors into the user's real business.
  try {
    if (state.orgId && state.me?.orgs?.find((o) => o.id === state.orgId && !isExampleOrg(o.name))) {
      state.realOrgId = state.orgId;
      localStorage.setItem("vc_real_org", state.orgId);
    }
    const out = await api("/api/fixtures", {
      method: "POST",
      body: JSON.stringify({ fixture: "restaurant.json", mode: "new", org_id: null }),
    });
    await loadMe();
    state.orgId = out.org_id;
    state.lastRun = null;
    localStorage.setItem("vc_org", out.org_id);
    $("org-select").value = out.org_id;
    await refreshOrgData({ clearRun: true, keepView: true });
    await showView("rank");
    $("csv-ok").textContent = "Opened as Example — not your real business.";
  } catch (ex) {
    $("csv-err").textContent = ex.message;
  }
};

$("upload-csv").onclick = async () => {
  const input = $("csv-file");
  const err = $("csv-err");
  const ok = $("csv-ok");
  err.textContent = "";
  ok.textContent = "";
  if (!input.files || !input.files[0]) {
    err.textContent = "Choose your CSV first (Download empty template).";
    return;
  }
  const org = state.me?.orgs?.find((o) => o.id === state.orgId);
  if (org && !isExampleOrg(org.name)) {
    const okUpload = confirm(
      `Upload into your real business “${org.name}”?\n\nOnly do this with YOUR vendor names — not the Toast / Local IT MSP demo file.`
    );
    if (!okUpload) return;
  }
  try {
    const csvText = await input.files[0].text();
    const out = await api(`/api/orgs/${state.orgId}/vendors/import-csv`, {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, run_ranking: true }),
    });
    ok.textContent =
      `Imported ${out.vendors_created} vendors and ${out.edges_created} connections.` +
      (out.warnings?.length ? ` Notes: ${out.warnings.slice(0, 2).join(" · ")}` : "");
    if (out.ranking) {
      state.lastRun = out.ranking;
    }
    await refreshOrgData({ keepView: true });
    await showView("rank");
  } catch (ex) {
    err.textContent = ex.message;
  }
};

$("dl-rank-csv").onclick = () => {
  if (!state.lastRun) return;
  downloadCsv(
    "vendorchain-ranking.csv",
    ["rank", "vendor", "alone", "through_connections", "damage", "access", "weakness", "path", "advice"],
    state.lastRun.scores.map((s, i) => {
      const advice = (state.lastRun.advice || []).find((a) => a.vendor === s.name);
      return [
        i + 1,
        s.name,
        s.alone,
        s.chain,
        s.damage,
        s.access,
        s.weakness,
        s.path || "",
        advice ? `${advice.action_label}: ${advice.why}` : "",
      ];
    })
  );
};

$("run-fix").onclick = async () => {
  try {
    const run = await api(`/api/orgs/${state.orgId}/what-if`, {
      method: "POST",
      body: JSON.stringify({
        label: "Limit access",
        vendor_id: $("fix-vendor").value,
        access_level: $("fix-access").value,
        controls: ["mfa_enforced", "ip_allowlist"],
      }),
    });
    $("f-err").textContent = "";
    $("fix-table").innerHTML = run.scores.map((s) => `
      <tr><td>${escapeHtml(s.name)}</td><td><strong>${s.chain}</strong></td></tr>`).join("");
  } catch (ex) {
    $("f-err").textContent = ex.message;
  }
};

(async function init() {
  try {
    await loadMe();
    await loadCatalog();
    await refreshOrgData();
  } catch {
    location.href = "/login";
  }
})();
