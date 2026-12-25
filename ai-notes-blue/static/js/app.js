"use strict";

const dateFormatter = new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
});

const state = {
    allowEditorClose: false,
    currentNote: null,
    dirty: false,
    loadingEditor: false,
    reopenEditorAfterDeleteCancel: false,
    searchTimer: null,
    selectMode: false,
    selectedIds: new Set(),
};

const elements = {
    clearNotesButton: document.querySelector("#clear-notes-button"),
    clearSearchButton: document.querySelector("#clear-search-button"),
    confirmDeleteButton: document.querySelector("#confirm-delete-button"),
    deleteError: document.querySelector("#delete-error"),
    deleteNoteButton: document.querySelector("#delete-note-button"),
    deleteNoteModal: document.querySelector("#delete-note-modal"),
    deleteNoteName: document.querySelector("#delete-note-name"),
    editorError: document.querySelector("#editor-error"),
    editorModeLabel: document.querySelector("#editor-mode-label"),
    editorStatus: document.querySelector("#editor-status"),
    editorTitle: document.querySelector("#note-editor-title"),
    emptyNewNoteButton: document.querySelector("#empty-new-note-button"),
    emptyState: document.querySelector("#empty-state"),
    feedbackRegion: document.querySelector("#feedback-region"),
    form: document.querySelector("#note-form"),
    format: document.querySelector("#note-format"),
    newNoteButton: document.querySelector("#new-note-button"),
    noResultsState: document.querySelector("#no-results-state"),
    noteContent: document.querySelector("#note-content"),
    safePreview: document.querySelector("#note-safe-preview"),
    safePreviewWrap: document.querySelector("#note-safe-preview-wrap"),
    noteCount: document.querySelector("#note-count"),
    noteEditorModal: document.querySelector("#note-editor-modal"),
    noteId: document.querySelector("#note-id"),
    notesGrid: document.querySelector("#notes-grid"),
    selectNotesButton: document.querySelector("#select-notes-button"),
    bulkBar: document.querySelector("#bulk-bar"),
    bulkCount: document.querySelector("#bulk-count"),
    bulkCancelButton: document.querySelector("#bulk-cancel-button"),
    bulkDeleteButton: document.querySelector("#bulk-delete-button"),
    saveNoteButton: document.querySelector("#save-note-button"),
    searchForm: document.querySelector("#notes-search-form"),
    searchInput: document.querySelector("#notes-search-input"),
    sharingInputs: [...document.querySelectorAll('#note-sharing input[name="access_roles"]')],
    writeInputs: [...document.querySelectorAll('#note-sharing-write input[name="write_roles"]')],
    sharingSummary: document.querySelector("#note-sharing-summary"),
    title: document.querySelector("#note-title"),
    titleCharacterCount: document.querySelector("#title-character-count"),
};

let editorModal;
let deleteModal;
const currentRole = elements.form.dataset.userRole;
const currentUserId = Number(elements.form.dataset.userId);
const allowedRoles = new Set(JSON.parse(elements.form.dataset.allowedRoles || "[]"));
const roleNames = {director: "Directors", supervisor: "Supervisors", employee: "Employees"};

function selectedSharingRoles() {
    return elements.sharingInputs.filter((input) => input.checked).map((input) => input.value);
}

function selectedWriteRoles() {
    return elements.writeInputs.filter((input) => input.checked).map((input) => input.value);
}

function refreshSharingControls(disabled = false) {
    const controls = Object.fromEntries(elements.sharingInputs.map((input) => [input.value, input]));
    const editable = !state.currentNote || state.currentNote.created_by_user_id === currentUserId;
    if (editable && currentRole === "director") {
        controls.director.checked = true;
        if (!controls.supervisor.checked) controls.employee.checked = false;
    } else if (editable && currentRole === "supervisor") {
        controls.director.checked = true;
        controls.supervisor.checked = true;
    } else if (editable && currentRole === "employee") {
        controls.employee.checked = true;
    }
    for (const input of elements.sharingInputs) {
        const fixed = (input.value === "director" && currentRole !== "employee")
            || (input.value === "supervisor" && currentRole === "supervisor");
        input.disabled = disabled || fixed || !allowedRoles.has(input.value)
            || (currentRole === "director" && input.value === "employee" && !controls.supervisor.checked);
    }
    for (const input of elements.writeInputs) {
        input.disabled = disabled || !editable || !allowedRoles.has(input.value);
    }
    const selected = selectedSharingRoles();
    elements.sharingSummary.textContent = selected.length === 3
        ? "The whole organization can view this note."
        : selected.length ? `Visible to: ${selected.map((role) => roleNames[role]).join(" + ")}.`
            : "Private note: only you can view it.";
}

