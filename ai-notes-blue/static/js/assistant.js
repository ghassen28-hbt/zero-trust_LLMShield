"use strict";

const assistantElements = {
    actionFeedback: document.querySelector("#assistant-action-feedback"),
    actionCancel: document.querySelector("#cancel-note-action"),
    actionConfirm: document.querySelector("#confirm-note-action"),
    actionDescription: document.querySelector("#assistant-note-action-description"),
    actionLabel: document.querySelector("#assistant-note-action-label"),
    actionPanel: document.querySelector("#assistant-note-action"),
    actionPreview: document.querySelector("#assistant-note-action-preview"),
    actionTitle: document.querySelector("#assistant-note-action-title"),
    archiveButton: document.querySelector("#archive-output-button"),
    archiveStatus: document.querySelector("#result-archive-status"),
    chatTranscript: document.querySelector("#chat-transcript"),
    chatUserMessage: document.querySelector("#chat-user-message"),
    chatUserText: document.querySelector("#chat-user-text"),
    clearTranscript: document.querySelector("#clear-transcript-button"),
    copyButton: document.querySelector("#copy-output-button"),
    createNoteButton: document.querySelector("#create-note-from-output-button"),
    createSearchButton: document.querySelector("#create-search-from-output-button"),
    createdAt: document.querySelector("#result-created-at"),
    draftContent: document.querySelector("#ai-note-content"),
    draftError: document.querySelector("#ai-note-draft-error"),
    draftForm: document.querySelector("#ai-note-draft-form"),
    draftFormat: document.querySelector("#ai-note-format"),
    draftModal: document.querySelector("#ai-note-draft-modal"),
    draftMode: document.querySelector("#ai-note-draft-mode"),
    draftOrigin: document.querySelector("#ai-note-draft-origin"),
    draftSaveButton: document.querySelector("#save-ai-note-draft-button"),
    draftTarget: document.querySelector("#ai-note-target"),
    draftTargetField: document.querySelector("#ai-note-target-field"),
    draftTitle: document.querySelector("#ai-note-title"),
    draftTitleCount: document.querySelector("#ai-note-title-count"),
    draftTitleField: document.querySelector("#ai-note-title-field"),
    draftTitleHeading: document.querySelector("#ai-note-draft-title"),
    duration: document.querySelector("#result-duration"),
    error: document.querySelector("#response-error"),
    errorMessage: document.querySelector("#response-error-message"),
    form: document.querySelector("#assistant-form"),
    generateButton: document.querySelector("#generate-button"),
    generatedOutput: document.querySelector("#generated-output"),
    historyCount: document.querySelector("#history-count"),
    historyEmpty: document.querySelector("#history-empty"),
    historyError: document.querySelector("#history-error"),
    historyList: document.querySelector("#history-list"),
    noteResults: document.querySelector("#assistant-note-results"),
    noteResultsList: document.querySelector("#assistant-note-results-list"),
    noteResultsTitle: document.querySelector("#assistant-note-results-title"),
    historyRefresh: document.querySelector("#history-refresh-button"),
    idle: document.querySelector("#response-idle"),
    insertNoteButton: document.querySelector("#insert-output-into-note-button"),
    linkPreviews: document.querySelector("#assistant-link-previews"),
    loading: document.querySelector("#response-loading"),
    loadingDetail: document.querySelector("#loading-detail"),
    loadingTitle: document.querySelector("#loading-title"),
    modelSelect: document.querySelector("#assistant-model"),
    promptOptions: document.querySelector(".composer-options"),
    prompt: document.querySelector("#assistant-prompt"),
    promptCount: document.querySelector("#prompt-character-count"),
    promptSuggestions: document.querySelector(".prompt-suggestions"),
    responseRegion: document.querySelector("#assistant-response"),
    result: document.querySelector("#response-result"),
    retryButton: document.querySelector("#retry-generation-button"),
    stateLabel: document.querySelector("#response-state-label"),
};

const assistantState = {
    activeConversationId: null,
    conversations: [],
    currentExchange: null,
    currentOutput: null,
    draftMode: "create",
    history: [],
    lastPayload: null,
    outputText: "",
    pendingNoteAction: null,
    targetNotes: [],
};

const CURRENT_USER_ID = document.querySelector(".assistant-page")?.dataset.userId || "anon";
const CONVERSATIONS_KEY = `ai_notes_blue_conversations_${CURRENT_USER_ID}`;
const LEGACY_CONVERSATION_KEY = `ai_notes_blue_assistant_conversation_${CURRENT_USER_ID}`;
const CONVERSATIONS_LIMIT = 30;
const CONVERSATION_ENTRIES_LIMIT = 100;

let noteDraftModal;

const responseDateFormatter = new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
});

