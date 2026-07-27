const root = window.REELMD_ROOT || "";
const form = document.querySelector("#reel-form");
const jobs = document.querySelector("#jobs");
const errorBox = document.querySelector("#form-error");

async function refreshJobs() {
  const response = await fetch(`${root}/api/v1/jobs?limit=20`);
  if (!response.ok) return;
  const data = await response.json();
  jobs.innerHTML = data.length ? data.map(jobCard).join("") : '<p class="empty">No Reel jobs yet.</p>';
}

function escapeHtml(value) {
  return String(value || "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

function jobCard(job) {
  const output = job.output_url ? `<a href="${root}${job.output_url}">View Markdown</a> | <a href="${root}${job.output_url}?download=true">Download</a> | <button class="quiet copy" data-url="${root}${job.output_url}">Copy</button>` : "";
  const retry = !["queued","downloading","downloaded","analyzing","rendering","succeeded"].includes(job.status)
    ? `<select class="retry-provider" aria-label="Retry provider">
        <option value="${job.provider}">${job.provider}</option>
        ${["gemini","openai","ollama"].filter(p=>p!==job.provider).map(p=>`<option value="${p}">${p}</option>`).join("")}
      </select><button class="quiet retry" data-id="${job.id}">Retry</button>` : "";
  return `<article class="job"><div><strong>${escapeHtml(job.shortcode)}</strong><span class="badge ${job.status}">${escapeHtml(job.status.replaceAll("_"," "))}</span></div>
    <small>${escapeHtml(job.provider)} | ${escapeHtml(job.created_at)}</small>
    ${job.error_message ? `<p class="error">${escapeHtml(job.error_message)}</p>` : ""}
    <div>${output}${retry}</div></article>`;
}

form?.addEventListener("submit", async event => {
  event.preventDefault();
  errorBox.textContent = "";
  const body = {url: form.url.value, provider: form.provider.value || null};
  const response = await fetch(`${root}/api/v1/jobs`, {method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) {
    errorBox.textContent = result.detail || "Could not submit this Reel.";
    return;
  }
  form.url.value = "";
  await refreshJobs();
});

jobs?.addEventListener("click", async event => {
  const copy = event.target.closest(".copy");
  if (copy) {
    const response = await fetch(copy.dataset.url);
    if (response.ok) {
      await navigator.clipboard.writeText(await response.text());
      copy.textContent = "Copied";
    }
    return;
  }
  const button = event.target.closest(".retry");
  if (!button) return;
  const provider = button.parentElement.querySelector(".retry-provider")?.value || null;
  await fetch(`${root}/api/v1/jobs/${button.dataset.id}/retry`, {method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({provider})});
  await refreshJobs();
});

const ollamaButton = document.querySelector("#test-ollama");
if (ollamaButton) {
  ollamaButton.addEventListener("click", async () => {
    const result = document.querySelector("#ollama-result");
    result.textContent = "Checking...";
    try {
      const response = await fetch(`${root}/api/v1/setup/ollama`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Connection failed");
      result.textContent = `Connected${body.models.length ? ` - ${body.models.join(", ")}` : ""}`;
    } catch (error) {
      result.textContent = error.message;
    }
  });
}

document.querySelector("#refresh")?.addEventListener("click", refreshJobs);
setInterval(refreshJobs, 3000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register(`${root}/service-worker.js`);