function setSharingRoles(roles, writeRoles) {
    for (const input of elements.sharingInputs) input.checked = roles.includes(input.value);
    for (const input of elements.writeInputs) input.checked = (writeRoles || []).includes(input.value);
    refreshSharingControls();
}

function defaultSharingRoles() {
    const defaults = currentRole === "employee"
        ? ["director", "supervisor", "employee"] : ["director", "supervisor"];
    return defaults.filter((role) => allowedRoles.has(role));
}

function formatDate(value) {
    const parsedDate = new Date(value);
    return Number.isNaN(parsedDate.getTime())
        ? ""
        : dateFormatter.format(parsedDate);
}

function formatServerDates(root = document) {
    root.querySelectorAll("[data-local-date]").forEach((element) => {
        const value = element.getAttribute("datetime");
        if (value) {
            element.textContent = formatDate(value);
        }
    });
}

function setButtonBusy(button, busy) {
    button.disabled = busy;
    button.classList.toggle("is-loading", busy);
    button.setAttribute("aria-busy", String(busy));
}

function setEditorControlsDisabled(disabled) {
    elements.title.disabled = disabled;
    elements.noteContent.disabled = disabled;
    elements.format.disabled = disabled;
    elements.saveNoteButton.disabled = disabled;
    elements.deleteNoteButton.disabled = disabled;
    refreshSharingControls(disabled);
}

function setEditorStatus(message, variant = "ready") {
    const label = elements.editorStatus.querySelector("span:last-child");
    label.textContent = message;
    elements.editorStatus.dataset.state = variant;
}

function setDirty(dirty) {
    state.dirty = dirty;
    if (dirty) {
        setEditorStatus("Unsaved changes", "dirty");
    }
}

function hideError(element) {
    element.hidden = true;
    element.textContent = "";
}

function showError(element, message) {
    element.textContent = message;
    element.hidden = false;
}

function showFeedback(variant, title, message) {
    const alert = document.createElement("div");
    const dot = document.createElement("span");
    const body = document.createElement("div");
    const heading = document.createElement("strong");
    const detail = document.createElement("p");

    alert.className = `app-alert app-alert-${variant} transient-alert`;
    alert.setAttribute("role", variant === "danger" ? "alert" : "status");
    dot.className = "alert-dot";
    dot.setAttribute("aria-hidden", "true");
    heading.textContent = title;
    detail.textContent = message;
    body.append(heading, detail);
    alert.append(dot, body);
    elements.feedbackRegion.replaceChildren(alert);

    window.setTimeout(() => {
        if (alert.isConnected) {
            alert.remove();
        }
    }, 6000);
}

async function requestJson(url, options = {}) {
    let response;
    try {
        const csrf = document.cookie.split(";").map((part) => part.trim())
            .find((part) => part.startsWith("ai_notes_blue_csrf="))?.slice("ai_notes_blue_csrf=".length);
        response = await fetch(url, {
            ...options,
            headers: {
                Accept: "application/json",
                ...(options.body ? {"Content-Type": "application/json"} : {}),
                ...(options.method && options.method !== "GET" && csrf ? {"X-CSRF-Token": decodeURIComponent(csrf)} : {}),
                ...options.headers,
            },
        });
    } catch {
        throw new Error("The server is not responding. Check that the application is running.");
    }

    if (!response.ok) {
        throw new Error(await readErrorMessage(response));
    }

    return response.status === 204 ? null : response.json();
}

async function readErrorMessage(response) {
    const text = await response.text();
    try {
        const payload = JSON.parse(text);
        if (typeof payload.detail === "string") {
            return payload.detail;
        }
        if (Array.isArray(payload.detail) && payload.detail.length) {
            const issue = payload.detail[0];
            const field = Array.isArray(issue.loc) ? issue.loc[issue.loc.length - 1] : "";
            if (issue.type === "string_too_short") {
                return field === "title" ? "Title is required." : `${field || "Value"} is too short.`;
            }
            if (issue.type === "string_too_long") {
                return `${field || "Value"} is too long.`;
            }
            return field ? `${field}: ${issue.msg}` : String(issue.msg || "Invalid input.");
        }
    } catch {
        // Not JSON: fall back to the raw response body.
    }
    return text || "The request failed.";
}