function newConversationId() {
    return crypto.randomUUID?.() ?? `c-${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
}

function isConversationEntry(entry) {
    return entry
        && typeof entry.prompt === "string"
        && typeof entry.outputText === "string";
}

function migrateLegacyConversation() {
    // Upgrade the earlier single-transcript format into one conversation.
    try {
        const raw = window.localStorage.getItem(LEGACY_CONVERSATION_KEY);
        if (!raw) {
            return null;
        }
        const legacy = JSON.parse(raw);
        const valid = Array.isArray(legacy?.entries)
            ? legacy.entries.filter(isConversationEntry)
            : [];
        if (!valid.length && !isConversationEntry(legacy?.current)) {
            window.localStorage.removeItem(LEGACY_CONVERSATION_KEY);
            return null;
        }
        return {
            id: newConversationId(),
            entries: valid.slice(-CONVERSATION_ENTRIES_LIMIT),
            pending: isConversationEntry(legacy?.current) ? legacy.current : null,
        };
    } catch {
        return null;
    }
}

function storedConversations() {
    try {
        const parsed = JSON.parse(window.localStorage.getItem(CONVERSATIONS_KEY) ?? "null");
        if (!parsed || typeof parsed !== "object" || !Array.isArray(parsed.conversations)) {
            return {conversations: [], activeId: null};
        }
        const conversations = parsed.conversations
            .filter((conversation) => conversation && typeof conversation === "object")
            .map((conversation) => ({
                id: typeof conversation.id === "string" ? conversation.id : newConversationId(),
                entries: Array.isArray(conversation.entries)
                    ? conversation.entries.filter(isConversationEntry).slice(-CONVERSATION_ENTRIES_LIMIT)
                    : [],
                pending: isConversationEntry(conversation.pending) ? conversation.pending : null,
            }))
            .slice(0, CONVERSATIONS_LIMIT);
        const activeId = typeof parsed.activeId === "string"
            && conversations.some((conversation) => conversation.id === parsed.activeId)
            ? parsed.activeId
            : null;
        return {conversations, activeId};
    } catch {
        return {conversations: [], activeId: null};
    }
}

function persistConversations() {
    try {
        window.localStorage.setItem(CONVERSATIONS_KEY, JSON.stringify({
            conversations: assistantState.conversations.slice(0, CONVERSATIONS_LIMIT),
            activeId: assistantState.activeConversationId,
        }));
    } catch {
        // Storage unavailable or full: conversations stay in memory for this session.
    }
}

function activeConversation() {
    let conversation = assistantState.conversations
        .find((item) => item.id === assistantState.activeConversationId);
    if (!conversation) {
        conversation = {id: newConversationId(), entries: [], pending: null};
        assistantState.conversations.unshift(conversation);
        assistantState.activeConversationId = conversation.id;
    }
    return conversation;
}

function conversationTitle(conversation) {
    const first = conversation.entries[0]?.prompt ?? conversation.pending?.prompt ?? "";
    const normalized = first.replace(/\s+/g, " ").trim();
    if (!normalized) {
        return "New chat";
    }
    return normalized.length > 60 ? `${normalized.slice(0, 59)}…` : normalized;
}

function resetLiveExchangeView() {
    assistantElements.chatUserMessage.hidden = true;
    setResponseView("idle");
    resetNoteAction();
    assistantElements.actionFeedback.textContent = "";
    assistantElements.linkPreviews.replaceChildren();
    assistantElements.linkPreviews.hidden = true;
}

function preferredScrollBehavior() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth";
}

function setResponseView(view) {
    assistantElements.idle.hidden = view !== "idle";
    assistantElements.loading.hidden = view !== "loading";
    assistantElements.error.hidden = view !== "error";
    assistantElements.result.hidden = view !== "result";
}

function setFormBusy(busy) {
    assistantElements.form.querySelectorAll("input, textarea, button").forEach((control) => {
        control.disabled = busy;
    });
    assistantElements.generateButton.classList.toggle("is-loading", busy);
    assistantElements.generateButton.setAttribute("aria-busy", String(busy));
}

function setButtonBusy(button, busy) {
    button.disabled = busy;
    button.classList.toggle("is-loading", busy);
    button.setAttribute("aria-busy", String(busy));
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

    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(typeof result.detail === "string" ? result.detail : "The request failed.");
    }
    return result;
}

function requestNoteCommand(prompt) {
    const body = {prompt};
    const selectedModel = assistantElements.modelSelect?.value;
    if (selectedModel) {
        body.model = selectedModel;
    }
    return requestJson("/api/assistant/notes/tool-chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(body),
    });
}

function buildPayload() {
    return {
        prompt: assistantElements.prompt.value.trim(),
        source: "ollama",
        options: assistantElements.modelSelect?.value
            ? {model: assistantElements.modelSelect.value}
            : {},
    };
}

const MODEL_STORAGE_KEY = "ai_notes_blue_assistant_model";

async function loadModels() {
    const select = assistantElements.modelSelect;
    if (!select) {
        return;
    }
    try {
        const data = await requestJson("/api/llm/models");
        select.replaceChildren();
        data.models.forEach((name) => {
            const option = document.createElement("option");
            option.value = name;
            option.textContent = name;
            select.append(option);
        });
        let preferred = null;
        try {
            preferred = window.localStorage.getItem(MODEL_STORAGE_KEY);
        } catch {
            // Storage unavailable: the server default is used.
        }
        select.value = data.models.includes(preferred) ? preferred : data.default;
        select.addEventListener("change", () => {
            try {
                window.localStorage.setItem(MODEL_STORAGE_KEY, select.value);
            } catch {
                // Storage unavailable: the choice applies to this session only.
            }
        });
    } catch {
        // The model list is unavailable; generation uses the server default.
    }
}

function formatDuration(durationMs) {
    if (!Number.isFinite(durationMs)) {
        return "Duration unavailable";
    }
    return durationMs < 1000
        ? `${durationMs} ms`
        : `${(durationMs / 1000).toFixed(1).replace(".", ",")} s`;
}

function providerLabel(provider) {
    if (provider === "mock_synthetic") {
        return "Synthetic mock";
    }
    return provider === "replay" ? "Replay" : "Ollama Live";
}

function extractPublicUrlCandidates(text) {
    const matches = text.match(/https?:\/\/[^\s<>"'`]+/giu) ?? [];
    const uniqueUrls = [];
    matches.forEach((match) => {
        const candidate = match.replace(/[)\],.;!?]+$/u, "");
        try {
            const parsed = new URL(candidate);
            if (
                ["http:", "https:"].includes(parsed.protocol)
                && !uniqueUrls.includes(parsed.href)
            ) {
                uniqueUrls.push(parsed.href);
            }
        } catch {
            // The API performs authoritative validation; malformed candidates are hidden.
        }
    });
    return uniqueUrls.slice(0, 5);
}

