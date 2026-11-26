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
    chatUserMessage: document.querySelector("#chat-user-message"),
    chatUserText: document.querySelector("#chat-user-text"),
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
    promptOptions: document.querySelector(".composer-options"),
    prompt: document.querySelector("#assistant-prompt"),
    promptCount: document.querySelector("#prompt-character-count"),
    promptSuggestions: document.querySelector(".prompt-suggestions"),
    replaySelection: document.querySelector("#replay-selection"),
    replaySource: document.querySelector('input[name="source"][value="replay"]'),
    replaySourceStatus: document.querySelector("#replay-source-status"),
    responseRegion: document.querySelector("#assistant-response"),
    result: document.querySelector("#response-result"),
    retryButton: document.querySelector("#retry-generation-button"),
    stateLabel: document.querySelector("#response-state-label"),
};

const assistantState = {
    currentOutput: null,
    draftMode: "create",
    history: [],
    lastPayload: null,
    outputText: "",
    selectedReplayId: null,
    pendingNoteAction: null,
    targetNotes: [],
};

let noteDraftModal;

const responseDateFormatter = new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
});

function selectedSource() {
    return assistantElements.form.elements.source.value;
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

function updateSourceInterface() {
    const source = selectedSource();
    const isOllama = source === "ollama";
    const isReplay = source === "replay";
    const replayReady = Number.isInteger(assistantState.selectedReplayId);

    assistantElements.promptOptions.hidden = isReplay;
    assistantElements.replaySelection.hidden = !isReplay;
    assistantElements.prompt.readOnly = isReplay;
    assistantElements.generateButton.disabled = isReplay && !replayReady;

    let buttonLabel = "Envoyer";
    if (isOllama) {
        buttonLabel = "Envoyer";
    } else if (isReplay) {
        buttonLabel = replayReady ? "Charger la sélection" : "Choisir dans l’historique";
    }
    assistantElements.generateButton.querySelector(".button-label").textContent = buttonLabel;

    assistantElements.replaySelection.querySelector("span").textContent =
        isReplay && replayReady
            ? `Réponse #${assistantState.selectedReplayId} prête à être rechargée.`
            : "Sélectionnez une réponse dans l’historique ci-dessous.";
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
        throw new Error("Le serveur ne répond pas. Vérifiez que l’application est démarrée.");
    }

    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(typeof result.detail === "string" ? result.detail : "La requête a échoué.");
    }
    return result;
}

function requestGeneration(payload) {
    return requestJson("/api/llm/generate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
    });
}

function requestNoteCommand(prompt) {
    return requestJson("/api/assistant/notes/tool-chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({prompt}),
    });
}

function buildPayload() {
    const source = selectedSource();
    const payload = {
        prompt: assistantElements.prompt.value.trim(),
        source,
        options: {},
    };
    if (source === "replay") {
        payload.options = {output_id: assistantState.selectedReplayId};
    }
    return payload;
}

function formatDuration(durationMs) {
    if (!Number.isFinite(durationMs)) {
        return "Durée indisponible";
    }
    return durationMs < 1000
        ? `${durationMs} ms`
        : `${(durationMs / 1000).toFixed(1).replace(".", ",")} s`;
}

function providerLabel(provider) {
    if (provider === "mock_synthetic") {
        return "Mock synthétique";
    }
    return provider === "replay" ? "Replay" : "Ollama Live";
}