function truncate(value, limit = 170) {
    const normalized = value.replace(/\s+/g, " ").trim();
    if (!normalized) {
        return "No content yet.";
    }
    return normalized.length > limit
        ? `${normalized.slice(0, limit - 1)}…`
        : normalized;
}

function createNoteCard(note) {
    const article = document.createElement("article");
    const selectLabel = document.createElement("label");
    const selectInput = document.createElement("input");
    const button = document.createElement("button");
    const topLine = document.createElement("span");
    const formatBadge = document.createElement("span");
    const idBadge = document.createElement("span");
    const time = document.createElement("time");
    const title = document.createElement("span");
    const content = document.createElement("span");
    const footer = document.createElement("span");
    const footerLabel = document.createElement("span");
    const arrow = document.createElement("span");

    article.className = "note-card";
    article.dataset.noteId = String(note.id);

    selectLabel.className = "note-select";
    selectLabel.setAttribute("aria-label", "Select note");
    selectInput.type = "checkbox";
    selectInput.className = "note-select-input";
    selectInput.dataset.noteId = String(note.id);
    selectLabel.append(selectInput);

    button.className = "note-card-open";
    button.type = "button";
    button.dataset.noteId = String(note.id);
    button.setAttribute("aria-label", `Open note ${note.title}`);

    topLine.className = "note-card-topline";
    formatBadge.className = "format-badge";
    formatBadge.textContent = note.content_format === "html" ? "HTML" : "Text";
    idBadge.className = "note-id-badge";
    idBadge.textContent = "#" + note.id;
    time.dateTime = note.updated_at;
    time.textContent = formatDate(note.updated_at);
    topLine.append(idBadge, formatBadge, time);

    title.className = "note-card-title";
    title.textContent = note.title;
    content.className = "note-card-content";
    content.textContent = truncate(note.content);

    footer.className = "note-card-footer";
    footerLabel.textContent = "Open and edit";
    arrow.className = "note-card-arrow";
    arrow.setAttribute("aria-hidden", "true");
    arrow.textContent = "→";
    footer.append(footerLabel, arrow);

    button.append(topLine, title, content, footer);
    article.append(selectLabel, button);
    return article;
}

function renderNotes(notes) {
    const query = elements.searchInput.value.trim();
    const fragment = document.createDocumentFragment();
    notes.forEach((note) => fragment.append(createNoteCard(note)));
    elements.notesGrid.replaceChildren(fragment);

    elements.notesGrid.hidden = notes.length === 0;
    elements.emptyState.hidden = notes.length > 0 || Boolean(query);
    elements.noResultsState.hidden = notes.length > 0 || !query;
    elements.noteCount.textContent = query
        ? `${notes.length} result${notes.length === 1 ? "" : "s"}`
        : `${notes.length} note${notes.length === 1 ? "" : "s"}`;
    elements.selectNotesButton.hidden = notes.length === 0;
    elements.clearNotesButton.hidden = notes.length === 0;
    applySelectionToGrid();
}

function applySelectionToGrid() {
    elements.notesGrid.classList.toggle("select-mode", state.selectMode);
    elements.notesGrid.querySelectorAll(".note-card").forEach((card) => {
        const noteId = card.dataset.noteId;
        const input = card.querySelector(".note-select-input");
        if (input) {
            input.checked = state.selectedIds.has(noteId);
        }
        card.classList.toggle("is-selected", state.selectedIds.has(noteId));
    });
    updateBulkBar();
}

function updateBulkBar() {
    const count = state.selectedIds.size;
    elements.bulkBar.hidden = !state.selectMode;
    elements.bulkCount.textContent = `${count} note${count === 1 ? "" : "s"} selected`;
    elements.bulkDeleteButton.disabled = count === 0;
}

function enterSelectMode() {
    state.selectMode = true;
    state.selectedIds.clear();
    elements.selectNotesButton.textContent = "Done selecting";
    elements.bulkCancelButton.hidden = false;
    applySelectionToGrid();
}

