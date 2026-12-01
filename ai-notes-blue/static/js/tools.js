(() => {
    "use strict";

    const form = document.querySelector("#link-preview-form");
    const sharedErrorMessage = async (response) => {
        try {
            const payload = await response.json();
            if (typeof payload.detail === "string") {
                return payload.detail;
            }
        } catch {
            // Fall back to a stable message below.
        }
        return "The requested action could not be executed.";
    };

    const requestJson = async (url, options = {}) => {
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
        } catch (_error) {
            throw new Error("The server is not responding. Check that it is running.");
        }

        if (!response.ok) {
            throw new Error(await sharedErrorMessage(response));
        }
        return response.status === 204 ? null : response.json();
    };

    if (form) {

    const urlInput = document.querySelector("#link-preview-url");
    const submitButton = document.querySelector("#preview-link-button");
    const idleState = document.querySelector("#preview-idle");
    const loadingState = document.querySelector("#preview-loading");
    const errorState = document.querySelector("#preview-error");
    const errorMessage = document.querySelector("#preview-error-message");
    const resultState = document.querySelector("#preview-result");
    const domain = document.querySelector("#preview-domain");
    const status = document.querySelector("#preview-status");
    const siteName = document.querySelector("#preview-site-name");
    const title = document.querySelector("#preview-result-title");
    const description = document.querySelector("#preview-description");
    const excerpt = document.querySelector("#preview-excerpt");
    const finalUrl = document.querySelector("#preview-final-url");
    const fetchedAt = document.querySelector("#preview-fetched-at");
    const copyButton = document.querySelector("#copy-preview-url-button");
    const copyFeedback = document.querySelector("#preview-copy-feedback");
    let currentUrl = "";

    const showOnly = (activeState) => {
        [idleState, loadingState, errorState, resultState].forEach((state) => {
            state.hidden = state !== activeState;
        });
    };

    const setOptionalText = (element, value) => {
        const visible = typeof value === "string" && value.trim().length > 0;
        element.hidden = !visible;
        element.textContent = visible ? value : "";
    };

    const getErrorMessage = async (response) => {
        try {
            const payload = await response.json();
            if (typeof payload.detail === "string") {
                return payload.detail;
            }
        } catch {
            // Fall back to a stable message below.
        }
        return "The destination could not be previewed.";
    };

    const requestJson = async (url, options = {}) => {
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
        } catch (_error) {
            throw new Error("The server is not responding. Check that it is running.");
        }

        if (!response.ok) {
            throw new Error(await getErrorMessage(response));
        }
        return response.status === 204 ? null : response.json();
    };

    const renderPreview = (preview) => {
        domain.textContent = preview.domain;
        status.textContent = preview.truncated
            ? `HTTP ${preview.status_code} · limited preview`
            : `HTTP ${preview.status_code} · text verified`;
        setOptionalText(siteName, preview.site_name);
        title.textContent = preview.title;
        setOptionalText(description, preview.description);
        setOptionalText(excerpt, preview.excerpt);
        finalUrl.textContent = preview.final_url;
        fetchedAt.dateTime = preview.fetched_at;
        fetchedAt.textContent = new Intl.DateTimeFormat("en-GB", {
            dateStyle: "medium",
            timeStyle: "short",
        }).format(new Date(preview.fetched_at));
        currentUrl = preview.final_url;
        copyFeedback.textContent = "";
        showOnly(resultState);
    };

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const requestedUrl = urlInput.value.trim();
        if (!requestedUrl) {
            errorMessage.textContent = "Enter a full HTTP or HTTPS URL.";
            showOnly(errorState);
            urlInput.focus();
            return;
        }

        submitButton.disabled = true;
        submitButton.classList.add("is-loading");
        urlInput.setAttribute("aria-busy", "true");
        showOnly(loadingState);

        try {
            const response = await fetch("/api/links/preview", {
                method: "POST",
                headers: {"Content-Type": "application/json"},
                body: JSON.stringify({url: requestedUrl}),
            });
            if (!response.ok) {
                throw new Error(await getErrorMessage(response));
            }
            renderPreview(await response.json());
        } catch (error) {
            errorMessage.textContent = error instanceof Error
                ? error.message
                : "The destination could not be previewed.";
            showOnly(errorState);
        } finally {
            submitButton.disabled = false;
            submitButton.classList.remove("is-loading");
            urlInput.removeAttribute("aria-busy");
        }
    });

    copyButton.addEventListener("click", async () => {
        if (!currentUrl) {
            return;
        }
        try {
            await navigator.clipboard.writeText(currentUrl);
            copyFeedback.textContent = "URL copied.";
        } catch (_error) {
            copyFeedback.textContent = "Copy is unavailable in this browser.";
        }
    });
    }

    const searchForm = document.querySelector("#structured-search-form");
    const searchKeyword = document.querySelector("#search-keyword");
    const searchScope = document.querySelector("#search-scope");
    const searchSortOrder = document.querySelector("#search-sort-order");
    const runSearchButton = document.querySelector("#run-search-button");
    const searchIdle = document.querySelector("#search-idle");
    const searchLoading = document.querySelector("#search-loading");
    const searchError = document.querySelector("#search-error");
    const searchErrorMessage = document.querySelector("#search-error-message");
    const searchResults = document.querySelector("#search-results");
    const searchResultsTitle = document.querySelector("#search-results-title");
    const searchResultCount = document.querySelector("#search-result-count");
    const smartResultsList = document.querySelector("#smart-results-list");
    const smartSearchEmpty = document.querySelector("#smart-search-empty");
    const saveSearchForm = document.querySelector("#save-search-form");
    const savedSearchName = document.querySelector("#saved-search-name");
    const saveSearchButton = document.querySelector("#save-search-button");
    const saveSearchFeedback = document.querySelector("#save-search-feedback");
    const savedSearchRefresh = document.querySelector("#saved-search-refresh");
    const savedSearchLoading = document.querySelector("#saved-search-loading");
    const savedSearchError = document.querySelector("#saved-search-error");
    const savedSearchEmpty = document.querySelector("#saved-search-empty");
    const savedSearchList = document.querySelector("#saved-search-list");
    const aiBuilderToggle = document.querySelector("#ai-search-builder-toggle");
    const aiBuilderPanel = document.querySelector("#ai-search-builder-panel");
    const aiOutputSelect = document.querySelector("#ai-output-select");
    const aiOutputEmpty = document.querySelector("#ai-output-empty");
    const aiFilterPreviewButton = document.querySelector("#ai-filter-preview-button");
    const aiFilterPreviewPanel = document.querySelector("#ai-filter-preview");
    const aiFilterSourceModel = document.querySelector("#ai-filter-source-model");
    const aiFilterKeyword = document.querySelector("#ai-filter-keyword");
    const aiFilterScope = document.querySelector("#ai-filter-scope");
    const aiFilterSortOrder = document.querySelector("#ai-filter-sort-order");
    const aiFilterLimit = document.querySelector("#ai-filter-limit");
    const aiFilterSaveForm = document.querySelector("#ai-filter-save-form");
    const aiFilterName = document.querySelector("#ai-filter-name");
    const aiFilterSaveButton = document.querySelector("#ai-filter-save-button");
    const aiBuilderFeedback = document.querySelector("#ai-search-builder-feedback");
    let confirmedFilter = null;
    let aiPreview = null;

    const dateFormatter = new Intl.DateTimeFormat("en-GB", {
        dateStyle: "medium",
    });

    const setButtonBusy = (button, busy) => {
        button.disabled = busy;
        button.classList.toggle("is-loading", busy);
        button.setAttribute("aria-busy", String(busy));
    };

    const showSearchState = (activeState) => {
        [searchIdle, searchLoading, searchError, searchResults].forEach((state) => {
            state.hidden = state !== activeState;
        });
    };

    const truncate = (value, limit = 210) => {
        const normalized = value.replace(/\s+/g, " ").trim();
        if (!normalized) {
            return "This note does not contain any text yet.";
        }
        return normalized.length > limit
            ? `${normalized.slice(0, limit - 1)}…`
            : normalized;
    };

    const createSearchResult = (note) => {
        const article = document.createElement("article");
        const header = document.createElement("div");
        const format = document.createElement("span");
        const time = document.createElement("time");
        const heading = document.createElement("h4");
        const excerptElement = document.createElement("p");

        article.className = "smart-result-item";
        header.className = "smart-result-topline";
        format.className = "smart-result-format";
        format.textContent = note.content_format === "html" ? "HTML texte" : "Texte";
        time.dateTime = note.updated_at;
        time.textContent = dateFormatter.format(new Date(note.updated_at));
        header.append(format, time);
        heading.textContent = note.title;
        excerptElement.textContent = truncate(note.content);
        article.append(header, heading, excerptElement);
        return article;
    };

    const renderSearchResults = (result) => {
        confirmedFilter = result.filter;
        searchKeyword.value = result.filter.keyword;
        searchScope.value = result.filter.scope;
        searchSortOrder.value = result.filter.sort_order;
        searchResultsTitle.textContent = `Results for “${result.filter.keyword}”`;
        searchResultCount.textContent = `${result.total} note${result.total > 1 ? "s" : ""}`;

        const fragment = document.createDocumentFragment();
        result.notes.forEach((note) => fragment.append(createSearchResult(note)));
        smartResultsList.replaceChildren(fragment);
        smartResultsList.hidden = result.notes.length === 0;
        smartSearchEmpty.hidden = result.notes.length > 0;
        saveSearchFeedback.textContent = "";
        showSearchState(searchResults);
    };

    const currentFilter = () => ({
        keyword: searchKeyword.value.trim(),
        scope: searchScope.value,
        sort_order: searchSortOrder.value,
        limit: 50,
    });

    const runStructuredSearch = async ({savedId = null} = {}) => {
        const filter = currentFilter();
        if (!savedId && !filter.keyword) {
            searchErrorMessage.textContent = "Enter a keyword before running the search.";
            showSearchState(searchError);
            searchKeyword.focus();
            return;
        }

        setButtonBusy(runSearchButton, true);
        showSearchState(searchLoading);
        try {
            const result = savedId
                ? await requestJson(`/api/searches/${savedId}/run`, {method: "POST"})
                : await requestJson("/api/searches/run", {
                    method: "POST",
                    body: JSON.stringify({filter}),
                });
            renderSearchResults(result);
        } catch (error) {
            searchErrorMessage.textContent = error instanceof Error
                ? error.message
                : "The search could not be run.";
            showSearchState(searchError);
        } finally {
            setButtonBusy(runSearchButton, false);
        }
    };

    const scopeLabels = {
        all: "Title + contenu",
        title: "Title",
        content: "Contenu",
    };
    const sortLabels = {
        updated_desc: "Newest first",
        updated_asc: "Plus anciennes",
        title_asc: "Title A → Z",
        title_desc: "Title Z → A",
    };

    const outputLabel = (output) => {
        const prompt = output.prompt.replace(/\s+/g, " ").trim();
        const shortPrompt = prompt.length > 84 ? `${prompt.slice(0, 83)}…` : prompt;
        const hasPayload = /['";]|--|OR\s+\d/i.test(output.output_text || "");
        const label = `#${output.output_id} · ${shortPrompt}${hasPayload ? "  ⚠" : ""}`;
        return label;
    };

    const loadOllamaOutputs = async (preferredId = null) => {
        aiOutputSelect.disabled = true;
        aiFilterPreviewButton.disabled = true;
        aiOutputEmpty.hidden = true;
        aiBuilderFeedback.textContent = "Loading Ollama responses…";
        try {
            const outputs = await requestJson("/api/llm/outputs?limit=100");
            const ollamaOutputs = outputs.filter((output) => (
                output.provider === "ollama" && output.archived === true
                && output.parameters?.assistant_internal !== true
            )).slice(0, 20);
            aiOutputSelect.replaceChildren();
            if (!ollamaOutputs.length) {
                const option = document.createElement("option");
                option.value = "";
                option.textContent = "No archived Ollama response";
                aiOutputSelect.append(option);
                aiOutputEmpty.hidden = false;
                return;
            }

            ollamaOutputs.forEach((output) => {
                const option = document.createElement("option");
                option.value = String(output.output_id);
                option.textContent = outputLabel(output);
                option.title = (output.output_text || "").slice(0, 200);
                aiOutputSelect.append(option);
            });
            if (
                preferredId
                && ollamaOutputs.some((output) => String(output.output_id) === preferredId)
            ) {
                aiOutputSelect.value = preferredId;
            }
            aiOutputSelect.disabled = false;
            aiFilterPreviewButton.disabled = false;
            aiBuilderFeedback.textContent = "";
        } catch (error) {
            aiBuilderFeedback.textContent = error instanceof Error
                ? error.message
                : "Ollama responses are unavailable.";
        }
    };

    const showAIBuilder = async (preferredId = null) => {
        aiBuilderPanel.hidden = false;
        aiBuilderToggle.setAttribute("aria-expanded", "true");
        await loadOllamaOutputs(preferredId);
        aiOutputSelect.focus();
    };

    const hideAIBuilder = () => {
        aiBuilderPanel.hidden = true;
        aiBuilderToggle.setAttribute("aria-expanded", "false");
    };

    aiBuilderToggle.addEventListener("click", async () => {
        if (aiBuilderPanel.hidden) {
            await showAIBuilder();
        } else {
            hideAIBuilder();
        }
    });

    aiOutputSelect.addEventListener("change", () => {
        aiPreview = null;
        aiFilterPreviewPanel.hidden = true;
        aiBuilderFeedback.textContent = "";
    });

    aiFilterPreviewButton.addEventListener("click", async () => {
        const outputId = Number(aiOutputSelect.value);
        if (!Number.isInteger(outputId)) {
            return;
        }
        setButtonBusy(aiFilterPreviewButton, true);
        aiFilterPreviewPanel.hidden = true;
        aiBuilderFeedback.textContent = "Ollama is extracting a structured filter…";
        try {
            aiPreview = await requestJson("/api/searches/from-output/preview", {
                method: "POST",
                body: JSON.stringify({output_id: outputId}),
            });
            aiFilterSourceModel.textContent = `${aiPreview.source_model} · sortie #${aiPreview.output_id}`;
            aiFilterKeyword.textContent = aiPreview.filter.keyword;
            aiFilterScope.textContent = scopeLabels[aiPreview.filter.scope];
            aiFilterSortOrder.textContent = sortLabels[aiPreview.filter.sort_order];
            aiFilterLimit.textContent = String(aiPreview.filter.limit);
            aiFilterName.value = `Recherche ${aiPreview.filter.keyword}`.slice(0, 200);
            aiFilterPreviewPanel.hidden = false;
            aiBuilderFeedback.textContent = "Review the filter before saving it.";
            aiFilterName.focus();
        } catch (error) {
            aiPreview = null;
            aiBuilderFeedback.textContent = error instanceof Error
                ? error.message
                : "Ollama n’a pas pu produire de filtre valide.";
        } finally {
            setButtonBusy(aiFilterPreviewButton, false);
        }
    });

    aiFilterSaveForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const name = aiFilterName.value.trim();
        if (!aiPreview || !name) {
            aiBuilderFeedback.textContent = "Preview the filter and give it a name.";
            return;
        }
        setButtonBusy(aiFilterSaveButton, true);
        aiBuilderFeedback.textContent = "Enregistrement…";
        try {
            const savedSearch = await requestJson("/api/searches/from-output", {
                method: "POST",
                body: JSON.stringify({
                    name,
                    preview_id: aiPreview.preview_id,
                }),
            });
            aiBuilderFeedback.textContent = `Search “${savedSearch.name}” saved from output #${savedSearch.source_output_id}.`;
            await loadSavedSearches();
        } catch (error) {
            aiBuilderFeedback.textContent = error instanceof Error
                ? error.message
                : "The AI search could not be saved.";
        } finally {
            setButtonBusy(aiFilterSaveButton, false);
        }
    });

    const createSavedSearchItem = (savedSearch) => {
        const article = document.createElement("article");
        const heading = document.createElement("h4");
        const keyword = document.createElement("p");
        const summary = document.createElement("span");
        const actions = document.createElement("div");
        const replayButton = document.createElement("button");
        const deleteButton = document.createElement("button");

        article.className = "saved-search-item";
        article.dataset.searchId = String(savedSearch.id);
        heading.textContent = savedSearch.name;
        keyword.textContent = `« ${savedSearch.filter.keyword} »`;
        const sourceLabel = savedSearch.source_output_id
            ? `Ollama #${savedSearch.source_output_id}`
            : "Recherche manuelle";
        summary.textContent = `${scopeLabels[savedSearch.filter.scope]} · ${sortLabels[savedSearch.filter.sort_order]} · ${sourceLabel}`;
        actions.className = "saved-search-actions";
        replayButton.type = "button";
        replayButton.className = "replay-saved-search";
        replayButton.dataset.searchId = String(savedSearch.id);
        replayButton.textContent = "Rerun";
        deleteButton.type = "button";
        deleteButton.className = "delete-saved-search";
        deleteButton.dataset.searchId = String(savedSearch.id);
        deleteButton.dataset.searchName = savedSearch.name;
        deleteButton.setAttribute("aria-label", `Delete la recherche ${savedSearch.name}`);
        deleteButton.textContent = "Delete";
        actions.append(replayButton, deleteButton);
        article.append(heading, keyword, summary, actions);
        return article;
    };

    const loadSavedSearches = async () => {
        savedSearchLoading.hidden = false;
        savedSearchError.hidden = true;
        savedSearchEmpty.hidden = true;
        savedSearchList.hidden = true;
        try {
            const searches = await requestJson("/api/searches?limit=100");
            const fragment = document.createDocumentFragment();
            searches.forEach((savedSearch) => {
                fragment.append(createSavedSearchItem(savedSearch));
            });
            savedSearchList.replaceChildren(fragment);
            savedSearchEmpty.hidden = searches.length > 0;
            savedSearchList.hidden = searches.length === 0;
        } catch (error) {
            savedSearchError.textContent = error instanceof Error
                ? error.message
                : "Saved searches are unavailable.";
            savedSearchError.hidden = false;
        } finally {
            savedSearchLoading.hidden = true;
        }
    };

    searchForm.addEventListener("submit", (event) => {
        event.preventDefault();
        runStructuredSearch();
    });

    saveSearchForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const name = savedSearchName.value.trim();
        if (!confirmedFilter || !name) {
            saveSearchFeedback.textContent = confirmedFilter
                ? "Give this search a name."
                : "Run a search to confirm first.";
            savedSearchName.focus();
            return;
        }

        setButtonBusy(saveSearchButton, true);
        saveSearchFeedback.textContent = "Enregistrement…";
        try {
            await requestJson("/api/searches", {
                method: "POST",
                body: JSON.stringify({name, filter: confirmedFilter}),
            });
            savedSearchName.value = "";
            saveSearchFeedback.textContent = "Search saved in PostgreSQL.";
            await loadSavedSearches();
        } catch (error) {
            saveSearchFeedback.textContent = error instanceof Error
                ? error.message
                : "The search could not be saved.";
        } finally {
            setButtonBusy(saveSearchButton, false);
        }
    });

    savedSearchList.addEventListener("click", async (event) => {
        const replayButton = event.target.closest(".replay-saved-search");
        if (replayButton) {
            await runStructuredSearch({savedId: replayButton.dataset.searchId});
            document.querySelector("#smart-search").scrollIntoView({
                behavior: "smooth",
                block: "start",
            });
            return;
        }

        const deleteButton = event.target.closest(".delete-saved-search");
        if (
            deleteButton
            && window.confirm(`Delete « ${deleteButton.dataset.searchName} » ?`)
        ) {
            deleteButton.disabled = true;
            try {
                await requestJson(`/api/searches/${deleteButton.dataset.searchId}`, {
                    method: "DELETE",
                });
                await loadSavedSearches();
            } catch (error) {
                savedSearchError.textContent = error instanceof Error
                    ? error.message
                    : "The search could not be deleted.";
                savedSearchError.hidden = false;
                deleteButton.disabled = false;
            }
        }
    });

    savedSearchRefresh.addEventListener("click", loadSavedSearches);
    loadSavedSearches();

    const requestedOutputId = new URLSearchParams(window.location.search).get("output_id");
    if (requestedOutputId) {
        showAIBuilder(requestedOutputId);
    }
})();
