(() => {
    "use strict";

    // null selects the default. Set an HTTPS origin here for a separate backend.
    const configuredOrigin = null;
    const loopbackHosts = ["127.0.0.1", "localhost"];
    const page = window.location;
    const localPage = page.protocol === "http:" && loopbackHosts.includes(page.hostname);

    function resolveOrigin(value) {
        if (value === null) {
            return localPage ? `http://${page.hostname}:5000` : "";
        }
        if (value === "") {
            return "";
        }

        const url = new URL(value);
        const localBackend = localPage && url.protocol === "http:"
            && url.hostname === page.hostname;
        if (value !== url.origin || (url.protocol !== "https:" && !localBackend)) {
            throw new Error("Configure the API as an exact HTTPS origin or a matching local HTTP origin.");
        }
        return url.origin;
    }

    const base = resolveOrigin(configuredOrigin);
    const changeKey = "lf-product-image-update";
    const targets = "[data-product-image]";
    let catalog;
    let pending;
    let watching = false;
    const imageUrl = value => value?.startsWith("/api/products/images/") ? base + value : value;

    function urlFor(product, fallback = "") {
        const current = catalog ? catalog.get(String(product.id)) : product;
        const value = imageUrl(current?.image) || (current?.imageName ? "../img/" + encodeURIComponent(current.imageName) : "");
        if (!value) return fallback;
        try {
            const url = new URL(value, document.baseURI);
            return ["http:", "https:"].includes(url.protocol) ? url.href : fallback;
        } catch {
            return fallback;
        }
    }

    function paint(element, url) {
        if (element.tagName === "IMG") {
            if (url) {
                if (element.getAttribute("src") !== url) element.setAttribute("src", url);
                element.hidden = false;
            } else {
                element.hidden = true;
                element.removeAttribute("src");
            }
        } else {
            element.style.backgroundImage = url ? `url(${JSON.stringify(url)})` : "";
        }
    }

    function refresh() {
        if (!document.querySelector(targets)) return;
        pending?.abort();
        const request = new AbortController();
        pending = request;
        fetch(base + "/api/products", { cache: "no-store", signal: request.signal })
            .then(response => response.ok ? response.json() : null)
            .then(data => {
                if (request.signal.aborted || !Array.isArray(data?.products)) return;
                catalog = new Map(data.products.map(product => [String(product.id), product]));
                document.querySelectorAll(targets).forEach(element => {
                    paint(element, urlFor({ id: element.dataset.productImage }, element.dataset.imageFallback));
                });
            })
            .catch(() => { /* Retain current images if the catalog is unavailable. */ });
    }

    function watch() {
        if (watching) return;
        watching = true;
        window.addEventListener("focus", refresh);
        window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
        window.addEventListener("storage", event => { if (event.key === changeKey) refresh(); });
        document.addEventListener("error", event => {
            const image = event.target;
            if (!image.matches?.("img[data-product-image]") || image.hidden) return;
            const fallback = image.dataset.imageFallback;
            paint(image, fallback && image.getAttribute("src") !== fallback ? fallback : "");
        }, true);
    }

    function bind(element, product, fallback = "") {
        watch();
        element.dataset.productImage = product.id;
        element.dataset.imageFallback = fallback;
        paint(element, urlFor(product, fallback));
    }

    function markup(product, fallback = "", className = "") {
        watch();
        const escape = value => String(value).replace(/[&"<>]/g, character => ({
            "&": "&amp;", '"': "&quot;", "<": "&lt;", ">": "&gt;",
        })[character]);
        const url = urlFor(product, fallback);
        return `<img class="${className}" data-product-image="${escape(product.id)}" data-image-fallback="${escape(fallback)}" alt="${escape(product.name || "")}" ${url ? `src="${escape(url)}"` : "hidden"}>`;
    }

    function notify() {
        try {
            localStorage.setItem(changeKey, String(Date.now()));
        } catch {
            // Focus still refreshes images when browser storage is unavailable.
        }
    }

    window.LaFortunaAPI = Object.freeze({
        base,
        resolveOrigin,
        imageUrl,
        productImages: { urlFor, bind, markup, notify },
    });
})();
