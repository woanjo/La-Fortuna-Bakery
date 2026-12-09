(() => {
    const admin = Boolean(document.querySelector(".admin-badge"));
    const name = document.getElementById("userName") || document.querySelector(".admin-role");
    const image = document.getElementById("navAvatarImg");
    const fallback = document.getElementById("avatar") || document.querySelector(".admin-badge-icon svg");
    const defaultName = name.textContent;
    const api = window.LaFortunaAPI.base;
    const endpoint = admin ? "/api/auth/me" : "/api/auth/user/me";
    const updateKey = "lf-navbar-update-" + (admin ? "admin" : "customer");
    let request;
    let sessionRequest;
    let version = 0;

    function imageUrl(value) {
        if (!value) return "";
        if (/^\/api\/auth\/(?:admin|user)\/profile-photo\//.test(value)) return api + value;
        if (value.length <= 500000 && /^data:image\/(?:jpeg|png|webp);base64,[a-z0-9+/]+={0,2}$/i.test(value)) {
            return value;
        }
        try {
            const url = new URL(value, location.href);
            if (["http:", "https:"].includes(url.protocol)) return url.href;
        } catch {
            // Malformed legacy URLs use the fallback.
        }
        return "";
    }

    function showImage(visible) {
        image.hidden = !visible;
        fallback.toggleAttribute("hidden", visible);
    }

    image.addEventListener("load", () => showImage(Boolean(image.naturalWidth)));
    image.addEventListener("error", () => showImage(false));

    function render(user, previewUrl = "") {
        const first = user?.first_name?.trim() || "";
        const last = user?.last_name?.trim() || "";
        name.textContent = [first, last].filter(Boolean).join(" ") || user?.username || defaultName;
        if (!admin) fallback.textContent = (first[0] || "").toUpperCase() + (last[0] || "").toUpperCase() || "--";
        const source = previewUrl || imageUrl(user?.profile_image_url);
        if (image.getAttribute("src") !== source) {
            showImage(false);
            if (source) image.setAttribute("src", source);
            else image.removeAttribute("src");
        }
    }

    function load(refresh = false) {
        if (request && !refresh) return request;
        const current = ++version;
        sessionRequest = fetch(api + endpoint, { credentials: "include", cache: "no-store" }).then(async response => {
            if (!response.ok) {
                if (current === version && [401, 403].includes(response.status)) render(null);
                throw Object.assign(new Error("Unable to load the signed-in profile."), { status: response.status });
            }
            const data = await response.json();
            const user = data?.user;
            if (!user || user.role !== (admin ? "admin" : "customer")) {
                if (current === version) render(null);
                throw Object.assign(new Error("Sign in to view this profile."), { status: 401 });
            }
            if (current === version) {
                render(user);
                window.dispatchEvent(new CustomEvent("lf:navbar-profile", { detail: user }));
            }
            return data;
        });
        request = sessionRequest.then(data => data.user);
        return request;
    }

    function getSessionData(refresh = false) {
        if (!sessionRequest || refresh) load(refresh);
        return sessionRequest;
    }

    async function requireUser() {
        try {
            return await load();
        } catch (error) {
            if ([401, 403].includes(error.status)) location.replace("login.html");
            throw error;
        }
    }

    function notify() {
        ++version;
        request = null;
        sessionRequest = null;
        try {
            localStorage.setItem(updateKey, String(Date.now()));
        } catch {
            // Navigation still reloads the profile when browser storage is unavailable.
        }
    }

    window.LaFortunaNavbar = { render, requireUser, imageUrl, notify, getSessionData };
    window.addEventListener("storage", event => {
        if (event.key === updateKey) load(true).catch(() => {});
    });
    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            render(null);
            load(true).catch(() => {});
        }
    });
    load().catch(() => {});
})();