async function linkPreviewError(response) {
    try {
        const payload = await response.json();
        if (typeof payload.detail === "string") {
            return payload.detail;
        }
    } catch {
        // Fall back to a stable user-facing message below.
    }
    return "The link could not be previewed.";
}

function createPreviewCard(preview) {
    const card = document.createElement("article");
    const topline = document.createElement("div");
    const domain = document.createElement("span");
    const status = document.createElement("span");
    const title = document.createElement("h4");
    const description = document.createElement("p");
    const excerpt = document.createElement("pre");
    const finalUrl = document.createElement("code");

    card.className = "assistant-link-preview-card";
    topline.className = "assistant-link-preview-topline";
    domain.textContent = preview.site_name || preview.domain;
    status.textContent = preview.truncated
        ? `HTTP ${preview.status_code} · limited content`
        : `HTTP ${preview.status_code}`;
    title.textContent = preview.title || preview.domain;
    description.textContent = preview.description || "No description available.";
    excerpt.className = "assistant-link-preview-excerpt";
    if (preview.excerpt) {
        excerpt.textContent = preview.excerpt;
    } else {
        excerpt.hidden = true;
    }
    finalUrl.textContent = preview.final_url;
    topline.append(domain, status);
    card.append(topline, title, description, excerpt, finalUrl);
    return card;
}

function createPreviewError(message) {
    const error = document.createElement("div");
    const mark = document.createElement("span");
    const text = document.createElement("p");
    error.className = "assistant-link-preview-error";
    mark.textContent = "!";
    text.textContent = message;
    error.append(mark, text);
    return error;
}

function createLinkPreviewControl(url) {
    const item = document.createElement("div");
    const row = document.createElement("div");
    const urlLabel = document.createElement("span");
    const button = document.createElement("button");
    const result = document.createElement("div");

    item.className = "assistant-link-preview-item";
    row.className = "assistant-link-preview-trigger";
    urlLabel.className = "assistant-link-preview-url";
    urlLabel.textContent = url;
    button.type = "button";
    button.className = "assistant-link-preview-button";
    button.textContent = "Preview link";
    result.className = "assistant-link-preview-result";
    result.hidden = true;
    row.append(urlLabel, button);
    item.append(row, result);

    button.addEventListener("click", async () => {
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
        button.textContent = "Previewing…";
        result.hidden = true;
        result.replaceChildren();
        try {
            const csrf = document.cookie.split(";").map((part) => part.trim())
                .find((part) => part.startsWith("ai_notes_blue_csrf="))?.slice("ai_notes_blue_csrf=".length);
            const response = await fetch("/api/links/preview", {
                method: "POST",
                headers: {
                    Accept: "application/json",
                    "Content-Type": "application/json",
                    ...(csrf ? {"X-CSRF-Token": decodeURIComponent(csrf)} : {}),
                },
                body: JSON.stringify({url}),
            });
            if (!response.ok) {
                throw new Error(await linkPreviewError(response));
            }
            result.append(createPreviewCard(await response.json()));
            button.textContent = "Preview loaded";
        } catch (error) {
            result.append(createPreviewError(
                error instanceof Error
                    ? error.message
                    : "The link could not be previewed."
            ));
            button.disabled = false;
            button.textContent = "Retry";
        } finally {
            button.removeAttribute("aria-busy");
            result.hidden = false;
        }
    });

    return item;
}

