(function () {
    const assistantShell = document.querySelector(".ai-assistant-shell");
    if (!assistantShell) {
        return;
    }

    const toggleButton = assistantShell.querySelector(".ai-assistant-toggle");
    const closeButton = assistantShell.querySelector(".ai-assistant-close");
    const showButton = document.querySelector(".ai-assistant-show");
    const panel = assistantShell.querySelector(".ai-assistant-panel");
    const form = assistantShell.querySelector(".ai-assistant-form");
    const input = assistantShell.querySelector('input[name="message"]');
    const log = assistantShell.querySelector(".ai-assistant-log");
    const suggestions = assistantShell.querySelector(".ai-assistant-suggestions");
    const endpoint = assistantShell.dataset.endpoint;
    const trekId = assistantShell.dataset.trekId;

    let isLoading = false;
    let isHidden = localStorage.getItem('aiAssistantHidden') === 'true';

    // Initialize hidden state
    setHiddenState(isHidden);

    function setOpenState(isOpen) {
        assistantShell.classList.toggle("is-open", isOpen);
        panel.hidden = !isOpen;
        toggleButton.setAttribute("aria-expanded", String(isOpen));
        if (isOpen) {
            input.focus();
        }
    }

    function setHiddenState(hidden) {
        isHidden = hidden;
        assistantShell.classList.toggle("is-hidden", hidden);
        localStorage.setItem('aiAssistantHidden', String(hidden));
        if (hidden) {
            setOpenState(false);
        }
    }

    function scrollLogToBottom() {
        log.scrollTop = log.scrollHeight;
    }

    function appendMessage(role, text) {
        const article = document.createElement("article");
        article.className = `ai-message ai-message-${role}`;

        const paragraph = document.createElement("p");
        paragraph.textContent = text;

        article.appendChild(paragraph);
        log.appendChild(article);
        scrollLogToBottom();
        return article;
    }

    function renderResults(treks) {
        const existingResults = assistantShell.querySelector(".ai-assistant-results");
        if (existingResults) {
            existingResults.remove();
        }

        if (!treks || !treks.length) {
            return;
        }

        const results = document.createElement("div");
        results.className = "ai-assistant-results";

        treks.forEach((trek) => {
            const card = document.createElement("article");
            card.className = "ai-result-card";

            const title = document.createElement("strong");
            title.textContent = trek.name;

            const meta = document.createElement("p");
            meta.className = "ai-result-meta";
            meta.textContent = trek.meta;

            const reason = document.createElement("p");
            reason.className = "small-detail mb-2";
            reason.textContent = trek.reason;

            const link = document.createElement("a");
            link.className = "ai-result-link";
            link.href = trek.url;
            link.textContent = "Open trek";

            card.appendChild(title);
            card.appendChild(meta);
            card.appendChild(reason);
            card.appendChild(link);
            results.appendChild(card);
        });

        suggestions.after(results);
    }

    function renderSuggestions(items) {
        if (!items || !items.length) {
            return;
        }

        suggestions.innerHTML = "";
        items.slice(0, 3).forEach((item) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "ai-chip-button";
            button.dataset.prompt = item;
            button.textContent = item;
            suggestions.appendChild(button);
        });
    }

    async function sendPrompt(message) {
        if (!message || isLoading) {
            return;
        }

        isLoading = true;
        setOpenState(true);
        appendMessage("user", message);
        input.value = "";
        input.disabled = true;

        const pendingMessage = appendMessage("bot", "Thinking through the best fit...");

        try {
            const requestUrl = new URL(endpoint, window.location.origin);
            requestUrl.searchParams.set("message", message);
            if (trekId) {
                requestUrl.searchParams.set("trek_id", trekId);
            }

            const response = await fetch(requestUrl, {
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            if (!response.ok) {
                throw new Error("Assistant request failed");
            }

            const data = await response.json();
            pendingMessage.remove();
            appendMessage("bot", data.reply || "I found a few helpful options.");
            renderResults(data.treks || []);
            renderSuggestions(data.suggestions || []);
        } catch (error) {
            pendingMessage.querySelector("p").textContent =
                "I hit a small issue reaching the assistant. Please try again in a moment.";
            renderResults([]);
        } finally {
            isLoading = false;
            input.disabled = false;
            input.focus();
        }
    }

    toggleButton.addEventListener("click", function () {
        setOpenState(panel.hidden);
    });

    closeButton.addEventListener("click", function () {
        setHiddenState(true);
    });

    showButton.addEventListener("click", function () {
        setHiddenState(false);
    });

    suggestions.addEventListener("click", function (event) {
        const button = event.target.closest("[data-prompt]");
        if (!button) {
            return;
        }

        sendPrompt(button.dataset.prompt);
    });

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        sendPrompt(input.value.trim());
    });
})();
