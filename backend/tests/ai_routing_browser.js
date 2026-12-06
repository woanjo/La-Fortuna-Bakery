const realFetch = window.fetch.bind(window);
let lastChat;
window.fetch = async (url, options) => {
    const response = await realFetch(url, options);
    if (String(url).endsWith("/api/ai/chat")) {
        lastChat = { status: response.status, body: await response.clone().json() };
    }
    return response;
};

const element = id => document.getElementById("lf-ai-" + id);
const productNames = ["", "Special Ensaymada", "Hopia Mongo", "Pan de Suelo"];
const assert = (condition, message) => {
    if (!condition) throw new Error(message);
};

async function waitFor(condition, message) {
    for (let attempt = 0; attempt < 250; attempt++) {
        if (condition()) return;
        await new Promise(resolve => setTimeout(resolve, 20));
    }
    throw new Error(message);
}

async function openWidget(profile) {
    const login = await realFetch("/api/auth/user/login", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier: profile, password: fixture.password }),
    });
    assert(login.ok, profile + ": login failed");
    const script = document.createElement("script");
    script.src = "/js/ai_assistant.js";
    script.dataset.apiBase = "";
    document.body.appendChild(script);
    await waitFor(() => element("toggle") && !element("toggle").disabled, profile + ": widget did not start");
    element("toggle").click();
    await waitFor(() => !element("panel").hidden, profile + ": panel did not open");
}

async function runMatrix() {
    let count = 0;
    for (const [profile, cases] of Object.entries(fixture.cases)) {
        await openWidget(profile);
        for (const [question, mode, marker, ids, quickAction] of cases) {
            const label = profile + ": " + question;
            element("clear").click();
            lastChat = null;
            if (quickAction) {
                const button = [...document.querySelectorAll("[data-prompt]")]
                    .find(button => button.dataset.prompt === question);
                assert(button?.textContent.trim() === quickAction, label + ": quick action missing");
                button.click();
            } else {
                element("input").value = question;
                element("form").requestSubmit();
            }
            await waitFor(() => lastChat && !element("send").disabled, label + ": chat did not finish");
            const { status, body } = lastChat;
            assert(status === 200 && body.mode === mode, label + ": API mode " + body.mode);
            assert(body.reply.includes(marker) && body.daily_ai.status === "disabled", label + ": API reply");
            const products = body.catalog_products || body.recommendations.map(item => item.product);
            assert(JSON.stringify(products.map(product => product.id)) === JSON.stringify(ids),
                label + ": API product IDs");
            assert(element("status").textContent === fixture.statuses[mode], label + ": widget status");
            const displayedMarker = mode === "fallback" && ids.length ? "Here are options" : marker;
            assert(element("messages").textContent.includes(displayedMarker), label + ": widget message");
            const cards = [...element("messages").querySelectorAll(".lf-ai-product strong")];
            assert(JSON.stringify(cards.map(card => card.textContent)) ===
                JSON.stringify(ids.map(id => productNames[id])), label + ": widget product cards");
            count++;
        }
        window.dispatchEvent(new Event("lf-ai-logout"));
        document.getElementById("lf-ai-widget").remove();
    }
    document.getElementById("test-result").textContent = "PASS " + count + " real browser requests";
}

document.addEventListener("DOMContentLoaded", () => {
    runMatrix().catch(error => {
        document.getElementById("test-result").textContent = "FAIL " + error.message;
    });
});