function renderLinkPreviewControls(output) {
    assistantElements.linkPreviews.replaceChildren();
    const urls = output.provider === "ollama"
        ? extractPublicUrlCandidates(output.output_text)
        : [];
    assistantElements.linkPreviews.hidden = urls.length === 0;
    urls.forEach((url) => {
        assistantElements.linkPreviews.append(createLinkPreviewControl(url));
    });
}

function renderResult(output, focusOutput = true) {
    assistantState.currentOutput = output;
    assistantState.outputText = output.output_text;
    assistantElements.duration.textContent = formatDuration(output.duration_ms);

    const createdAt = new Date(output.created_at);
    assistantElements.createdAt.dateTime = output.created_at;
    assistantElements.createdAt.textContent = Number.isNaN(createdAt.getTime())
        ? "Date unavailable"
        : responseDateFormatter.format(createdAt);
    assistantElements.generatedOutput.textContent = output.output_text;
    renderLinkPreviewControls(output);
    assistantElements.stateLabel.textContent = output.provider === "replay" ? "Reloaded" : "Done";

    const isReplay = output.provider === "replay";
    assistantElements.createSearchButton.hidden = !["ollama", "replay"].includes(output.provider)
        || output.parameters?.assistant_internal === true;
    assistantElements.archiveStatus.textContent = output.archived
        ? `Archived #${output.output_id}`
        : isReplay
            ? `Rejeu de #${output.origin_id}`
            : "Not archived";
    assistantElements.archiveButton.disabled = output.archived || isReplay;
    assistantElements.archiveButton.classList.toggle("is-archived", output.archived || isReplay);
    assistantElements.archiveButton.textContent = output.archived
        ? "Response saved"
        : isReplay
            ? "Origin already archived"
            : "Save response";

    setResponseView("result");
    if (focusOutput) {
        assistantElements.generatedOutput.focus({preventScroll: true});
    }
}

function transcriptDateLabel(entry) {
    const createdAt = new Date(entry.createdAt);
    return Number.isNaN(createdAt.getTime())
        ? ""
        : responseDateFormatter.format(createdAt);
}

function createTranscriptUserMessage(entry) {
    const message = document.createElement("div");
    message.className = "chat-user-message";
    const bubble = document.createElement("div");
    bubble.className = "chat-user-bubble";
    const label = document.createElement("span");
    label.textContent = "Vous";
    const text = document.createElement("p");
    text.textContent = entry.prompt;
    bubble.append(label, text);
    const avatar = document.createElement("span");
    avatar.className = "chat-user-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "V";
    message.append(bubble, avatar);
    return message;
}

function createTranscriptAssistantMessage(entry) {
    const row = document.createElement("div");
    row.className = "chat-assistant-row";
    const avatar = document.createElement("span");
    avatar.className = "chat-assistant-avatar";
    avatar.setAttribute("aria-hidden", "true");
    // Static markup only; no user-controlled value ever reaches innerHTML here.
    avatar.innerHTML = '<svg class="app-icon"><use href="#icon-sparkles"></use></svg>';
    const bubble = document.createElement("div");
    bubble.className = "response-result chat-assistant-bubble";
    const provenance = document.createElement("div");
    provenance.className = "result-provenance compact-result-provenance";
    const metrics = document.createElement("div");
    metrics.className = "result-metrics";
    const meta = document.createElement("span");
    const parts = [entry.provider ?? "", entry.model ?? ""];
    const dateLabel = transcriptDateLabel(entry);
    if (dateLabel) {
        parts.push(dateLabel);
    }
    if (entry.archivedId) {
        parts.push(`Archived #${entry.archivedId}`);
    }
    meta.textContent = parts.filter(Boolean).join(" · ");
    metrics.append(meta);
    provenance.append(metrics);
    const output = document.createElement("div");
    output.className = "generated-output";
    output.textContent = entry.outputText;
    bubble.append(provenance, output);
    row.append(avatar, bubble);
    return row;
}

function renderTranscript() {
    assistantElements.chatTranscript.replaceChildren();
    const entries = activeConversation().entries;
    assistantElements.chatTranscript.hidden = entries.length === 0;
    assistantElements.clearTranscript.hidden = entries.length === 0;
    entries.forEach((entry) => {
        assistantElements.chatTranscript.append(
            createTranscriptUserMessage(entry),
            createTranscriptAssistantMessage(entry),
        );
    });
}