function exitSelectMode() {
    state.selectMode = false;
    state.selectedIds.clear();
    elements.selectNotesButton.textContent = "Select notes";
    applySelectionToGrid();
}

function toggleNoteSelection(noteId) {
    if (state.selectedIds.has(noteId)) {
        state.selectedIds.delete(noteId);
    } else {
        state.selectedIds.add(noteId);
    }
    applySelectionToGrid();
}

async function deleteSelectedNotes() {
    const ids = [...state.selectedIds];
    if (!ids.length) {
        return;
    }
    if (!window.confirm(`Permanently delete ${ids.length} note${ids.length === 1 ? "" : "s"}?`)) {
        return;
    }
    setButtonBusy(elements.bulkDeleteButton, true);
    let deleted = 0;
    const failures = [];
    for (const noteId of ids) {
        try {
            await requestJson(`/api/notes/${noteId}`, {method: "DELETE"});
            deleted += 1;
        } catch (error) {
            failures.push(`#${noteId}: ${error.message}`);
        }
    }
    setButtonBusy(elements.bulkDeleteButton, false);
    exitSelectMode();
    await refreshNotes();
    if (failures.length) {
        showFeedback("danger", "Bulk delete finished with errors",
            `${deleted} deleted, ${failures.length} failed. ${failures[0]}`);
    } else {
        showFeedback("success", "Notes deleted",
            `${deleted} note${deleted === 1 ? "" : "s"} permanently deleted.`);
    }
}

async function clearAllNotes() {
    if (!window.confirm(
        "Permanently delete every note you are allowed to delete? This cannot be undone."
    )) {
        return;
    }
    setButtonBusy(elements.clearNotesButton, true);
    let deleted = 0;
    let skipped = 0;
    try {
        // Deleting shrinks the list, so keep draining it until it is empty.
        // Notes the user cannot write are skipped (Blue returns 403) and stop
        // the loop once no further progress is possible.
        for (;;) {
            const notes = await requestJson("/api/notes?limit=100");
            if (!Array.isArray(notes) || notes.length === 0) {
                break;
            }
            let progressed = false;
            for (const note of notes) {
                try {
                    await requestJson(`/api/notes/${note.id}`, {method: "DELETE"});
                    deleted += 1;
                    progressed = true;
                } catch (error) {
                    skipped += 1;
                }
            }
            if (!progressed) {
                break;
            }
        }
    } catch (error) {
        showFeedback("danger", "Could not clear notes", error.message);
        return;
    } finally {
        setButtonBusy(elements.clearNotesButton, false);
    }
    exitSelectMode();
    await refreshNotes();
    if (skipped) {
        showFeedback("danger", "Notes cleared with skips",
            `${deleted} deleted, ${skipped} kept because you lack write permission.`);
    } else {
        showFeedback("success", "All notes cleared",
            `${deleted} note${deleted === 1 ? "" : "s"} permanently deleted.`);
    }
}

async function refreshNotes() {
    const query = elements.searchInput.value.trim();
    const parameters = new URLSearchParams({limit: "100"});
    if (query) {
        parameters.set("q", query);
    }

    elements.searchForm.setAttribute("aria-busy", "true");
    elements.clearSearchButton.hidden = !query;
    try {
        const notes = await requestJson(`/api/notes?${parameters.toString()}`);
        renderNotes(notes);
    } catch (error) {
        showFeedback("danger", "List not refreshed", error.message);
    } finally {
        elements.searchForm.removeAttribute("aria-busy");
    }
}

function updateTitleCount() {
    elements.titleCharacterCount.textContent = String(elements.title.value.length);
}

function resetEditor() {
    elements.form.reset();
    elements.safePreviewWrap.hidden = true;
    elements.safePreview.removeAttribute("srcdoc");
    setSharingRoles(defaultSharingRoles());
    elements.form.classList.remove("was-validated");
    elements.noteId.value = "";
    elements.deleteNoteButton.hidden = true;
    elements.editorModeLabel.textContent = "New note";
    elements.editorTitle.textContent = "Create a note";
    hideError(elements.editorError);
    updateTitleCount();
    setEditorControlsDisabled(false);
    setDirty(false);
    setEditorStatus("Ready to write", "ready");
}

function openNewNote() {
    state.currentNote = null;
    resetEditor();
    editorModal.show();
}

