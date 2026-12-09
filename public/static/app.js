import { updateResult } from "./reader.js";

const form = document.querySelector("#notes-form");
const notes = document.querySelector("#notes");
const file = document.querySelector("#file");
const dropZone = document.querySelector("#drop-zone");
const selectedFile = document.querySelector("#selected-file");
const filename = document.querySelector("#filename");
const removeFile = document.querySelector("#remove-file");
const count = document.querySelector("#note-count");
const button = document.querySelector("#summarize-button");
const submitLabel = document.querySelector("#submit-label");
const cancel = document.querySelector("#cancel-summary");
const retry = document.querySelector("#retry-summary");
const retryActions = document.querySelector("#retry-actions");
const retryNote = document.querySelector("#retry-note");
const startOver = document.querySelector("#start-over");
const remember = document.querySelector("#remember-notes");
const draftOption = document.querySelector("#draft-option");
const feedback = document.querySelector("#form-feedback");
const panel = document.querySelector("#result-panel");
const copy = document.querySelector("#copy-summary");
const status = document.querySelector("#app-status");
const token = form.querySelector('[name="csrf_token"]');
const fileLimit = Number(form.dataset.maxBytes);
const textLimit = Number(form.dataset.maxChars);
const draftKey = "quickread.draft";
let activeRequest = null;

function showError(message) {
    const error = document.createElement("p");
    error.className = "error";
    error.setAttribute("role", "alert");
    error.tabIndex = -1;
    error.textContent = message;
    feedback.replaceChildren(error);
    error.focus();
}

function updateCount() {
    const length = Array.from(notes.value.trim()).length;
    count.textContent = length.toLocaleString() + " / " + textLimit.toLocaleString();
    count.classList.toggle("over-limit", length > textLimit && !file.files.length);
    return length;
}

function updateFile() {
    const chosen = file.files[0];
    selectedFile.hidden = !chosen;
    filename.textContent = chosen?.name ?? "";
    updateCount();
}

function showRetry(message = null) {
    retryActions.hidden = message === null;
    retryNote.textContent = message ?? "";
}

function setLoading(loading) {
    const restoreFocus = document.activeElement === cancel;
    button.disabled = loading;
    cancel.hidden = !loading;
    submitLabel.textContent = loading ? "Summarizing…" : "Summarize notes";
    panel.setAttribute("aria-busy", String(loading));
    if (!loading && restoreFocus) button.focus();
}

function stopRequest() {
    if (!activeRequest) return;
    const request = activeRequest;
    activeRequest = null;
    request.abort();
    setLoading(false);
}

function checkFile(chosen) {
    if (!chosen) return "";
    if (!/\.(pdf|txt)$/i.test(chosen.name)) return "Choose a TXT or PDF file.";
    if (chosen.size > fileLimit) {
        return "This file exceeds " + form.dataset.uploadLabel + ". Choose a smaller file.";
    }
    return "";
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (activeRequest) return;

    const chosen = file.files[0];
    const fileError = checkFile(chosen);
    const length = updateCount();
    const moveFocus = document.activeElement === button || document.activeElement === retry;
    showRetry();
    if (fileError) {
        showError(fileError);
        return;
    }
    if (!chosen && (!length || length > textLimit)) {
        showError(length
            ? "Your notes exceed " + textLimit.toLocaleString() + " characters. Split them into smaller parts."
            : "Paste some notes or choose a file to summarize.");
        return;
    }

    feedback.replaceChildren();
    const data = new FormData(form);
    const request = new AbortController();
    activeRequest = request;
    setLoading(true);
    if (moveFocus) cancel.focus();
    status.textContent = "Summarizing your notes.";

    try {
        const response = await fetch(form.action, { method: "POST", body: data, signal: request.signal });
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        if (activeRequest !== request) return;
        const incomingResult = page.querySelector("#summary-result");
        const incomingError = page.querySelector("#form-feedback .error");
        const incomingToken = page.querySelector('[name="csrf_token"]');
        if (incomingToken) token.value = incomingToken.value;

        if (incomingError) {
            if (incomingResult) updateResult(incomingResult);
            if (response.status === 429 || response.status >= 500) showRetry("Your input is still here.");
            status.textContent = "";
            showError(incomingError.textContent);
        } else if (response.ok && incomingResult?.querySelector("#summary-text")) {
            updateResult(incomingResult, chosen);
            status.textContent = "Your summary is ready.";
            panel.setAttribute("aria-busy", "false");
            if (document.activeElement === cancel || document.activeElement === document.body) copy.focus();
        } else {
            throw new Error("Unexpected summary response");
        }
    } catch {
        if (activeRequest !== request) return;
        status.textContent = "";
        showRetry("Your input is still here.");
        showError("The summary couldn’t be loaded. Check your connection and try again.");
    } finally {
        if (activeRequest === request) {
            activeRequest = null;
            setLoading(false);
        }
    }
});