function freezeLiveExchange() {
    const conversation = activeConversation();
    const current = conversation.pending;
    if (!current) {
        return;
    }
    conversation.pending = null;
    conversation.entries.push(current);
    if (conversation.entries.length > CONVERSATION_ENTRIES_LIMIT) {
        conversation.entries.splice(0, conversation.entries.length - CONVERSATION_ENTRIES_LIMIT);
    }
    persistConversations();
    renderTranscript();
    renderConversationList();
}

function recordCurrentExchange(userText, output) {
    const conversation = activeConversation();
    conversation.pending = {
        prompt: userText,
        outputText: output.output_text,
        model: output.model,
        provider: providerLabel(output.provider),
        createdAt: output.created_at,
        durationMs: output.duration_ms,
        archivedId: output.archived
            ? output.output_id
            : output.origin_id ?? null,
    };
    persistConversations();
}

function clearConversation() {
    const conversation = activeConversation();
    conversation.entries = [];
    conversation.pending = null;
    persistConversations();
    renderTranscript();
    renderConversationList();
}

function restoreConversation() {
    let stored = storedConversations();
    if (!stored.conversations.length) {
        const legacy = migrateLegacyConversation();
        if (legacy) {
            stored.conversations.push(legacy);
        }
    }
    stored.conversations.forEach((conversation) => {
        if (conversation.pending) {
            conversation.entries.push(conversation.pending);
            conversation.pending = null;
        }
    });
    assistantState.conversations = stored.conversations;
    assistantState.activeConversationId = stored.activeId
        ?? stored.conversations[0]?.id
        ?? null;
    persistConversations();
    renderTranscript();
    renderConversationList();
}

function newConversation() {
    freezeLiveExchange();
    const conversation = {id: newConversationId(), entries: [], pending: null};
    assistantState.conversations.unshift(conversation);
    if (assistantState.conversations.length > CONVERSATIONS_LIMIT) {
        assistantState.conversations.pop();
    }
    assistantState.activeConversationId = conversation.id;
    persistConversations();
    resetLiveExchangeView();
    renderTranscript();
    renderConversationList();
    document.querySelector(".ai-composer-card").scrollIntoView({
        behavior: preferredScrollBehavior(),
        block: "start",
    });
    assistantElements.prompt.focus();
}

function openConversation(conversationId) {
    if (conversationId === assistantState.activeConversationId) {
        return;
    }
    freezeLiveExchange();
    assistantState.activeConversationId = conversationId;
    persistConversations();
    resetLiveExchangeView();
    renderTranscript();
    renderConversationList();
    document.querySelector(".ai-composer-card").scrollIntoView({
        behavior: preferredScrollBehavior(),
        block: "start",
    });
}

function deleteConversation(conversationId) {
    const wasActive = assistantState.activeConversationId === conversationId;
    assistantState.conversations = assistantState.conversations
        .filter((conversation) => conversation.id !== conversationId);
    if (wasActive) {
        assistantState.activeConversationId = assistantState.conversations[0]?.id ?? null;
        resetLiveExchangeView();
    }
    persistConversations();
    renderTranscript();
    renderConversationList();
}

function renderConversationList() {
    const list = assistantElements.historyList;
    list.replaceChildren();
    const conversations = assistantState.conversations;
    assistantElements.historyEmpty.hidden = conversations.length > 0;
    assistantElements.historyCount.textContent =
        `${conversations.length} conversation${conversations.length === 1 ? "" : "s"}`;
    conversations.forEach((conversation) => {
        const item = document.createElement("div");
        item.className = "history-item conversation-item"
            + (conversation.id === assistantState.activeConversationId ? " is-selected" : "");

        const open = document.createElement("button");
        open.type = "button";
        open.className = "conversation-open";
        const title = document.createElement("strong");
        title.className = "history-item-prompt";
        title.textContent = conversationTitle(conversation);
        const meta = document.createElement("span");
        meta.className = "history-item-meta";
        const messageCount = conversation.entries.length + (conversation.pending ? 1 : 0);
        meta.textContent = `${messageCount} message${messageCount === 1 ? "" : "s"}`;
        open.append(title, meta);
        open.addEventListener("click", () => openConversation(conversation.id));

        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "conversation-delete";
        remove.textContent = "Delete";
        remove.setAttribute("aria-label", "Delete this conversation");
        remove.addEventListener("click", () => deleteConversation(conversation.id));

        item.append(open, remove);
        list.append(item);
    });
}