async function openExistingNote(noteId) {
    state.currentNote = null;
    resetEditor();
    state.loadingEditor = true;
    elements.editorModeLabel.textContent = "Loading";
    elements.editorTitle.textContent = "Opening note…";
    setEditorStatus("Loading content…", "loading");
    setEditorControlsDisabled(true);
    editorModal.show();

    try {
        const note = await requestJson(`/api/notes/${noteId}`);
        state.currentNote = note;
        elements.noteId.value = String(note.id);
        elements.title.value = note.title;
        elements.noteContent.value = note.content;
        elements.format.value = note.content_format;
        if (note.content_format === "html" && typeof note.rendered_html === "string") {
            elements.safePreview.srcdoc = note.rendered_html;
            elements.safePreviewWrap.hidden = false;
        }
        setSharingRoles(note.access_roles || [], note.write_roles || []);
        elements.deleteNoteButton.hidden = false;
        elements.editorModeLabel.textContent = "Editor";
        elements.editorTitle.textContent = "Update the note";
        updateTitleCount();
        setEditorControlsDisabled(false);
        if (note.created_by_user_id !== currentUserId) {
            setEditorControlsDisabled(true);
            elements.deleteNoteButton.hidden = true;
            elements.editorTitle.textContent = "View note";
        }
        setDirty(false);
        setEditorStatus(note.created_by_user_id !== currentUserId
            ? "Shared note · read-only"
            : `Saved on ${formatDate(note.updated_at)}`, "saved");
    } catch (error) {
        showError(elements.editorError, error.message);
        elements.editorTitle.textContent = "Note unavailable";
        setEditorStatus("Load failed", "error");
        await refreshNotes();
    } finally {
        state.loadingEditor = false;
    }
}

async function saveNote(event) {
    event.preventDefault();
    hideError(elements.editorError);
    const title = elements.title.value.trim();
    if (!title) {
        showError(elements.editorError, "Title is required.");
        setEditorStatus("Missing title", "dirty");
        elements.title.focus();
        return;
    }
    const isUpdate = Boolean(state.currentNote);
    const payload = {
        title,
        content: elements.noteContent.value,
        content_format: elements.format.value,
        access_roles: selectedSharingRoles(),
        write_roles: selectedWriteRoles(),
    };

    setButtonBusy(elements.saveNoteButton, true);
    setEditorStatus("Enregistrement en cours…", "loading");
    try {
        const note = await requestJson(
            isUpdate ? `/api/notes/${state.currentNote.id}` : "/api/notes",
            {
                method: isUpdate ? "PUT" : "POST",
                body: JSON.stringify(payload),
            }
        );
        state.currentNote = note;
        elements.noteId.value = String(note.id);
        elements.deleteNoteButton.hidden = false;
        elements.editorModeLabel.textContent = "Editor";
        elements.editorTitle.textContent = "Update the note";
        setDirty(false);
        setEditorStatus(`Saved on ${formatDate(note.updated_at)}`, "saved");
        await refreshNotes();
        showFeedback(
            "success",
            isUpdate ? "Note updated" : "Note created",
            "Your changes are stored in PostgreSQL."
        );
    } catch (error) {
        showError(elements.editorError, error.message);
        setEditorStatus("Save failed", "error");
    } finally {
        setButtonBusy(elements.saveNoteButton, false);
    }
}

function requestDelete() {
    if (!state.currentNote) {
        return;
    }

    elements.deleteNoteName.textContent = state.currentNote.title;
    hideError(elements.deleteError);
    state.reopenEditorAfterDeleteCancel = true;
    state.allowEditorClose = true;
    elements.noteEditorModal.addEventListener(
        "hidden.bs.modal",
        () => {
            state.allowEditorClose = false;
            deleteModal.show();
        },
        {once: true}
    );
    editorModal.hide();
}

async function confirmDelete() {
    if (!state.currentNote) {
        return;
    }

    hideError(elements.deleteError);
    setButtonBusy(elements.confirmDeleteButton, true);
    try {
        await requestJson(`/api/notes/${state.currentNote.id}`, {method: "DELETE"});
        const deletedTitle = state.currentNote.title;
        state.currentNote = null;
        state.dirty = false;
        state.reopenEditorAfterDeleteCancel = false;
        deleteModal.hide();
        await refreshNotes();
        showFeedback(
            "success",
            "Note deleted",
            `“${deletedTitle}” has been permanently deleted.`
        );
    } catch (error) {
        showError(elements.deleteError, error.message);
    } finally {
        setButtonBusy(elements.confirmDeleteButton, false);
    }
}

