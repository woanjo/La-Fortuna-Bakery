(() => {
    "use strict";

    const API_BASE = "http://127.0.0.1:5000";

    function initializeAssistant() {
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
                    Catalog assistant - Prototype mode
                </div>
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

        let busy = false;

        function scrollToBottom() {
            messages.scrollTop = messages.scrollHeight;
        }

        function addMessage(text, role = "assistant") {
            const bubble = document.createElement("div");

            bubble.className = "lf-ai-message " + role;
            bubble.textContent = text;

            messages.appendChild(bubble);
            scrollToBottom();

            return bubble;
        }

        function addProduct(item) {
            const product = item.product;

            if (!product) return;

            const card = document.createElement("article");
            card.className = "lf-ai-product";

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
        }

        function openAssistant() {
            panel.hidden = false;
            toggle.hidden = true;
            toggle.setAttribute("aria-expanded", "true");
            input.focus();
            scrollToBottom();
        }

        function closeAssistant() {
            panel.hidden = true;
            toggle.hidden = false;
            toggle.setAttribute("aria-expanded", "false");
            toggle.focus();
        }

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

            if (!message || busy || message.length > 500) {
                return;
            }

            busy = true;
            send.disabled = true;
            input.disabled = true;

            addMessage(message, "user");
            input.value = "";

            const loading = addMessage(
                "Checking our bakery catalog..."
            );

            const controller = new AbortController();

            const timeout = setTimeout(
                () => controller.abort(),
                20000
            );

            try {
                const response = await fetch(
                    API_BASE + "/api/ai/chat",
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

                const data = await response.json();

                if (!response.ok || data.status !== "success") {
                    throw new Error(
                        data.message || "Request failed."
                    );
                }

                loading.remove();

                const recommendations =
                    data.recommendations || [];

                if (recommendations.length > 0) {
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

                status.textContent =
                    data.mode === "ai"
                        ? "AI-assisted product selection"
                        : data.mode === "safety"
                        ? "General product information only"
                        : "Catalog assistant - Prototype mode";

            } catch (error) {
                loading.remove();

                addMessage(
                    "The assistant is temporarily unavailable. Please try again.",
                    "error"
                );

                status.textContent = "Connection unavailable";

            } finally {
                clearTimeout(timeout);
                busy = false;
                send.disabled = false;
                input.disabled = false;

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

        addMessage(
            "Welcome to La Fortuna Bakeshop! Ask me about our breads, pastries, ingredients and flavors. Please do not enter private or medical information."
        );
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