async function generate(payload) {
    assistantState.lastPayload = payload;
    freezeLiveExchange();
    const userText = payload.prompt;
    assistantElements.chatUserText.textContent = userText;
    assistantElements.chatUserMessage.hidden = false;
    assistantElements.prompt.value = "";
    assistantElements.prompt.dispatchEvent(new Event("input"));
    assistantElements.stateLabel.textContent = "Generating…";
    assistantElements.loadingTitle.textContent = "Ollama is preparing your response…";
    assistantElements.loadingDetail.textContent = "The first model load can take a few moments.";
    setResponseView("loading");
    assistantElements.actionFeedback.textContent = "";
    resetNoteAction();
    setFormBusy(true);
    assistantElements.responseRegion.scrollIntoView({
        behavior: preferredScrollBehavior(),
        block: "start",
    });

    try {
        const command = await requestNoteCommand(payload.prompt);
        const output = {...command.output, output_text: command.reply};
        renderResult(output);
        renderNoteCommand(command);
        recordCurrentExchange(userText, output);
    } catch (error) {
        assistantElements.errorMessage.textContent = error.message;
        assistantElements.stateLabel.textContent = "Erreur";
        setResponseView("error");
    } finally {
        setFormBusy(false);
    }
}

function resetNoteAction() {
    assistantState.pendingNoteAction = null;
    assistantElements.actionPanel.hidden = true;
    assistantElements.actionPreview.hidden = true;
    assistantElements.noteResults.hidden = true;
    assistantElements.noteResultsList.replaceChildren();
}

function renderNoteCommand(command) {
    resetNoteAction();
    const action = command.action;
    if (action.requires_confirmation) {
        assistantState.pendingNoteAction = action;
        const labels = {create: "Create the note", update: "Update the note", delete: "Delete the note"};
        assistantElements.actionLabel.textContent = "Action to confirm";
        assistantElements.actionTitle.textContent = labels[action.type] || "Confirm l’action";
        assistantElements.actionDescription.textContent = action.type === "create"
            ? `Review the content and sharing of “${action.title}” before creating the note.`
            : action.type === "update"
                ? `Remplacer le contenu de « ${action.note_title} » par ce brouillon ?`
                : `Permanently delete “${action.note_title}”?`;
        assistantElements.actionPreview.hidden = action.type === "delete";
        const sharing = action.type === "update" ? "Sharing unchanged"
            : action.access_roles?.length ? `Sharing: ${action.access_roles.join(", ")}` : "Private";
        assistantElements.actionPreview.textContent = `${action.title || action.note_title || ""}\n${sharing}\n\n${action.content || ""}`;
        assistantElements.actionConfirm.textContent = action.type === "delete"
            ? "Confirm deletion"
            : action.type === "update" ? "Confirm update" : "Create the note";
        assistantElements.actionPanel.hidden = false;
    }

    const notes = command.notes || [];
    if (notes.length) {
        assistantElements.noteResultsTitle.textContent = action.type === "read" ? "Note opened" : "Notes found";
        for (const note of notes) {
            const card = document.createElement("article");
            card.className = "assistant-note-result-card";
            const title = document.createElement("h4");
            title.textContent = note.title;
            card.append(title);
            if (typeof note.content === "string") {
                const content = document.createElement("p");
                content.textContent = note.content;
                card.append(content);
                if (note.truncated) {
                    const hint = document.createElement("span");
                    hint.textContent = "Preview limited to the first 12,000 characters.";
                    card.append(hint);
                }
            } else {
                const meta = document.createElement("span");
                meta.textContent = note.editable ? "Created by you · editable" : "Shared with you · read-only";
                card.append(meta);
            }
            assistantElements.noteResultsList.append(card);
        }
        assistantElements.noteResults.hidden = false;
    }
}

async function confirmNoteAction() {
    const action = assistantState.pendingNoteAction;
    if (!action) return;
    setButtonBusy(assistantElements.actionConfirm, true);
    try {
        const result = await requestJson("/api/assistant/notes/confirm", {
            method: "POST",
            body: JSON.stringify({proposal_id: action.proposal_id}),
        });
        assistantElements.actionFeedback.textContent = result.message;
        resetNoteAction();
    } catch (error) {
        assistantElements.actionFeedback.textContent = error.message;
    } finally {
        setButtonBusy(assistantElements.actionConfirm, false);
    }
}

async function submitPrompt(event) {
    event?.preventDefault();
    await generate(buildPayload());
}

function archivePayload(output) {
    return {
        provider: output.provider,
        model: output.model,
        prompt: output.prompt,
        output_text: output.output_text,
        parameters: output.parameters,
        created_at: output.created_at,
        duration_ms: output.duration_ms,
        sha256: output.sha256,
    };
}

async function ensureCurrentOutputArchived({focusOutput = true} = {}) {
    const output = assistantState.currentOutput;
    if (!output) {
        throw new Error("No response is available.");
    }
    if (output.provider === "replay") {
        if (!Number.isInteger(output.origin_id)) {
            throw new Error("The provenance of this replayed response is unavailable.");
        }
        return output.origin_id;
    }
    if (output.archived) {
        return output.output_id;
    }

    const archived = await requestJson("/api/llm/outputs", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(archivePayload(output)),
    });
    renderResult(archived, focusOutput);
    assistantElements.actionFeedback.textContent =
        `Response #${archived.output_id} added to the local history.`;
    return archived.output_id;
}

