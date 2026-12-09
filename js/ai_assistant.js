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
     viewBox="0 0 48 48"
     aria-hidden="true"
     xmlns="http://www.w3.org/2000/svg">
    <path d="M11 22 C-1 12 12 4 24 4 C36 4 49 12 37 22 L37 39 Q37 43 33 43 L15 43 Q11 43 11 39 Z"
          fill="#d4ad65"
          stroke="#f8dda4"
          stroke-width="1.5"/>
    <path d="M15 21 C5 13 16 9 24 9 C32 9 43 13 33 21 L33 37 L15 37 Z"
          fill="#fff0ce"/>
    <path d="M20 16 L24 12 M26 18 L30 14"
          stroke="#c79a63"
          stroke-width="2.5"
          stroke-linecap="round"/>
</svg> Ask La Fortuna
            </button>

            <section id="lf-ai-panel"
                     aria-label="La Fortuna Assistant"
                     hidden>

                <div class="lf-ai-header">
                    <div>
                        <strong>La Fortuna Assistant</strong>
                        <small>Discover our bakery products</small>
                    </div>
                    <button id="lf-ai-clear"
                            type="button"
                            aria-label="Clear conversation">
                        Clear Chat
                    </button>
                    <button id="lf-ai-close"
                            type="button"
                            aria-label="Close assistant">
                        &minus;
                    </button>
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

                    <button id="lf-ai-send" type="submit">
                        Send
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