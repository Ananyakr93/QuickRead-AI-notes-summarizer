import { mountDiagrams } from "./diagrams.js";

// Reading preferences and actions for a rendered summary.
const root = document.documentElement;
const readingSettings = document.querySelector("#reading-settings");
const workspace = document.querySelector("#workspace");
const notesPanel = document.querySelector("#notes-panel");
const focus = document.querySelector("#focus-mode");
const tools = document.querySelector("#result-tools");
const result = document.querySelector("#summary-result");
const copy = document.querySelector("#copy-summary");
const downloads = document.querySelector("#download-options");
const search = document.querySelector("#find-summary");
const previous = document.querySelector("#find-previous");
const next = document.querySelector("#find-next");
const matchCount = document.querySelector("#match-count");
const status = document.querySelector("#app-status");
const emptyState = document.querySelector("#empty-summary");
let sourceUrl;
let copyTimer;
let matches = [];
let matchIndex = -1;

function setReadingPreference(id, setting, value) {
    const button = document.querySelector(id);
    const key = "quickread." + setting;

    function apply(enabled) {
        if (enabled) root.dataset[setting] = value;
        else delete root.dataset[setting];
        button.setAttribute("aria-pressed", String(enabled));
    }

    try {
        apply(localStorage.getItem(key) === value);
    } catch {
        apply(false);
    }

    button.addEventListener("click", () => {
        const enabled = root.dataset[setting] !== value;
        apply(enabled);
        try {
            if (enabled) localStorage.setItem(key, value);
            else localStorage.removeItem(key);
        } catch {
            // The setting still works for the current page.
        }
    });
}

function setFocusMode(enabled) {
    workspace.classList.toggle("focus-mode", enabled);
    notesPanel.hidden = enabled;
    focus.setAttribute("aria-pressed", String(enabled));
    focus.textContent = enabled ? "Exit focus mode" : "Focus mode";
}

function findTextNodes(element) {
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    return nodes;
}

function showMatch(index, scroll = true) {
    matches[matchIndex]?.removeAttribute("aria-current");
    matchIndex = index;
    const current = matches[index];
    if (current) {
        current.setAttribute("aria-current", "true");
        if (scroll) current.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    matchCount.textContent = current ? (index + 1) + " of " + matches.length
        : search.value.trim() ? "No matches" : "";
    previous.disabled = next.disabled = matches.length < 2;
}

function findMatches() {
    const summary = result.querySelector("#summary-text");
    if (!summary) return;

    for (const match of matches) match.replaceWith(match.textContent);
    summary.normalize();
    matches = [];
    matchIndex = -1;
    const query = search.value.trim();
    if (query) {
        const pattern = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
        for (const node of findTextNodes(summary)) {
            const text = node.textContent;
            const output = document.createDocumentFragment();
            let offset = 0;
            for (const match of text.matchAll(pattern)) {
                const mark = document.createElement("mark");
                mark.textContent = match[0];
                output.append(text.slice(offset, match.index), mark);
                matches.push(mark);
                offset = match.index + match[0].length;
            }
            if (offset) {
                output.append(text.slice(offset));
                node.replaceWith(output);
            }
        }
    }
    showMatch(matches.length ? 0 : -1, false);
    if (matches.length) {
        matches[0].scrollIntoView({ block: "nearest", inline: "nearest" });
    }
}

function linkReferences(summary, sourceFile) {
    const validPages = new Set(summary.dataset.pages.split(",").filter(Boolean));
    if (!sourceFile || !validPages.size) return;
    sourceUrl = URL.createObjectURL(sourceFile.slice(0, sourceFile.size, "application/pdf"));

    for (const node of findTextNodes(summary)) {
        const text = node.textContent;
        const fragment = document.createDocumentFragment();
        let offset = 0;
        for (const match of text.matchAll(/\[p\. (\d+)\]/g)) {
            if (!validPages.has(match[1])) continue;
            const link = document.createElement("a");
            link.href = sourceUrl + "#page=" + match[1];
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.className = "page-reference";
            link.textContent = match[0];
            link.setAttribute("aria-label", "Open original PDF at page " + match[1]);
            fragment.append(text.slice(offset, match.index), link);
            offset = match.index + match[0].length;
        }
        if (offset) {
            fragment.append(text.slice(offset));
            node.replaceWith(fragment);
        }
    }
}

export function updateResult(incoming, sourceFile) {
    clearTimeout(copyTimer);
    if (sourceUrl) URL.revokeObjectURL(sourceUrl);
    sourceUrl = null;

    if (incoming) result.replaceChildren(...incoming.childNodes);
    else if (incoming === null) result.replaceChildren(emptyState.content.cloneNode(true));
    mountDiagrams(result);
    const summary = result.querySelector("#summary-text");
    if (summary) linkReferences(summary, sourceFile);

    copy.textContent = "Copy summary text";
    search.value = "";
    matches = [];
    matchIndex = -1;
    showMatch(-1);
    downloads.open = false;
    tools.hidden = focus.hidden = !summary;
    if (!summary) setFocusMode(false);
}

function summaryText() {
    return result.querySelector("#summary-text").innerText.trim();
}

function downloadSummary(extension, type, contents) {
    const url = URL.createObjectURL(new Blob([contents + "\n"], { type: type + ";charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "quickread-summary." + extension;
    document.body.append(link);
    link.click();
    link.remove();
    downloads.open = false;
    downloads.querySelector("summary").focus();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

setReadingPreference("#large-text", "textSize", "large");
setReadingPreference("#dark-mode", "theme", "dark");
readingSettings.hidden = false;
focus.addEventListener("click", () => setFocusMode(notesPanel.hidden ? false : true));
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && notesPanel.hidden && !downloads.open && event.target !== search) {
        setFocusMode(false);
        focus.focus();
    }
});

search.addEventListener("input", findMatches);
search.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && matches.length) {
        event.preventDefault();
        const step = event.shiftKey ? -1 : 1;
        showMatch((matchIndex + step + matches.length) % matches.length);
    }
});
previous.addEventListener("click", () => showMatch((matchIndex - 1 + matches.length) % matches.length));
next.addEventListener("click", () => showMatch((matchIndex + 1) % matches.length));

copy.addEventListener("click", async () => {
    const summary = result.querySelector("#summary-text");
    clearTimeout(copyTimer);
    try {
        await navigator.clipboard.writeText(summaryText());
        if (!summary.isConnected) return;
        copy.textContent = "Copied";
        status.textContent = "Summary text copied.";
    } catch {
        if (!summary.isConnected) return;
        const range = document.createRange();
        range.selectNodeContents(summary);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = "Text selected";
        status.textContent = "Summary selected. Use your device’s copy command.";
    }
    copyTimer = setTimeout(() => {
        copy.textContent = "Copy summary text";
    }, 2200);
});

document.querySelector("#download-txt").addEventListener("click", () => {
    downloadSummary("txt", "text/plain", summaryText());
});
document.querySelector("#download-md").addEventListener("click", () => {
    downloadSummary("md", "text/markdown", result.querySelector("#summary-markdown").content.textContent);
});

updateResult();
