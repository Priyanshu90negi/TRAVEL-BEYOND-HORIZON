(function () {
    const trekInput = document.querySelector('input[name="trek"]');
    if (!trekInput) {
        return;
    }

    const root = trekInput.closest('.autocomplete-root');
    if (!root) {
        return;
    }

    const suggestionsContainer = root.querySelector('.autocomplete-suggestions');
    if (!suggestionsContainer) {
        return;
    }

    let activeIndex = -1;
    let suggestions = [];
    let debounceTimeout = null;

    function hideSuggestions() {
        suggestionsContainer.hidden = true;
        suggestionsContainer.innerHTML = '';
        activeIndex = -1;
        suggestions = [];
    }

    function selectSuggestion(index) {
        if (index < 0 || index >= suggestions.length) {
            return;
        }
        const item = suggestions[index];
        trekInput.value = item.value;
        window.location.href = item.url;
    }

    function renderSuggestions(items) {
        suggestionsContainer.innerHTML = '';
        if (!items.length) {
            hideSuggestions();
            return;
        }

        suggestions = items;
        activeIndex = -1;

        items.forEach((item, index) => {
            const row = document.createElement('button');
            row.type = 'button';
            row.className = 'autocomplete-suggestion';
            row.innerHTML = `<strong>${item.value}</strong><small>${item.label}</small>`;
            row.addEventListener('click', function () {
                selectSuggestion(index);
            });
            suggestionsContainer.appendChild(row);
        });

        suggestionsContainer.hidden = false;
    }

    function fetchSuggestions(query) {
        const url = `/treks/suggest/?q=${encodeURIComponent(query)}`;
        fetch(url)
            .then((response) => response.json())
            .then((data) => {
                if (data && Array.isArray(data.suggestions)) {
                    renderSuggestions(data.suggestions);
                }
            })
            .catch(() => {
                hideSuggestions();
            });
    }

    trekInput.addEventListener('input', function () {
        const query = trekInput.value.trim();
        if (debounceTimeout) {
            clearTimeout(debounceTimeout);
        }

        if (!query) {
            hideSuggestions();
            return;
        }

        debounceTimeout = setTimeout(function () {
            fetchSuggestions(query);
        }, 220);
    });

    trekInput.addEventListener('keydown', function (event) {
        const suggestionButtons = Array.from(suggestionsContainer.querySelectorAll('.autocomplete-suggestion'));
        if (!suggestionButtons.length || suggestionsContainer.hidden) {
            return;
        }

        if (event.key === 'ArrowDown') {
            event.preventDefault();
            activeIndex = Math.min(activeIndex + 1, suggestionButtons.length - 1);
            suggestionButtons.forEach((button, index) => {
                button.classList.toggle('is-active', index === activeIndex);
            });
        } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            activeIndex = Math.max(activeIndex - 1, 0);
            suggestionButtons.forEach((button, index) => {
                button.classList.toggle('is-active', index === activeIndex);
            });
        } else if (event.key === 'Enter') {
            if (activeIndex >= 0 && activeIndex < suggestions.length) {
                event.preventDefault();
                selectSuggestion(activeIndex);
            }
        } else if (event.key === 'Escape') {
            hideSuggestions();
        }
    });

    document.addEventListener('click', function (event) {
        if (!root.contains(event.target)) {
            hideSuggestions();
        }
    });
})();