cancel.addEventListener("click", () => {
    stopRequest();
    showRetry("Request canceled.");
    status.textContent = "Request canceled. Your input is still here.";
    retry.focus();
});
retry.addEventListener("click", () => form.requestSubmit());

function saveDraft() {
    try {
        if (remember.checked) localStorage.setItem(draftKey, notes.value);
        else localStorage.removeItem(draftKey);
    } catch {
        remember.checked = false;
        status.textContent = "This browser couldn’t save your draft.";
    }
}

try {
    const saved = localStorage.getItem(draftKey);
    if (saved !== null) {
        remember.checked = true;
        if (!notes.value) notes.value = saved;
    }
    draftOption.hidden = false;
} catch {
    // Draft controls are unavailable when browser storage is blocked.
}

remember.addEventListener("change", saveDraft);
notes.addEventListener("input", () => {
    updateCount();
    if (remember.checked) saveDraft();
});

file.addEventListener("change", () => {
    updateFile();
    feedback.replaceChildren();
    const error = checkFile(file.files[0]);
    if (error) showError(error);
});
removeFile.addEventListener("click", () => {
    file.value = "";
    feedback.replaceChildren();
    updateFile();
    file.focus();
});

function filesDragged(event) {
    return event.dataTransfer.types.includes("Files");
}
dropZone.addEventListener("dragover", (event) => {
    if (!filesDragged(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    dropZone.classList.add("drag-active");
});
dropZone.addEventListener("dragleave", (event) => {
    if (!dropZone.contains(event.relatedTarget)) dropZone.classList.remove("drag-active");
});
dropZone.addEventListener("drop", (event) => {
    dropZone.classList.remove("drag-active");
    if (!filesDragged(event)) return;
    event.preventDefault();
    const dropped = event.dataTransfer.files;
    if (dropped.length !== 1) {
        showError("Drop one TXT or PDF file at a time.");
        return;
    }
    const error = checkFile(dropped[0]);
    if (error) {
        showError(error);
        return;
    }
    file.files = dropped;
    file.dispatchEvent(new Event("change"));
    file.focus();
});
window.addEventListener("dragover", (event) => {
    if (filesDragged(event)) event.preventDefault();
});
window.addEventListener("drop", (event) => {
    if (filesDragged(event)) event.preventDefault();
    dropZone.classList.remove("drag-active");
});

startOver.addEventListener("click", () => {
    stopRequest();
    notes.value = "";
    file.value = "";
    document.querySelector("#summary-length").value = "standard";
    document.querySelector("#summary-format").value = "bullets";
    document.querySelector("#include-diagrams").checked = false;
    feedback.replaceChildren();
    showRetry();
    updateFile();
    updateResult(null);
    if (remember.checked) saveDraft();
    status.textContent = "Notes, attachment, and summary cleared.";
    notes.focus();
});

form.classList.add("enhanced");
document.querySelector("#upload-label").textContent = "Choose or drop a file";
count.hidden = startOver.hidden = false;
updateFile();