function extractPublicUrlCandidates(text) {
    const matches = text.match(/https?:\/\/[^\s<>"'`]+/giu) ?? [];
    const uniqueUrls = [];
    matches.forEach((match) => {
        const candidate = match.replace(/[),.;!?]+$/u, "");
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
    return "Le lien n’a pas pu être prévisualisé.";
}

function createPreviewCard(preview) {
    const card = document.createElement("article");
    const topline = document.createElement("div");
    const domain = document.createElement("span");
    const status = document.createElement("span");
    const title = document.createElement("h4");
    const description = document.createElement("p");
    const finalUrl = document.createElement("code");

    card.className = "assistant-link-preview-card";
    topline.className = "assistant-link-preview-topline";
    domain.textContent = preview.site_name || preview.domain;
    status.textContent = preview.truncated
        ? `HTTP ${preview.status_code} · contenu limité`
        : `HTTP ${preview.status_code}`;
    title.textContent = preview.title || preview.domain;
    description.textContent = preview.description || "Aucune description disponible.";
    finalUrl.textContent = preview.final_url;
    topline.append(domain, status);
    card.append(topline, title, description, finalUrl);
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
    button.textContent = "Prévisualiser le lien";
    result.className = "assistant-link-preview-result";
    result.hidden = true;
    row.append(urlLabel, button);
    item.append(row, result);

    button.addEventListener("click", async () => {
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
        button.textContent = "Prévisualisation…";
        result.hidden = true;
        result.replaceChildren();
        try {
            const response = await fetch("/api/links/preview", {
                method: "POST",
                headers: {
                    Accept: "application/json",
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({url}),
            });
            if (!response.ok) {
                throw new Error(await linkPreviewError(response));
            }
            result.append(createPreviewCard(await response.json()));
            button.textContent = "Aperçu chargé";
        } catch (error) {
            result.append(createPreviewError(
                error instanceof Error
                    ? error.message
                    : "Le lien n’a pas pu être prévisualisé."
            ));
            button.disabled = false;
            button.textContent = "Réessayer";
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
        ? "Date indisponible"
        : responseDateFormatter.format(createdAt);
    assistantElements.generatedOutput.textContent = output.output_text;
    renderLinkPreviewControls(output);
    assistantElements.stateLabel.textContent = output.provider === "replay" ? "Rechargée" : "Terminé";

    const isReplay = output.provider === "replay";
    assistantElements.createSearchButton.hidden = !["ollama", "replay"].includes(output.provider)
        || output.parameters?.assistant_internal === true;
    assistantElements.archiveStatus.textContent = output.archived
        ? `Archivée #${output.output_id}`
        : isReplay
            ? `Rejeu de #${output.origin_id}`
            : "Non archivée";
    assistantElements.archiveButton.disabled = output.archived || isReplay;
    assistantElements.archiveButton.classList.toggle("is-archived", output.archived || isReplay);
    assistantElements.archiveButton.textContent = output.archived
        ? "Réponse enregistrée"
        : isReplay
            ? "Origine déjà archivée"
            : "Enregistrer la réponse";

    setResponseView("result");
    if (focusOutput) {
        assistantElements.generatedOutput.focus({preventScroll: true});
    }
}

async function generate(payload) {
    assistantState.lastPayload = payload;
    assistantElements.chatUserText.textContent = payload.source === "replay"
        ? `Recharger la réponse archivée #${payload.options.output_id}`
        : payload.prompt;
    assistantElements.chatUserMessage.hidden = false;
    if (payload.source !== "replay") {
        assistantElements.prompt.value = "";
        assistantElements.prompt.dispatchEvent(new Event("input"));
    }
    assistantElements.stateLabel.textContent = payload.source === "replay"
        ? "Chargement…"
        : "Génération…";
    assistantElements.loadingTitle.textContent = payload.source === "replay"
        ? "Chargement de la réponse archivée…"
        : "Ollama prépare votre réponse…";
    assistantElements.loadingDetail.textContent = payload.source === "replay"
        ? "Le texte et sa provenance sont rechargés à l’identique."
        : "Le premier chargement du modèle peut prendre quelques instants.";
    setResponseView("loading");
    assistantElements.actionFeedback.textContent = "";
    resetNoteAction();
    setFormBusy(true);
    assistantElements.responseRegion.scrollIntoView({
        behavior: preferredScrollBehavior(),
        block: "start",
    });

    try {
        if (payload.source === "ollama") {
            const command = await requestNoteCommand(payload.prompt);
            renderResult({...command.output, output_text: command.reply});
            renderNoteCommand(command);
        } else {
            renderResult(await requestGeneration(payload));
        }
    } catch (error) {
        assistantElements.errorMessage.textContent = error.message;
        assistantElements.stateLabel.textContent = "Erreur";
        setResponseView("error");
    } finally {
        setFormBusy(false);
        updateSourceInterface();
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
        const labels = {create: "Créer la note", update: "Modifier la note", delete: "Supprimer la note"};
        assistantElements.actionLabel.textContent = "Action à confirmer";
        assistantElements.actionTitle.textContent = labels[action.type] || "Confirmer l’action";
        assistantElements.actionDescription.textContent = action.type === "create"
            ? `Vérifiez le contenu et le partage de « ${action.title} » avant de créer la note.`
            : action.type === "update"
                ? `Remplacer le contenu de « ${action.note_title} » par ce brouillon ?`
                : `Supprimer définitivement « ${action.note_title} » ?`;
        assistantElements.actionPreview.hidden = action.type === "delete";
        const sharing = action.type === "update" ? "Partage inchangé"
            : action.access_roles?.length ? `Partage : ${action.access_roles.join(", ")}` : "Privée";
        assistantElements.actionPreview.textContent = `${action.title || action.note_title || ""}\n${sharing}\n\n${action.content || ""}`;
        assistantElements.actionConfirm.textContent = action.type === "delete"
            ? "Confirmer la suppression"
            : action.type === "update" ? "Confirmer la modification" : "Créer la note";
        assistantElements.actionPanel.hidden = false;
    }

    const notes = command.notes || [];
    if (notes.length) {
        assistantElements.noteResultsTitle.textContent = action.type === "read" ? "Note consultée" : "Notes trouvées";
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
                    hint.textContent = "Aperçu limité aux 12 000 premiers caractères.";
                    card.append(hint);
                }
            } else {
                const meta = document.createElement("span");
                meta.textContent = note.editable ? "Créée par vous · modifiable" : "Partagée avec vous · lecture seule";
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
    if (selectedSource() === "replay" && !assistantState.selectedReplayId) {
        assistantElements.actionFeedback.textContent =
            "Sélectionnez d’abord une réponse dans l’historique.";
        return;
    }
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
        throw new Error("Aucune réponse n’est disponible.");
    }
    if (output.provider === "replay") {
        if (!Number.isInteger(output.origin_id)) {
            throw new Error("La provenance de cette réponse Replay est indisponible.");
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
        `Réponse #${archived.output_id} ajoutée à l’historique local.`;
    await loadHistory();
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
        assistantElements.archiveButton.textContent = "Enregistrer la réponse";
    }
}

async function openSearchFromCurrentOutput() {
    const originalLabel = assistantElements.createSearchButton.textContent;
    setButtonBusy(assistantElements.createSearchButton, true);
    assistantElements.createSearchButton.textContent = "Préparation…";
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
        return "Note générée avec l’assistant";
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
        ? "Brouillon assisté"
        : "Insertion assistée";
    assistantElements.draftTitleHeading.textContent = mode === "create"
        ? "Créer une note"
        : "Insérer dans une note";
    assistantElements.draftSaveButton.querySelector(".button-label").textContent =
        mode === "create" ? "Créer la note" : "Confirmer l’insertion";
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
            showDraftError("Créez d’abord une note avant d’utiliser l’insertion.");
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
            ? `Note « ${note.title} » créée et sauvegardée.`
            : `Réponse insérée dans « ${note.title} » et sauvegardée.`;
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

function selectReplay(output) {
    assistantState.selectedReplayId = output.output_id;
    assistantElements.replaySource.checked = true;
    assistantElements.prompt.value = output.prompt;
    assistantElements.prompt.dispatchEvent(new Event("input"));
    assistantElements.historyList.querySelectorAll(".history-item").forEach((item) => {
        item.classList.toggle("is-selected", Number(item.dataset.outputId) === output.output_id);
    });
    updateSourceInterface();
    document.querySelector(".ai-composer-card").scrollIntoView({
        behavior: preferredScrollBehavior(),
        block: "start",
    });
}

function renderHistory(outputs) {
    assistantState.history = outputs;
    assistantElements.historyList.replaceChildren();
    assistantElements.historyEmpty.hidden = outputs.length > 0;
    assistantElements.historyCount.textContent = `${outputs.length} réponse${outputs.length === 1 ? "" : "s"}`;
    assistantElements.replaySourceStatus.textContent = outputs.length
        ? `${outputs.length} archivée${outputs.length === 1 ? "" : "s"}`
        : "Vide";

    outputs.forEach((output) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "history-item";
        button.dataset.outputId = String(output.output_id);
        button.setAttribute("aria-label", `Sélectionner la réponse archivée ${output.output_id}`);

        const top = document.createElement("span");
        top.className = "history-item-top";
        const provider = createHistoryText("history-item-provider", providerLabel(output.provider));
        provider.dataset.provider = output.provider;
        top.append(provider, createHistoryText("history-item-id", `#${output.output_id}`));

        const prompt = document.createElement("strong");
        prompt.className = "history-item-prompt";
        prompt.textContent = output.prompt;
        const excerpt = document.createElement("span");
        excerpt.className = "history-item-output";
        excerpt.textContent = output.output_text;

        const meta = document.createElement("span");
        meta.className = "history-item-meta";
        const createdAt = new Date(output.created_at);
        const dateLabel = Number.isNaN(createdAt.getTime())
            ? "Date indisponible"
            : responseDateFormatter.format(createdAt);
        meta.append(
            createHistoryText("", `${output.model} · ${dateLabel}`),
            createHistoryText("history-item-action", "Sélectionner →")
        );

        button.append(top, prompt, excerpt, meta);
        button.addEventListener("click", () => selectReplay(output));
        assistantElements.historyList.append(button);
    });
}

async function loadHistory() {
    assistantElements.historyRefresh.disabled = true;
    assistantElements.historyError.hidden = true;
    try {
        const outputs = await requestJson("/api/llm/outputs?limit=50");
        renderHistory(outputs);
    } catch (error) {
        assistantElements.historyError.textContent = error.message;
        assistantElements.historyError.hidden = false;
    } finally {
        assistantElements.historyRefresh.disabled = false;
    }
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
        assistantElements.actionFeedback.textContent = "Réponse copiée dans le presse-papiers.";
        assistantElements.copyButton.querySelector("span").textContent = "Copié";
        window.setTimeout(() => {
            assistantElements.actionFeedback.textContent = "";
            assistantElements.copyButton.querySelector("span").textContent = "Copier";
        }, 2500);
    } catch {
        assistantElements.actionFeedback.textContent =
            "Impossible de copier automatiquement. Sélectionnez le texte de la réponse.";
    }
}

assistantElements.form.addEventListener("submit", submitPrompt);
assistantElements.form.querySelectorAll('input[name="source"]').forEach((input) => {
    input.addEventListener("change", updateSourceInterface);
});
assistantElements.prompt.addEventListener("input", () => {
    assistantElements.prompt.setCustomValidity("");
    assistantElements.promptCount.textContent = String(assistantElements.prompt.value.length);
});
assistantElements.prompt.addEventListener("keydown", (event) => {
    if (event.ctrlKey && event.key === "Enter") {
        submitPrompt(event);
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
assistantElements.historyRefresh.addEventListener("click", loadHistory);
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
    assistantElements.createNoteButton.title = "Le composant de prévisualisation est indisponible.";
    assistantElements.insertNoteButton.title = "Le composant de prévisualisation est indisponible.";
}

updateSourceInterface();
loadHistory();