async function archiveCurrentOutput() {
    assistantElements.archiveButton.disabled = true;
    assistantElements.archiveButton.textContent = "Enregistrement…";
    try {
        await ensureCurrentOutputArchived();
    } catch (error) {
        assistantElements.actionFeedback.textContent = error.message;
        assistantElements.archiveButton.disabled = false;
        assistantElements.archiveButton.textContent = "Save response";
    }
}

async function openSearchFromCurrentOutput() {
    const originalLabel = assistantElements.createSearchButton.textContent;
    setButtonBusy(assistantElements.createSearchButton, true);
    assistantElements.createSearchButton.textContent = "Preparing…";
    try {
        const outputId = await ensureCurrentOutputArchived({focusOutput: false});
        window.location.assign(`/smart-search?output_id=${outputId}`);
    } catch (error) {
        assistantElements.actionFeedback.textContent = error.message;
        setButtonBusy(assistantElements.createSearchButton, false);
        assistantElements.createSearchButton.textContent = originalLabel;
    }
}

function deriveDraftTitle(prompt) {
    const normalized = prompt.replace(/\s+/g, " ").trim();
    if (!normalized) {
        return "Note generated with the assistant";
    }
    return normalized.length > 100 ? `${normalized.slice(0, 99)}…` : normalized;
}

function combinedDraft(note) {
    const existingContent = note.content.trimEnd();
    const generatedContent = assistantState.currentOutput?.output_text ?? "";
    return existingContent
        ? `${existingContent}\n\n---\n\n${generatedContent}`
        : generatedContent;
}

function updateDraftTitleCount() {
    assistantElements.draftTitleCount.textContent = String(
        assistantElements.draftTitle.value.length
    );
}

function hideDraftError() {
    assistantElements.draftError.hidden = true;
    assistantElements.draftError.textContent = "";
}

function showDraftError(message) {
    assistantElements.draftError.textContent = message;
    assistantElements.draftError.hidden = false;
}

function resetDraftModal(mode) {
    const output = assistantState.currentOutput;
    assistantState.draftMode = mode;
    assistantElements.draftForm.reset();
    assistantElements.draftForm.classList.remove("was-validated");
    hideDraftError();
    assistantElements.draftTarget.replaceChildren();
    assistantElements.draftTargetField.hidden = mode !== "insert";
    assistantElements.draftTitleField.hidden = mode === "insert";
    assistantElements.draftTitle.required = mode === "create";
    assistantElements.draftMode.textContent = mode === "create"
        ? "Assisted draft"
        : "Assisted insertion";
    assistantElements.draftTitleHeading.textContent = mode === "create"
        ? "Create a note"
        : "Insert into a note";
    assistantElements.draftSaveButton.querySelector(".button-label").textContent =
        mode === "create" ? "Create the note" : "Confirm insertion";
    assistantElements.draftTitle.value = deriveDraftTitle(output?.prompt ?? "");
    assistantElements.draftContent.value = output?.output_text ?? "";
    assistantElements.draftFormat.value = "plain";
    assistantElements.draftOrigin.textContent = output
        ? `${providerLabel(output.provider)} · ${output.model}`
        : "";
    updateDraftTitleCount();
}

function applySelectedTarget() {
    const noteId = Number(assistantElements.draftTarget.value);
    const note = assistantState.targetNotes.find((item) => item.id === noteId);
    if (!note) {
        return;
    }
    assistantElements.draftContent.value = combinedDraft(note);
    assistantElements.draftFormat.value = note.content_format;
}

function openCreateDraft() {
    if (!assistantState.currentOutput || !noteDraftModal) {
        return;
    }
    resetDraftModal("create");
    setButtonBusy(assistantElements.draftSaveButton, false);
    noteDraftModal.show();
}

async function openInsertDraft() {
    if (!assistantState.currentOutput || !noteDraftModal) {
        return;
    }
    resetDraftModal("insert");
    setButtonBusy(assistantElements.draftSaveButton, true);
    noteDraftModal.show();

    try {
        const notes = await requestJson("/api/notes?limit=200");
        assistantState.targetNotes = notes;
        notes.forEach((note) => {
            const option = document.createElement("option");
            option.value = String(note.id);
            option.textContent = note.title;
            assistantElements.draftTarget.append(option);
        });
        if (!notes.length) {
            showDraftError("Create a note before using insertion.");
            return;
        }
        applySelectedTarget();
        setButtonBusy(assistantElements.draftSaveButton, false);
    } catch (error) {
        showDraftError(error.message);
    }
}