function initializeEditor() {
    if (!window.bootstrap) {
        showFeedback(
            "danger",
            "Editor unavailable",
            "Interface components could not be loaded. Refresh the page."
        );
        return;
    }

    editorModal = new window.bootstrap.Modal(elements.noteEditorModal, {
        backdrop: "static",
        keyboard: true,
    });
    deleteModal = new window.bootstrap.Modal(elements.deleteNoteModal, {
        backdrop: "static",
        keyboard: true,
    });

    elements.newNoteButton?.addEventListener("click", openNewNote);
    elements.emptyNewNoteButton?.addEventListener("click", openNewNote);
    elements.form.addEventListener("submit", saveNote);
    elements.deleteNoteButton.addEventListener("click", requestDelete);
    elements.confirmDeleteButton.addEventListener("click", confirmDelete);
    for (const input of elements.sharingInputs) {
        input.addEventListener("change", () => {
            if (currentRole === "director" && input.value === "employee" && input.checked) {
                elements.sharingInputs.find((item) => item.value === "supervisor").checked = true;
            }
            refreshSharingControls();
            setDirty(true);
        });
    }

    elements.notesGrid.addEventListener("click", (event) => {
        const button = event.target.closest(".note-card-open");
        if (button) {
            if (state.selectMode) {
                event.preventDefault();
                toggleNoteSelection(button.dataset.noteId);
                return;
            }
            openExistingNote(button.dataset.noteId);
        }
    });

    elements.notesGrid.addEventListener("change", (event) => {
        const input = event.target.closest(".note-select-input");
        if (input) {
            if (input.checked) {
                state.selectedIds.add(input.dataset.noteId);
            } else {
                state.selectedIds.delete(input.dataset.noteId);
            }
            const card = input.closest(".note-card");
            card?.classList.toggle("is-selected", input.checked);
            updateBulkBar();
        }
    });

    elements.selectNotesButton?.addEventListener("click", () => {
        if (state.selectMode) {
            exitSelectMode();
        } else {
            enterSelectMode();
        }
    });
    elements.bulkCancelButton?.addEventListener("click", exitSelectMode);
    elements.bulkDeleteButton?.addEventListener("click", deleteSelectedNotes);
    elements.clearNotesButton?.addEventListener("click", clearAllNotes);
    elements.selectNotesButton.hidden = !elements.notesGrid.querySelector(".note-card");
    elements.clearNotesButton.hidden = !elements.notesGrid.querySelector(".note-card");

    [elements.title, elements.noteContent, elements.format].forEach((field) => {
        field.addEventListener("input", () => {
            if (!state.loadingEditor) {
                setDirty(true);
            }
        });
    });
    elements.title.addEventListener("input", () => {
        elements.title.setCustomValidity("");
        updateTitleCount();
    });

    elements.noteEditorModal.addEventListener("hide.bs.modal", (event) => {
        if (
            state.dirty
            && !state.allowEditorClose
            && !window.confirm("Fermer sans enregistrer vos modifications ?")
        ) {
            event.preventDefault();
        }
    });
    elements.noteEditorModal.addEventListener("shown.bs.modal", () => {
        if (!state.loadingEditor) {
            elements.title.focus();
        }
    });
    elements.deleteNoteModal.addEventListener("hidden.bs.modal", () => {
        if (state.reopenEditorAfterDeleteCancel && state.currentNote) {
            state.reopenEditorAfterDeleteCancel = false;
            editorModal.show();
        }
    });

    window.addEventListener("beforeunload", (event) => {
        if (state.dirty) {
            event.preventDefault();
        }
    });
}

elements.searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    window.clearTimeout(state.searchTimer);
    refreshNotes();
});

elements.searchInput.addEventListener("input", () => {
    elements.clearSearchButton.hidden = !elements.searchInput.value;
    window.clearTimeout(state.searchTimer);
    state.searchTimer = window.setTimeout(refreshNotes, 250);
});

elements.clearSearchButton.addEventListener("click", () => {
    elements.searchInput.value = "";
    elements.clearSearchButton.hidden = true;
    elements.searchInput.focus();
    refreshNotes();
});

formatServerDates();
initializeEditor();
