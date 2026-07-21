const form = document.getElementById("upload-form");
const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const fileName = document.getElementById("file-name");
const submitBtn = document.getElementById("submit-btn");
const statusEl = document.getElementById("status");

function showStatus(message, kind) {
  statusEl.textContent = message;
  statusEl.className = `status ${kind}`;
  statusEl.hidden = false;
}

function setFiles(fileList) {
  if (!fileList || fileList.length === 0) return;
  const transfer = new DataTransfer();
  for (const f of fileList) transfer.items.add(f);
  fileInput.files = transfer.files;

  if (fileList.length === 1) {
    fileName.textContent = fileList[0].name;
  } else {
    fileName.textContent = `${fileList.length} file selezionati: ${Array.from(fileList).map(f => f.name).join(", ")}`;
  }
  fileName.hidden = false;
  submitBtn.disabled = false;
  statusEl.hidden = true;
}

fileInput.addEventListener("change", () => setFiles(fileInput.files));

["dragenter", "dragover"].forEach((evt) =>
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  })
);

["dragleave", "drop"].forEach((evt) =>
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
  })
);

dropzone.addEventListener("drop", (e) => setFiles(e.dataTransfer.files));

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024; // 10 MB

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const files = fileInput.files;
  if (!files || files.length === 0) return;

  let totalSize = 0;
  for (const f of files) totalSize += f.size;
  if (totalSize > MAX_UPLOAD_BYTES) {
    showStatus(
      `Dimensione totale (${(totalSize / 1024 / 1024).toFixed(1)} MB) supera il limite di 10 MB.`,
      "error"
    );
    return;
  }

  const data = new FormData();
  for (const file of files) {
    data.append("files", file);
  }

  submitBtn.disabled = true;
  showStatus("Caricamento in corso…", "loading");

  try {
    const res = await fetch("/upload", { method: "POST", body: data });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = Array.isArray(payload.detail)
        ? payload.detail.map(e => e.msg || JSON.stringify(e)).join("; ")
        : payload.detail || "Errore durante il caricamento";
      throw new Error(msg);
    }
    const names = payload.filenames || [payload.filename];
    const label = names.length === 1 ? `File "${names[0]}"` : `${names.length} file`;
    showStatus(`${label} caricati — ${payload.rows} appuntamenti importati.`, "success");
    setTimeout(() => {
      window.location.href = "/navigation";
    }, 2000);
  } catch (err) {
    showStatus(err.message, "error");
    submitBtn.disabled = false;
  }
});