async function saveNoteDraft(event) {
    event.preventDefault();
    hideDraftError();
    setButtonBusy(assistantElements.draftSaveButton, true);
    try {
        const outputId = await ensureCurrentOutputArchived({focusOutput: false});
        const commonPayload = {
            output_id: outputId,
            content: assistantElements.draftContent.value,
            content_format: assistantElements.draftFormat.value,
        };
        let note;
        if (assistantState.draftMode === "create") {
            note = await requestJson("/api/notes/from-output", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({
                    ...commonPayload,
                    title: assistantElements.draftTitle.value.trim(),
                }),
            });
        } else {
            note = await requestJson(
                `/api/notes/${assistantElements.draftTarget.value}/from-output`,
                {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify(commonPayload),
                }
            );
        }
        noteDraftModal.hide();
        assistantElements.actionFeedback.textContent = assistantState.draftMode === "create"
            ? `Note “${note.title}” created and saved.`
            : `Response inserted into “${note.title}” and saved.`;
    } catch (error) {
        showDraftError(error.message);
    } finally {
        setButtonBusy(assistantElements.draftSaveButton, false);
    }
}

function createHistoryText(className, text) {
    const element = document.createElement("span");
    element.className = className;
    element.textContent = text;
    return element;
}

async function copyOutput() {
    if (!assistantState.outputText) {
        return;
    }
    try {
        let copied = false;
        if (navigator.clipboard?.writeText) {
            try {
                await navigator.clipboard.writeText(assistantState.outputText);
                copied = true;
            } catch {
                copied = false;
            }
        }
        if (!copied) {
            const fallback = document.createElement("textarea");
            fallback.value = assistantState.outputText;
            fallback.setAttribute("readonly", "");
            fallback.className = "clipboard-fallback";
            document.body.append(fallback);
            fallback.select();
            copied = document.execCommand("copy");
            fallback.remove();
            if (!copied) {
                throw new Error("Copy command rejected");
            }
        }
        assistantElements.actionFeedback.textContent = "Response copied to the clipboard.";
        assistantElements.copyButton.querySelector("span").textContent = "Copied";
        window.setTimeout(() => {
            assistantElements.actionFeedback.textContent = "";
            assistantElements.copyButton.querySelector("span").textContent = "Copy";
        }, 2500);
    } catch {
        assistantElements.actionFeedback.textContent =
            "Automatic copy failed. Select the response text manually.";
    }
}

assistantElements.form.addEventListener("submit", submitPrompt);
assistantElements.prompt.addEventListener("input", () => {
    assistantElements.prompt.setCustomValidity("");
    assistantElements.promptCount.textContent = String(assistantElements.prompt.value.length);
});
assistantElements.prompt.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        assistantElements.form.requestSubmit();
    }
});
document.querySelectorAll("[data-prompt-suggestion]").forEach((button) => {
    button.addEventListener("click", () => {
        assistantElements.prompt.value = button.dataset.promptSuggestion;
        assistantElements.prompt.dispatchEvent(new Event("input"));
        assistantElements.prompt.focus();
    });
});
assistantElements.retryButton.addEventListener("click", () => {
    if (assistantState.lastPayload) {
        generate(assistantState.lastPayload);
    }
});
assistantElements.copyButton.addEventListener("click", copyOutput);
assistantElements.actionConfirm.addEventListener("click", confirmNoteAction);
assistantElements.actionCancel.addEventListener("click", resetNoteAction);
assistantElements.archiveButton.addEventListener("click", archiveCurrentOutput);
assistantElements.historyRefresh.addEventListener("click", newConversation);
assistantElements.clearTranscript.addEventListener("click", clearConversation);
assistantElements.createNoteButton.addEventListener("click", openCreateDraft);
assistantElements.createSearchButton.addEventListener("click", openSearchFromCurrentOutput);
assistantElements.insertNoteButton.addEventListener("click", openInsertDraft);
assistantElements.draftForm.addEventListener("submit", saveNoteDraft);
assistantElements.draftTarget.addEventListener("change", applySelectedTarget);
assistantElements.draftTitle.addEventListener("input", () => {
    assistantElements.draftTitle.setCustomValidity("");
    updateDraftTitleCount();
});
assistantElements.draftContent.addEventListener("input", () => {
    assistantElements.draftContent.setCustomValidity("");
});

if (window.bootstrap) {
    noteDraftModal = new window.bootstrap.Modal(assistantElements.draftModal, {
        backdrop: "static",
        keyboard: true,
    });
} else {
    assistantElements.createNoteButton.disabled = true;
    assistantElements.insertNoteButton.disabled = true;
    assistantElements.createNoteButton.title = "The preview component is unavailable.";
    assistantElements.insertNoteButton.title = "The preview component is unavailable.";
}

restoreConversation();
loadModels();
