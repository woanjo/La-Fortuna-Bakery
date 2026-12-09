(() => {
    "use strict";

    const { base, resolveOrigin } = window.LaFortunaAPI;
    const override = document.currentScript?.dataset.apiBase;
    const apiBase = override === undefined ? base : resolveOrigin(override);

    const HISTORY_KEY = "lf_ai_history_v2";
    const LEGACY_HISTORY_KEY = "lf_ai_history_v1";
    const OPEN_KEY = "lf_ai_open_v1";
    const LOGOUT_KEY = "lf_ai_logout_event";
    const MAX_HISTORY = 40;

    async function initializeAssistant() {
        if (document.getElementById("lf-ai-widget")) return;

        const widget = document.createElement("div");
        widget.id = "lf-ai-widget";

        widget.innerHTML = `
            <button id="lf-ai-toggle"
                    type="button"
                    aria-expanded="false"
                    aria-controls="lf-ai-panel">
                <svg class="lf-ai-bread-icon"
                     viewBox="0 0 24 24"
                     fill="none"
                     stroke="currentColor"
                     stroke-width="1.9"
                     stroke-linecap="round"
                     stroke-linejoin="round"
                     aria-hidden="true">
                    <path d="M4 13a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-4z"
                          fill="#f8dda4"
                          fill-opacity="0.22"/>
                    <path d="M9 10l1 3"/>
                    <path d="M12 9.5V13"/>
                    <path d="M15 10l-1 3"/>
                    <path d="M19 3v3M17.5 4.5h3" stroke="#f4d28b"/>
                </svg>
                <span>Ask La Fortuna</span>
            </button>

            <section id="lf-ai-panel"
                     aria-label="La Fortuna Assistant"
                     hidden>

                <div class="lf-ai-header">
                    <div class="lf-ai-title-group">
                        <span class="lf-ai-header-badge" aria-hidden="true">
                            <svg viewBox="0 0 24 24"
                                 fill="none"
                                 stroke="currentColor"
                                 stroke-width="1.9"
                                 stroke-linecap="round"
                                 stroke-linejoin="round">
                                <path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"/>
                                <path d="M19 16l.9 2.1L22 19l-2.1.9L19 22l-.9-2.1L16 19l2.1-.9L19 16z"/>
                            </svg>
                        </span>
                        <div>
                            <strong>La Fortuna Assistant</strong>
                            <small>Discover our bakery products</small>
                        </div>
                    </div>

                    <div class="lf-ai-header-actions">
                        <button id="lf-ai-clear"
                                type="button"
                                aria-label="Clear conversation"
                                title="Clear conversation">
                            <svg class="lf-ai-icon"
                                 viewBox="0 0 24 24"
                                 fill="none"
                                 stroke="currentColor"
                                 stroke-width="2"
                                 stroke-linecap="round"
                                 stroke-linejoin="round"
                                 aria-hidden="true">
                                <polyline points="3 6 5 6 21 6"/>
                                <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>
                                <path d="M10 11v6M14 11v6"/>
                                <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>
                            </svg>
                            <span>Clear</span>
                        </button>
                        <button id="lf-ai-close"
                                type="button"
                                aria-label="Minimize assistant"
                                title="Minimize assistant">
                            <svg class="lf-ai-icon"
                                 viewBox="0 0 24 24"
                                 fill="none"
                                 stroke="currentColor"
                                 stroke-width="2.2"
                                 stroke-linecap="round"
                                 stroke-linejoin="round"
                                 aria-hidden="true">
                                <polyline points="6 9 12 15 18 9"/>
                            </svg>
                        </button>
                    </div>
                </div>

                <div id="lf-ai-messages"
                     role="log"
                     aria-live="polite">
                </div>

                <div class="lf-ai-prompts">
                    <button type="button"
                            data-prompt="Recommend something soft and sweet">
                        Soft and sweet
                    </button>
                    <button type="button"
                            data-prompt="Recommend something with mung bean filling">
                        Mung bean filling
                    </button>
                    <button type="button"
                            data-prompt="Show me your pastries">
                        Explore pastries
                    </button>
                </div>

                <form id="lf-ai-form">
                    <input id="lf-ai-input"
                           type="text"
                           maxlength="500"
                           autocomplete="off"
                           aria-label="Your bakery question"
                           placeholder="Ask about our products..."
                           required>

                    <button id="lf-ai-send" type="submit" aria-label="Send message">
                        <span>Send</span>
                        <svg class="lf-ai-icon"
                             viewBox="0 0 24 24"
                             fill="none"
                             stroke="currentColor"
                             stroke-width="2"
                             stroke-linecap="round"
                             stroke-linejoin="round"
                             aria-hidden="true">
                            <line x1="22" y1="2" x2="11" y2="13"/>
                            <polygon points="22 2 15 22 11 13 2 9 22 2"/>
                        </svg>
                    </button>
                </form>

                <div id="lf-ai-status" role="status">
                    Local catalog assistance
                </div>
                <div id="lf-ai-allowance" role="status"></div>
            </section>
        `;

        document.body.appendChild(widget);

        const toggle = widget.querySelector("#lf-ai-toggle");
        const panel = widget.querySelector("#lf-ai-panel");
        const close = widget.querySelector("#lf-ai-close");
        const messages = widget.querySelector("#lf-ai-messages");
        const form = widget.querySelector("#lf-ai-form");
        const input = widget.querySelector("#lf-ai-input");
        const send = widget.querySelector("#lf-ai-send");
        const status = widget.querySelector("#lf-ai-status");
        const allowance = widget.querySelector("#lf-ai-allowance");

        let busy = false;
        let sessionId = null;
        let history = [];
        let historyEnabled = false;
        let sessionInvalidated = false;
        let activeController = null;
        let generation = 0;
        let allowanceVersion = 0;
        let revalidating = false;
        let cooldownUntil = 0;
        let cooldownTimer = null;

        const clear = widget.querySelector("#lf-ai-clear");

        const welcome =
            "Welcome to La Fortuna Bakeshop! Ask me about our bakery, flagship location, breads, pastries, or ingredients. Please do not enter private or medical information.";

        function persistHistory() {
            if (!historyEnabled || !sessionId) return;

            try {
                sessionStorage.setItem(
                    HISTORY_KEY,
                    JSON.stringify({
                        sessionId,
                        status: status.textContent,
                        items: history.slice(-MAX_HISTORY)
                    })
                );
            } catch (error) {
                historyEnabled = false;
            }
        }

        function saveOpenState(isOpen) {
            if (!sessionId) return;

            try {
                if (isOpen) {
                    sessionStorage.setItem(
                        OPEN_KEY,
                        JSON.stringify({ sessionId, open: true })
                    );
                } else {
                    sessionStorage.removeItem(OPEN_KEY);
                }
            } catch (error) {
                // Storage may be disabled by the browser.
            }
        }

        function wasOpenInSession() {
            if (!sessionId) return false;

            try {
                const raw = sessionStorage.getItem(OPEN_KEY);
                if (!raw) return false;
                const saved = JSON.parse(raw);
                return saved?.sessionId === sessionId && saved?.open === true;
            } catch (error) {
                return false;
            }
        }

        function removeHistory() {
            history = [];

            try {
                sessionStorage.removeItem(HISTORY_KEY);
                sessionStorage.removeItem(LEGACY_HISTORY_KEY);
            } catch (error) {
                // Storage may be disabled by the browser.
            }
        }

        function updateRequestControls() {
            const blocked =
                busy ||
                revalidating ||
                sessionInvalidated ||
                !sessionId ||
                Date.now() < cooldownUntil;

            send.disabled = blocked;
            input.disabled = blocked;

            widget.querySelectorAll("[data-prompt]")
                .forEach(button => {
                    button.disabled = blocked;
                });

            clear.disabled =
                busy || sessionInvalidated;
        }

        function stopCooldown() {
            if (cooldownTimer !== null) {
                clearInterval(cooldownTimer);
                cooldownTimer = null;
            }

            cooldownUntil = 0;
        }

        function startCooldown(seconds) {
            stopCooldown();

            const value = Number(seconds);

            const duration =
                Number.isFinite(value) && value > 0
                    ? Math.min(3600, Math.ceil(value))
                    : 60;

            cooldownUntil =
                Date.now() + duration * 1000;

            function tick() {
                if (sessionInvalidated) {
                    stopCooldown();
                    return;
                }

                const remaining = Math.max(
                    0,
                    Math.ceil(
                        (cooldownUntil - Date.now()) / 1000
                    )
                );

                if (remaining === 0) {
                    stopCooldown();

                    status.textContent =
                        "Ready to accept requests";

                    updateRequestControls();
                    return;
                }

                status.textContent =
                    "Please wait " + remaining +
                    " seconds before trying again.";

                updateRequestControls();
            }

            cooldownTimer = setInterval(tick, 1000);
            tick();
        }

        function invalidateSession() {
            generation += 1;
            sessionInvalidated = true;
            stopCooldown();
            historyEnabled = false;

            if (activeController) {
                activeController.abort();
                activeController = null;
            }

            removeHistory();
            saveOpenState(false);
            sessionId = null;

            messages.replaceChildren();
            input.value = "";
            allowance.textContent = "";

            panel.hidden = true;
            toggle.hidden = true;

            send.disabled = true;
            input.disabled = true;
            clear.disabled = true;
            toggle.disabled = true;

            status.textContent = "Session unavailable";
        }

        window.addEventListener(
            "lf-ai-logout",
            invalidateSession
        );

        window.addEventListener("storage", event => {
            if (
                event.key === LOGOUT_KEY &&
                event.newValue !== null
            ) {
                invalidateSession();
            }
        });

        async function verifyCustomer() {
            if (sessionInvalidated) return null;

            const controller = new AbortController();

            const timeout = setTimeout(
                () => controller.abort(),
                10000
            );

            try {
                const response = await fetch(
                    apiBase + "/api/auth/user/me",
                    {
                        credentials: "include",
                        cache: "no-store",
                        signal: controller.signal
                    }
                );

                if (!response.ok) return null;

                const data = await response.json();

                if (
                    data.status !== "success" ||
                    data.user?.role !== "customer" ||
                    !Number.isInteger(data.user?.id) ||
                    typeof data.ai_session_id !== "string" ||
                    data.ai_session_id.length < 32
                ) {
                    return null;
                }

                return sessionInvalidated
                    ? null
                    : data.ai_session_id;

            } catch (error) {
                return null;
            } finally {
                clearTimeout(timeout);
            }
        }

        function restoreHistory() {
            try {
                sessionStorage.removeItem(LEGACY_HISTORY_KEY);

                const raw = sessionStorage.getItem(HISTORY_KEY);

                if (!raw) return;

                const saved = JSON.parse(raw);

                if (
                    saved.sessionId !== sessionId ||
                    !Array.isArray(saved.items)
                ) {
                    removeHistory();
                    return;
                }

                history = saved.items.filter(item =>
                    item &&
                    typeof item === "object" &&
                    (
                        (item.type === "message" && typeof item.text === "string") ||
                        (item.type === "product" && item.product && typeof item.product === "object")
                    )
                ).slice(-MAX_HISTORY);

                history.forEach(item => {
                    if (item.type === "message") {
                        const role = ["user", "assistant", "error"].includes(item.role)
                            ? item.role
                            : "assistant";
                        addMessage(item.text, role, { persist: false });
                    } else if (item.type === "product") {
                        addProduct({ product: item.product }, { persist: false });
                    }
                });

                if (typeof saved.status === "string" && saved.status.trim()) {
                    status.textContent = saved.status;
                }

            } catch (error) {
                removeHistory();
            }
        }

        clear.addEventListener("click", () => {
            if (busy) return;

            removeHistory();
            messages.replaceChildren();
            addMessage(welcome, "assistant", { persist: false });

            status.textContent = "Conversation cleared";
        });

        function scrollToBottom() {
            messages.scrollTop = messages.scrollHeight;
        }

        function addMessage(text, role = "assistant", options = {}) {
            const bubble = document.createElement("div");

            bubble.className = "lf-ai-message " + role;
            bubble.textContent = text;

            messages.appendChild(bubble);
            scrollToBottom();

            if (options.persist !== false && historyEnabled && sessionId) {
                history.push({ type: "message", role, text });
                history = history.slice(-MAX_HISTORY);
                persistHistory();
            }

            return bubble;
        }

        function addProduct(item, options = {}) {
            const product = item.product;

            if (!product) return;

            const card = document.createElement("article");
            card.className = "lf-ai-product";

            const photo = document.createElement("img");
            photo.className = "lf-ai-product-image";
            photo.alt = "";
            window.LaFortunaAPI.productImages.bind(photo, product);
            card.appendChild(photo);

            const title = document.createElement("strong");
            title.textContent = product.name || "Bakery product";
            card.appendChild(title);

            function addLine(label, value) {
                const line = document.createElement("p");
                line.textContent = label + value;
                card.appendChild(line);
            }

            addLine("", product.desc || product.sub || "");

            addLine(
                "Ingredients: ",
                (product.ingredients || []).join(", ") ||
                "Not recorded"
            );

            addLine(
                "Recorded allergens: ",
                (product.allergens || []).join(", ") ||
                "Not listed; safety is not established"
            );

            addLine(
                "Cross-contact: ",
                product.cross || "Information unavailable"
            );

            messages.appendChild(card);
            scrollToBottom();

            if (options.persist !== false && historyEnabled && sessionId) {
                history.push({ type: "product", product });
                history = history.slice(-MAX_HISTORY);
                persistHistory();
            }
        }

        function showAllowance(daily) {
            const labels = {
                available: "External AI available for eligible catalog prompts.",
                disabled: "External AI is off. Local catalog assistance is available.",
                unavailable: "External AI is unavailable. Local catalog assistance is available.",
                customer_limit: "You reached your daily external AI limit. Local catalog assistance is available.",
                global_limit: "The bakery reached its daily external AI limit. Local catalog assistance is available.",
            };
            const flag = daily?.status;
            const label = Object.hasOwn(labels, flag) ? labels[flag] : labels.unavailable;
            const count = Number.isInteger(daily?.remaining)
                ? ` ${daily.remaining} of ${daily.daily_limit} left today. Resets at midnight Manila time.`
                : "";
            allowance.textContent = label + count;
        }

        async function refreshAllowance() {
            const requestGeneration = generation;
            const version = ++allowanceVersion;
            let daily;
            try {
                const response = await fetch(apiBase + "/api/ai/usage", {
                    credentials: "include",
                    cache: "no-store",
                    signal: AbortSignal.timeout(10000),
                });
                if (response.ok) {
                    daily = (await response.json()).daily_ai;
                }
            } catch {
                // Catalog assistance stays available if the allowance cannot be read.
            }
            if (requestGeneration === generation && version === allowanceVersion && !sessionInvalidated) {
                showAllowance(daily);
            }
        }

        function openAssistant() {
            if (
                sessionInvalidated ||
                !sessionId
            ) {
                return;
            }

            panel.hidden = false;
            toggle.hidden = true;
            toggle.setAttribute("aria-expanded", "true");
            saveOpenState(true);
            refreshAllowance();

            if (!input.disabled) input.focus();

            scrollToBottom();
            revalidateVisibleSession();
        }

        function closeAssistant() {
            panel.hidden = true;
            toggle.hidden = false;
            toggle.setAttribute("aria-expanded", "false");
            saveOpenState(false);
            toggle.focus();
        }

        async function revalidateVisibleSession() {
            if (
                sessionInvalidated ||
                revalidating ||
                !sessionId
            ) {
                return false;
            }

            const verificationGeneration = generation;

            revalidating = true;
            toggle.disabled = true;
            updateRequestControls();

            try {
                const verified = await verifyCustomer();

                if (
                    sessionInvalidated ||
                    verificationGeneration !== generation
                ) {
                    return false;
                }

                if (
                    verified === null ||
                    verified !== sessionId
                ) {
                    invalidateSession();
                    return false;
                }

                return true;

            } finally {
                revalidating = false;

                if (
                    !sessionInvalidated &&
                    verificationGeneration === generation
                ) {
                    toggle.disabled = false;
                    updateRequestControls();
                }
            }
        }

        document.addEventListener(
            "visibilitychange",
            () => {
                if (!document.hidden && !sessionInvalidated && sessionId) {
                    revalidateVisibleSession();
                }
            }
        );

        window.addEventListener("pagehide", event => {
            if (event.persisted) {
                generation += 1;

                if (activeController) {
                    activeController.abort();
                    activeController = null;
                }

                busy = false;
                revalidating = false;
                input.value = "";
            }
        });

        window.addEventListener("pageshow", event => {
            if (event.persisted && !sessionInvalidated) {
                messages.replaceChildren();
                addMessage(welcome, "assistant", { persist: false });
                restoreHistory();
                revalidateVisibleSession();
            }
        });

        toggle.addEventListener("click", openAssistant);
        close.addEventListener("click", closeAssistant);

        panel.addEventListener("keydown", event => {
            if (event.key === "Escape") {
                event.stopPropagation();
                closeAssistant();
            }
        });

        async function askAssistant(message) {
            message = message.trim();

            if (
                !message ||
                busy ||
                revalidating ||
                sessionInvalidated ||
                !sessionId ||
                Date.now() < cooldownUntil ||
                message.length > 500
            ) {
                return;
            }

            const requestGeneration = generation;

            busy = true;
            updateRequestControls();

            const verifiedSession = await verifyCustomer();

            if (
                sessionInvalidated ||
                requestGeneration !== generation
            ) {
                return;
            }

            if (
                verifiedSession === null ||
                verifiedSession !== sessionId
            ) {
                invalidateSession();
                return;
            }

            addMessage(message, "user");
            input.value = "";

            const loading = addMessage(
                "Checking our bakery catalog...",
                "assistant",
                { persist: false }
            );

            const controller = new AbortController();
            activeController = controller;

            const timeout = setTimeout(
                () => controller.abort(),
                20000
            );

            try {
                const response = await fetch(
                    apiBase + "/api/ai/chat",
                    {
                        method: "POST",
                        credentials: "include",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({ message }),
                        signal: controller.signal
                    }
                );

                if (
                    sessionInvalidated ||
                    requestGeneration !== generation
                ) {
                    return;
                }

                if (response.status === 401) {
                    invalidateSession();
                    return;
                }

                if (response.status === 429) {
                    let rateData = {};

                    try {
                        rateData = await response.json();
                    } catch (error) {
                        // Use the default retry interval.
                    }

                    const currentSession =
                        await verifyCustomer();

                    if (
                        sessionInvalidated ||
                        requestGeneration !== generation
                    ) {
                        return;
                    }

                    if (
                        currentSession === null ||
                        currentSession !== sessionId
                    ) {
                        invalidateSession();
                        return;
                    }

                    loading.remove();

                    addMessage(
                        "You have reached the temporary " +
                        "assistant request limit. " +
                        "Please try again shortly."
                    );

                    startCooldown(
                        rateData?.retry_after ||
                        response.headers.get("Retry-After") ||
                        60
                    );

                    return;
                }

                const data = await response.json();

                if (
                    sessionInvalidated ||
                    requestGeneration !== generation
                ) {
                    return;
                }

                if (!response.ok || data.status !== "success") {
                    throw new Error(
                        data.message || "Request failed."
                    );
                }

                const currentSession = await verifyCustomer();

                if (
                    sessionInvalidated ||
                    requestGeneration !== generation
                ) {
                    return;
                }

                if (
                    currentSession === null ||
                    currentSession !== sessionId
                ) {
                    invalidateSession();
                    return;
                }

                loading.remove();

                const recommendations =
                    data.recommendations || [];

                const catalogProducts = data.catalog_products || [];
                if (catalogProducts.length > 0) {
                    addMessage(data.reply.split("\n", 1)[0]);
                    catalogProducts.forEach(product => addProduct({ product }));
                } else if (recommendations.length > 0) {
                    addMessage(
                        "Here are options from our current catalog."
                    );

                    recommendations.forEach(addProduct);

                    addMessage(
                        "Confirm allergen and cross-contact information with the bakery."
                    );
                } else {
                    addMessage(
                        data.reply || "No products found."
                    );
                }

                allowanceVersion += 1;
                showAllowance(data.daily_ai);

                status.textContent =
                    data.mode === "knowledge"
                        ? "La Fortuna bakery information"
                        : data.mode === "catalog"
                        ? "General catalog information"
                        : data.mode === "ai"
                        ? "AI-assisted product selection"
                        : data.mode === "safety"
                        ? "General product information only"
                        : data.mode === "scope"
                        ? "La Fortuna catalog help"
                        : "Local catalog assistance";

                persistHistory();

            } catch (error) {
                if (
                    sessionInvalidated ||
                    requestGeneration !== generation
                ) {
                    return;
                }

                loading.remove();

                addMessage(
                    "The assistant is temporarily unavailable. Please try again.",
                    "error"
                );

                status.textContent = "Connection unavailable";
                persistHistory();

            } finally {
                clearTimeout(timeout);

                if (activeController === controller) {
                    activeController = null;
                }

                if (
                    sessionInvalidated ||
                    requestGeneration !== generation
                ) {
                    return;
                }

                busy = false;
                updateRequestControls();

                if (!panel.hidden) input.focus();

                scrollToBottom();
            }
        }

        form.addEventListener("submit", event => {
            event.preventDefault();
            askAssistant(input.value);
        });

        widget.querySelectorAll("[data-prompt]")
            .forEach(button => {
                button.addEventListener("click", () => {
                    askAssistant(button.dataset.prompt);
                });
            });

        toggle.disabled = true;

        sessionId = await verifyCustomer();

        if (
            sessionInvalidated ||
            sessionId === null
        ) {
            removeHistory();
            saveOpenState(false);
            widget.remove();
            return;
        }

        historyEnabled = true;

        addMessage(welcome, "assistant", { persist: false });
        restoreHistory();

        toggle.disabled = false;
        updateRequestControls();

        if (wasOpenInSession()) {
            panel.hidden = false;
            toggle.hidden = true;
            toggle.setAttribute("aria-expanded", "true");
            refreshAllowance();
            scrollToBottom();
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            initializeAssistant
        );
    } else {
        initializeAssistant();
    }
})();