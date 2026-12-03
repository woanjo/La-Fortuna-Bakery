document.addEventListener("DOMContentLoaded", async () => {
    "use strict";

    const API_BASE = "http://127.0.0.1:5000";
    const $ = (id) => document.getElementById(id);

    const DEFAULT_CATEGORIES = [
        "Flours & Grains",
        "Dairy & Eggs",
        "Fats & Oils",
        "Sweeteners",
        "Nuts & Seeds",
        "Fruits & Fillings",
        "Leaveners, Yeast & Spices",
        "Other"
    ];

    const state = {
        ingredients: [],
        categories: [...DEFAULT_CATEGORIES],
        allergens: [],
        filtered: [],
        page: 1,
        pageSize: 8,
        editingId: null,
        deletingItem: null,
        saving: false,
        loading: false,
        toastTimer: null
    };

    const shell = document.querySelector(".app-shell");
    const mainWrapper = $("mainWrapper");
    const modal = $("ingredientModal");
    const deleteModal = $("deleteModal");
    const form = $("ingredientForm");
    const nameInput = $("fName");
    const categoryInput = $("fCat");
    const allergenInput = $("fAllergen");
    const saveButton = $("fSave");
    const confirmDeleteBtn = $("confirmDeleteBtn");

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, (character) => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[character]);
    }

    function showToast(message, duration = 3000) {
        const toast = $("toast");
        toast.textContent = message;
        toast.hidden = false;

        window.clearTimeout(state.toastTimer);
        state.toastTimer = window.setTimeout(() => {
            toast.hidden = true;
        }, duration);
    }

    function setPageError(message) {
        $("rows").innerHTML = `
            <tr>
                <td colspan="7" class="ingredient-empty">
                    <strong>Unable to load ingredients</strong>
                    ${escapeHTML(message)}
                </td>
            </tr>`;
        $("showing").textContent = "Catalog unavailable";
        $("pages").innerHTML = "";
    }

    async function apiRequest(path, options = {}) {
        const headers = {
            ...(options.body ? { "Content-Type": "application/json" } : {}),
            ...(options.headers || {})
        };

        let response;
        try {
            response = await fetch(`${API_BASE}${path}`, {
                ...options,
                headers,
                credentials: "include"
            });
        } catch (error) {
            throw new Error("Cannot reach the Flask server. Make sure the backend is running.");
        }

        let result = {};
        try {
            result = await response.json();
        } catch (_) {
            result = {};
        }

        if (response.status === 401 || response.status === 403) {
            window.location.href = "login.html";
            throw new Error("Your administrator session has expired. Please log in again.");
        }

        if (!response.ok) {
            throw new Error(result.message || `Request failed (${response.status}).`);
        }

        return result;
    }

    async function checkAdminSession() {
        try {
            const response = await fetch(`${API_BASE}/api/auth/me`, {
                method: "GET",
                credentials: "include"
            });

            if (response.status === 401 || response.status === 403) {
                window.location.href = "login.html";
                return false;
            }

            if (!response.ok) {
                throw new Error("Unable to verify the administrator session.");
            }

            const result = await response.json();
            if (result.status !== "success" || (result.user?.role && result.user.role !== "admin")) {
                window.location.href = "login.html";
                return false;
            }

            if (result.user) {
                const fullName = [result.user.first_name, result.user.last_name]
                    .filter(Boolean)
                    .join(" ")
                    .trim();
                if ($("adminName")) {
                    $("adminName").textContent = fullName || result.user.email || "Administrator";
                }
                if ($("adminRoleLabel")) {
                    $("adminRoleLabel").textContent = "System Administrator";
                }
            }

            shell.style.visibility = "visible";
            return true;
        } catch (error) {
            setPageError(error.message || "Unable to connect to the backend.");
            shell.style.visibility = "visible";
            return false;
        }
    }

    function populateDropdowns() {
        const currentFilterCat = $("fCategory")?.value || "all";

        if ($("fCategory")) {
            $("fCategory").innerHTML =
                `<option value="all">All Categories (${state.categories.length})</option>` +
                state.categories.map((cat) =>
                    `<option value="${escapeHTML(cat)}">${escapeHTML(cat)}</option>`
                ).join("");
            $("fCategory").value = state.categories.includes(currentFilterCat)
                ? currentFilterCat
                : "all";
        }

        if (categoryInput) {
            categoryInput.innerHTML =
                '<option value="">Select category</option>' +
                state.categories.map((cat) =>
                    `<option value="${escapeHTML(cat)}">${escapeHTML(cat)}</option>`
                ).join("");
        }

        if (allergenInput) {
            allergenInput.innerHTML =
                '<option value="">None (No allergen link)</option>' +
                state.allergens.map((allergen) =>
                    `<option value="${allergen.id}">${escapeHTML(allergen.name)}</option>`
                ).join("");
        }
    }

    function clearFormErrors() {
        $("fNameError").textContent = "";
        $("fCatError").textContent = "";
        $("fAllergenError").textContent = "";
        nameInput.classList.remove("is-invalid");
        categoryInput.classList.remove("is-invalid");
        allergenInput.classList.remove("is-invalid");
    }

    function checkDuplicateHint() {
        const raw = nameInput.value.trim().toLocaleLowerCase();
        const hint = $("fDuplicateHint");
        if (!hint) return;

        if (!raw) {
            hint.hidden = true;
            hint.textContent = "";
            return;
        }

        const existing = state.ingredients.find(
            (item) => item.name.toLocaleLowerCase() === raw && item.id !== state.editingId
        );

        if (existing) {
            hint.textContent = `Heads up: "${existing.name}" already exists in the catalog (ID #${existing.id}).`;
            hint.hidden = false;
        } else {
            hint.hidden = true;
            hint.textContent = "";
        }
    }

    function openModal(mode, ingredient = null) {
        state.editingId = mode === "edit" ? ingredient.id : null;
        form.reset();
        clearFormErrors();
        $("fDuplicateHint").hidden = true;

        const usageSummary = $("fUsageSummary");

        if (mode === "edit" && ingredient) {
            $("fTitle").textContent = "Edit Ingredient";
            $("fSubtitle").textContent = "Update the ingredient name, category, or associated allergen.";
            saveButton.textContent = "Save Changes";
            nameInput.value = ingredient.name;
            categoryInput.value = state.categories.includes(ingredient.category)
                ? ingredient.category
                : "Other";
            allergenInput.value = ingredient.allergenId ? String(ingredient.allergenId) : "";

            if (usageSummary) {
                usageSummary.hidden = false;
                $("fMetaId").textContent = `#${ingredient.id}`;
                $("fMetaProducts").textContent = ingredient.productUsage;
                $("fMetaCustomers").textContent = ingredient.customerUsage;
                $("fMetaProtection").textContent = ingredient.canDelete
                    ? "Unused · Deletable"
                    : "Protected · Linked";

                const linkedBreads = Array.isArray(ingredient.productNames)
                    ? ingredient.productNames
                    : [];
                $("fLinkedBreads").innerHTML = linkedBreads.length
                    ? linkedBreads.map((breadName) =>
                        `<span class="bread-chip">${escapeHTML(breadName)}</span>`
                    ).join("")
                    : '<span class="linked-breads-empty">Not used in any bread products yet.</span>';
            }
        } else {
            $("fTitle").textContent = "Add Ingredient";
            $("fSubtitle").textContent = "Add a new item to the master ingredient dictionary.";
            saveButton.textContent = "Save Ingredient";
            nameInput.value = "";
            categoryInput.value = "";
            allergenInput.value = "";

            if (usageSummary) {
                usageSummary.hidden = true;
            }
        }

        mainWrapper?.classList.add("modal-open");
        modal.classList.add("is-visible");
        modal.setAttribute("aria-hidden", "false");
        window.setTimeout(() => nameInput.focus(), 80);
    }

    function closeModal(force = false) {
        if (state.saving && !force) return;

        modal.classList.remove("is-visible");
        modal.setAttribute("aria-hidden", "true");
        mainWrapper?.classList.remove("modal-open");
        state.editingId = null;
        form.reset();
        clearFormErrors();
        $("fDuplicateHint").hidden = true;
    }

    function openDeleteModal(ingredient) {
        if (!ingredient || !ingredient.canDelete) return;
        state.deletingItem = ingredient;
        $("dName").textContent = `"${ingredient.name}"`;
        mainWrapper?.classList.add("modal-open");
        deleteModal.classList.add("is-visible");
        deleteModal.setAttribute("aria-hidden", "false");
        window.setTimeout(() => confirmDeleteBtn.focus(), 80);
    }

    function closeDeleteModal(force = false) {
        if (state.saving && !force) return;

        deleteModal.classList.remove("is-visible");
        deleteModal.setAttribute("aria-hidden", "true");
        mainWrapper?.classList.remove("modal-open");
        state.deletingItem = null;
    }

    function updateStats() {
        const items = state.ingredients;
        $("sTotal").textContent = items.length;
        $("sProducts").textContent = items.filter((item) => item.productUsage > 0).length;
        $("sCustomers").textContent = items.filter((item) => item.customerUsage > 0).length;
        $("sUnused").textContent = items.filter((item) => item.totalUsage === 0).length;
    }

    function applyFilters() {
        const searchTerm = $("search").value.trim().toLocaleLowerCase();
        const categoryFilter = $("fCategory")?.value || "all";
        const usageFilter = $("fUsage").value;
        const sortMode = $("fSort").value;

        let result = state.ingredients.filter((item) => {
            const matchesSearch = item.name.toLocaleLowerCase().includes(searchTerm)
                || (item.allergenName && item.allergenName.toLocaleLowerCase().includes(searchTerm));
            const matchesCategory = categoryFilter === "all"
                || (item.category || "Other") === categoryFilter;
            const matchesUsage = usageFilter === "all"
                || (usageFilter === "products" && item.productUsage > 0)
                || (usageFilter === "customers" && item.customerUsage > 0)
                || (usageFilter === "unused" && item.totalUsage === 0);
            return matchesSearch && matchesCategory && matchesUsage;
        });

        result.sort((a, b) => {
            if (sortMode === "za") return b.name.localeCompare(a.name);
            if (sortMode === "most") {
                return (b.totalUsage - a.totalUsage) || a.name.localeCompare(b.name);
            }
            if (sortMode === "least") {
                return (a.totalUsage - b.totalUsage) || a.name.localeCompare(b.name);
            }
            return a.name.localeCompare(b.name);
        });

        state.filtered = result;
        const maxPage = Math.max(1, Math.ceil(result.length / state.pageSize));
        state.page = Math.min(state.page, maxPage);
        renderTable();
    }

    function getRelationshipBadge(item) {
        if (item.productUsage > 0 && item.customerUsage > 0) {
            return { label: "Bread & Customer", cls: "is-both" };
        }
        if (item.productUsage > 0) {
            return { label: "Used in Breads", cls: "is-linked" };
        }
        if (item.customerUsage > 0) {
            return { label: "Customer Avoided", cls: "is-customer" };
        }
        return { label: "Unused", cls: "is-unused" };
    }

    function renderTable() {
        const total = state.filtered.length;
        const maxPage = Math.max(1, Math.ceil(total / state.pageSize));
        const startIndex = (state.page - 1) * state.pageSize;
        const pageItems = state.filtered.slice(startIndex, startIndex + state.pageSize);

        if (!total) {
            const hasIngredients = state.ingredients.length > 0;
            $("rows").innerHTML = `
                <tr>
                    <td colspan="7" class="ingredient-empty">
                        <strong>${hasIngredients ? "No matching ingredients" : "No ingredients found"}</strong>
                        ${hasIngredients
                            ? "Try changing your search or filter."
                            : "Add your first ingredient to begin building the catalog."}
                    </td>
                </tr>`;
        } else {
            $("rows").innerHTML = pageItems.map((item) => {
                const badge = getRelationshipBadge(item);
                const linkedBreads = Array.isArray(item.productNames) ? item.productNames : [];
                const productTooltip = linkedBreads.length
                    ? `Used in: ${linkedBreads.join(", ")}`
                    : "Not used in any bread products";
                const deleteTitle = item.canDelete
                    ? "Delete unused ingredient"
                    : `Protected: ${item.productUsage} bread product(s), ${item.customerUsage} customer preference(s)`;

                const allergenCell = item.allergenName
                    ? `<span class="allergen-tag">&#9888; ${escapeHTML(item.allergenName)}</span>`
                    : '<span class="allergen-none">None</span>';

                return `
                    <tr data-id="${item.id}">
                        <td>
                            <div class="ingredient-name-cell">
                                <b>${escapeHTML(item.name)}</b>
                                <small>Ingredient ID: ${item.id}</small>
                            </div>
                        </td>
                        <td><span class="cat-pill">${escapeHTML(item.category || "Other")}</span></td>
                        <td>${allergenCell}</td>
                        <td><span class="usage-count ${item.productUsage === 0 ? "is-zero" : ""}" title="${escapeHTML(productTooltip)}">${item.productUsage}</span></td>
                        <td><span class="usage-count ${item.customerUsage === 0 ? "is-zero" : ""}">${item.customerUsage}</span></td>
                        <td><span class="reference-status ${badge.cls}" title="${escapeHTML(deleteTitle)}">${badge.label}</span></td>
                        <td>
                            <div class="ingredient-actions">
                                <button type="button" class="icon-btn" data-edit="${item.id}" aria-label="Edit ${escapeHTML(item.name)}" title="Edit ingredient">
                                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>
                                </button>
                                <button type="button" class="icon-btn" data-delete="${item.id}" aria-label="Delete ${escapeHTML(item.name)}" title="${escapeHTML(deleteTitle)}" ${item.canDelete ? "" : "disabled"}>
                                    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="m19 6-1 14H6L5 6"/><path d="M10 11v5m4-5v5"/></svg>
                                </button>
                            </div>
                        </td>
                    </tr>`;
            }).join("");
        }

        const first = total ? startIndex + 1 : 0;
        const last = Math.min(startIndex + state.pageSize, total);
        $("showing").textContent = total
            ? `Showing ${first}–${last} of ${total} ingredients`
            : "Showing 0 ingredients";

        renderPagination(maxPage);
    }

    function renderPagination(maxPage) {
        const container = $("pages");
        if (maxPage <= 1) {
            container.innerHTML = "";
            return;
        }

        let html = `<button type="button" data-page="${state.page - 1}" aria-label="Previous page" ${state.page === 1 ? "disabled" : ""}>‹</button>`;
        for (let page = 1; page <= maxPage; page += 1) {
            html += `<button type="button" data-page="${page}" class="${page === state.page ? "is-on" : ""}" aria-current="${page === state.page ? "page" : "false"}">${page}</button>`;
        }
        html += `<button type="button" data-page="${state.page + 1}" aria-label="Next page" ${state.page === maxPage ? "disabled" : ""}>›</button>`;
        container.innerHTML = html;
    }

    async function loadIngredients({ keepPage = false } = {}) {
        if (state.loading) return;
        state.loading = true;
        $("rows").innerHTML = '<tr><td colspan="7" class="ingredient-loading">Loading ingredients...</td></tr>';

        try {
            const result = await apiRequest("/api/admin/ingredients");
            state.ingredients = Array.isArray(result.ingredients) ? result.ingredients : [];

            if (Array.isArray(result.categories) && result.categories.length) {
                state.categories = result.categories;
            }
            if (Array.isArray(result.allergens)) {
                state.allergens = result.allergens;
            }

            populateDropdowns();

            if (!keepPage) state.page = 1;
            updateStats();
            applyFilters();
        } catch (error) {
            setPageError(error.message);
        } finally {
            state.loading = false;
        }
    }

    async function saveIngredient(event) {
        event.preventDefault();
        if (state.saving) return;

        clearFormErrors();

        const name = nameInput.value.trim();
        const category = categoryInput.value.trim();
        const rawAllergen = allergenInput.value;
        const allergenId = rawAllergen ? Number(rawAllergen) : null;

        let valid = true;

        if (!name) {
            $("fNameError").textContent = "Ingredient name is required.";
            nameInput.classList.add("is-invalid");
            valid = false;
        } else if (name.length > 150) {
            $("fNameError").textContent = "Ingredient name must not exceed 150 characters.";
            nameInput.classList.add("is-invalid");
            valid = false;
        }

        if (!category) {
            $("fCatError").textContent = "Select an ingredient category.";
            categoryInput.classList.add("is-invalid");
            valid = false;
        }

        if (!valid) {
            form.querySelector(".is-invalid")?.focus();
            return;
        }

        const isEditing = state.editingId !== null;
        const endpoint = isEditing
            ? `/api/admin/ingredients/${state.editingId}`
            : "/api/admin/ingredients";

        state.saving = true;
        saveButton.disabled = true;
        saveButton.textContent = isEditing ? "Saving..." : "Adding...";

        try {
            const result = await apiRequest(endpoint, {
                method: isEditing ? "PUT" : "POST",
                body: JSON.stringify({
                    name,
                    category,
                    allergenId
                })
            });

            closeModal(true);
            showToast(result.message || (isEditing ? "Ingredient updated." : "Ingredient added."));
            await loadIngredients({ keepPage: true });
        } catch (error) {
            $("fNameError").textContent = error.message;
            nameInput.classList.add("is-invalid");
        } finally {
            state.saving = false;
            saveButton.disabled = false;
            saveButton.textContent = isEditing ? "Save Changes" : "Save Ingredient";
        }
    }

    async function confirmDeleteIngredient() {
        const ingredient = state.deletingItem;
        if (!ingredient || !ingredient.canDelete || state.saving) return;

        state.saving = true;
        confirmDeleteBtn.disabled = true;
        confirmDeleteBtn.textContent = "Deleting...";

        try {
            const result = await apiRequest(`/api/admin/ingredients/${ingredient.id}`, {
                method: "DELETE"
            });
            closeDeleteModal(true);
            showToast(result.message || "Ingredient deleted.");
            await loadIngredients({ keepPage: true });
        } catch (error) {
            closeDeleteModal(true);
            showToast(error.message, 4500);
            await loadIngredients({ keepPage: true });
        } finally {
            state.saving = false;
            confirmDeleteBtn.disabled = false;
            confirmDeleteBtn.textContent = "Delete Ingredient";
        }
    }

    $("addBtn").addEventListener("click", () => openModal("add"));
    $("closeModalBtn").addEventListener("click", () => closeModal());
    $("cancelModalBtn").addEventListener("click", () => closeModal());
    form.addEventListener("submit", saveIngredient);
    nameInput.addEventListener("input", checkDuplicateHint);

    $("closeDeleteBtn").addEventListener("click", () => closeDeleteModal());
    $("cancelDeleteBtn").addEventListener("click", () => closeDeleteModal());
    confirmDeleteBtn.addEventListener("click", confirmDeleteIngredient);

    modal.addEventListener("click", (event) => {
        if (event.target === modal) closeModal();
    });

    deleteModal.addEventListener("click", (event) => {
        if (event.target === deleteModal) closeDeleteModal();
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            if (modal.classList.contains("is-visible")) closeModal();
            if (deleteModal.classList.contains("is-visible")) closeDeleteModal();
        }
    });

    $("rows").addEventListener("click", (event) => {
        const editButton = event.target.closest("[data-edit]");
        const deleteButton = event.target.closest("[data-delete]");

        if (editButton) {
            const id = Number(editButton.dataset.edit);
            const ingredient = state.ingredients.find((item) => item.id === id);
            if (ingredient) openModal("edit", ingredient);
            return;
        }

        if (deleteButton && !deleteButton.disabled) {
            const id = Number(deleteButton.dataset.delete);
            const ingredient = state.ingredients.find((item) => item.id === id);
            openDeleteModal(ingredient);
        }
    });

    $("pages").addEventListener("click", (event) => {
        const button = event.target.closest("button[data-page]");
        if (!button || button.disabled) return;

        const requestedPage = Number(button.dataset.page);
        const maxPage = Math.max(1, Math.ceil(state.filtered.length / state.pageSize));
        if (requestedPage < 1 || requestedPage > maxPage) return;

        state.page = requestedPage;
        renderTable();
    });

    $("search").addEventListener("input", () => {
        state.page = 1;
        applyFilters();
    });

    $("fCategory")?.addEventListener("change", () => {
        state.page = 1;
        applyFilters();
    });

    $("fUsage").addEventListener("change", () => {
        state.page = 1;
        applyFilters();
    });

    $("fSort").addEventListener("change", () => {
        state.page = 1;
        applyFilters();
    });

    $("logoutBtn").addEventListener("click", async (event) => {
        event.preventDefault();
        try {
            await fetch(`${API_BASE}/api/auth/logout`, {
                method: "POST",
                credentials: "include"
            });
        } finally {
            window.location.href = "login.html";
        }
    });

    const authenticated = await checkAdminSession();
    if (authenticated) {
        await loadIngredients();
    }
});