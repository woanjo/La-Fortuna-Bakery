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
    window.LaFortunaAPI = Object.freeze({
        base,
        resolveOrigin,
    });
})();
