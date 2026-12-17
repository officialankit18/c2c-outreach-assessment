const $ = (selector) => document.querySelector(selector);
let state = { rows: [], drafts: {}, selected: null, filter: "all" };
let draftURL = null;
const escapeHTML = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const displayTime = (value) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Time unavailable"
    : date.toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
};

function showStatus(message, error = false) {
  $("#status").textContent = message;
  $("#status").classList.toggle("error", error);
}

async function load(file) {
  $("#refresh").disabled = true;
  $("#upload").disabled = true;
  showStatus("Reviewing publication time, job location and contact details…");
  try {
    if (file && file.size > 2000000)
      throw new Error("Choose a JSON file smaller than 2 MB.");
    const options = file
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: await file.text(),
        }
      : {};
    const response = await fetch("/api/review", options);
    const result = await response.json();
    if (!response.ok)
      throw new Error(result.error || "The review could not be completed.");
    state = {
      ...state,
      ...result,
      selected: result.rows.find((r) => r.eligible)?.id ?? result.rows[0]?.id,
      filter: "all",
    };
    $("#search").value = "";
    document.querySelectorAll("[data-filter]").forEach((button) => {
      button.classList.toggle("selected", button.dataset.filter === "all");
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.filter === "all"),
      );
    });
    const eligible = state.rows.filter((r) => r.eligible).length;
    $("#total").textContent = state.rows.length;
    $("#eligible").textContent = eligible;
    $("#excluded").textContent = state.rows.length - eligible;
    $("#drafts").textContent = Object.keys(state.drafts).length;
    $("#timestamp").textContent = "Reviewed " + displayTime(result.reviewed_at);
    $("#export").disabled = state.rows.length === 0;
    showStatus(
      file
        ? "Imported posts reviewed. Email previews use the fictional sample candidate."
        : "Sample review complete. Select a post to see its decision and email preview.",
    );
    renderRows();
    renderDetail();
  } catch (error) {
    showStatus(
      error.message || "Unable to reach the review API. Please try again.",
      true,
    );
  } finally {
    $("#refresh").disabled = false;
    $("#upload").disabled = false;
    $("#upload").value = "";
  }
}

function renderRows() {
  const query = $("#search").value.toLowerCase();
  const rows = state.rows.filter(
    (row) =>
      (state.filter === "all" ||
        row.eligible === (state.filter === "eligible")) &&
      [row.author, row.title, row.location, row.reason, ...(row.emails || [])]
        .join(" ")
        .toLowerCase()
        .includes(query),
  );
  $("#rows").innerHTML = rows
    .map(
      (row) => `<tr class="${row.id === state.selected ? "chosen" : ""}">
    <td><button class="row-button"><strong>${escapeHTML(row.author || "Recruiter")}</strong><small>${escapeHTML(row.title || "Untitled post")}</small></button></td>
    <td>${escapeHTML(row.location || "Unconfirmed")}</td>
    <td><span class="pill ${row.eligible ? "yes" : "no"}">${escapeHTML(row.reason)}</span></td><td>↗</td></tr>`,
    )
    .join("");
  $("#rows")
    .querySelectorAll("tr")
    .forEach((element, index) =>
      element.addEventListener("click", () => {
        state.selected = rows[index].id;
        renderRows();
        renderDetail();
      }),
    );
  $("#empty").hidden = rows.length > 0;
  $("#count").textContent = `${rows.length} of ${state.rows.length} posts`;
}

function renderDetail() {
  if (draftURL) URL.revokeObjectURL(draftURL);
  draftURL = null;
  const row = state.rows.find((r) => r.id === state.selected);
  if (!row) {
    $("#detail").innerHTML =
      '<p class="empty">Select a post to review its details.</p>';
    return;
  }
  const name = row.author || "Recruiter";
  const initials = name
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("");
  const draft = state.drafts[row.id];
  $("#detail").innerHTML =
    `<div class="detail-head"><span>POST DETAILS</span><span class="pill ${row.eligible ? "yes" : "no"}">${escapeHTML(row.reason)}</span></div>
    <div class="avatar">${escapeHTML(initials)}</div><h3>${escapeHTML(name)}</h3><p class="meta">${escapeHTML(row.location || "Location unconfirmed")} · ${escapeHTML(displayTime(row.published_at))}</p>
    <p class="post">${escapeHTML(row.text)}</p>
    <dl class="details"><dt>Contact</dt><dd>${escapeHTML(row.emails.join(", ") || "No published email")}</dd><dt>Matched terms</dt><dd>${escapeHTML(row.keywords.join(" · ") || "None")}</dd></dl>
    ${draft ? `<section class="preview"><h4>Email preview</h4><p class="subject">${escapeHTML(draft.subject)}</p><pre>${escapeHTML(draft.body)}</pre><a id="download-draft" download="recruiter-draft.eml">Download email draft ↓</a><p class="note">Includes the fictional Jordan Reed PDF résumé. This preview uses the sample template.</p></section>` : '<section class="preview"><h4>Set aside for review</h4><p class="note">This post did not meet every eligibility check. Its decision is included in the CSV export.</p></section>'}`;
  if (draft) {
    const bytes = Uint8Array.from(atob(draft.eml), (c) => c.charCodeAt(0));
    draftURL = URL.createObjectURL(
      new Blob([bytes], { type: "message/rfc822" }),
    );
    $("#download-draft").href = draftURL;
  }
}

$("#refresh").addEventListener("click", () => load());
$("#upload").addEventListener("change", (event) => {
  if (event.target.files[0]) load(event.target.files[0]);
});
$("#search").addEventListener("input", renderRows);
document.querySelectorAll("[data-filter]").forEach((button) =>
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((tab) => {
      tab.classList.toggle("selected", tab === button);
      tab.setAttribute("aria-pressed", String(tab === button));
    });
    renderRows();
  }),
);
$("#export").addEventListener("click", () => {
  const cell = (value) => {
    let text = String(value ?? "");
    if (/^\s*[=+@-]/.test(text)) text = "'" + text;
    return '"' + text.replace(/"/g, '""') + '"';
  };
  const rows = [
    ["Recruiter", "Email", "Role", "Location", "Published at", "Decision"],
    ...state.rows.map((row) => [
      row.author,
      row.emails.join(", "),
      row.title,
      row.location,
      row.published_at,
      row.reason,
    ]),
  ];
  const url = URL.createObjectURL(
    new Blob(
      ["\uFEFF" + rows.map((row) => row.map(cell).join(",")).join("\r\n")],
      { type: "text/csv;charset=utf-8" },
    ),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "recruiter-review.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
load();
