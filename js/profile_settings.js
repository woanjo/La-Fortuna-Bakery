const API = window.LaFortunaAPI.base;

async function apiRequest(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(API + path, {
    credentials: "include",
    cache: "no-store",
    ...options,
    headers
  });

  const data = await res.json().catch(() => ({}));

  if (res.status === 401 && !options.skipAuthRedirect) {
    window.location.replace("login.html");
    throw new Error(data.message || "Customer login required.");
  }

  if (!res.ok) {
    throw new Error(data.message || `Request failed (${res.status})`);
  }

  return data;
}

document.addEventListener("DOMContentLoaded", async () => {
  const profileState = {
    firstName: "",
    lastName: "",
    email: "",
    birthdate: "",
    username: "",
    userId: "",
    joinedDate: "",
    profileImageUrl: ""
  };

  // La Fortuna Bakeshop catalogs (merged dynamically with /api/user/preferences options)
  let allergenCatalog = [
    { id: "wheat", label: "Wheat / Gluten", sub: "Bread flour, pastry dough, soy glaze" },
    { id: "dairy", label: "Dairy / Milk", sub: "Butter, evaporated milk, cheese" },
    { id: "eggs", label: "Eggs", sub: "Egg wash, custard, ensaymada" },
    { id: "peanuts", label: "Peanuts", sub: "Ground peanut fillings & toppings" },
    { id: "tree-nuts", label: "Tree Nuts", sub: "Almonds, walnuts, pili nuts" },
    { id: "sesame", label: "Sesame", sub: "Toasted hopia & bun seeds" },
    { id: "soy", label: "Soy", sub: "Soy lecithin, bean paste, glaze" }
  ];

  let goalsCatalog = [
    { id: "low_calorie", label: "Low Calorie", sub: "Prioritize lighter breads with fewer calories" },
    { id: "low_sugar", label: "Low Sugar", sub: "Minimize added and total sugars per portion" },
    { id: "high_protein", label: "High Protein", sub: "Boost breads higher in protein content" },
    { id: "high_fiber", label: "High Fiber", sub: "Favor whole-grain and fiber-rich options" },
    { id: "low_fat", label: "Low Fat", sub: "Keep total fat content on the lower side" },
    { id: "low_sodium", label: "Low Sodium", sub: "Limit sodium levels per serving" }
  ];

  let ingredientCatalog = [
    { id: "lard", label: "Lard / Pork Fat" },
    { id: "refined-sugar", label: "Refined White Sugar" },
    { id: "margarine", label: "Margarine / Shortening" },
    { id: "coconut", label: "Grated Coconut / Copra" },
    { id: "cheese", label: "Processed / Cheddar Cheese" },
    { id: "raisins", label: "Raisins" },
    { id: "food-coloring", label: "Artificial Food Coloring" }
  ];

  let breadCatalog = [
    {
      id: "breads-loaves",
      label: "Breads & Loaves",
      sub: "Ube Bread, Pan de Sal, Spanish Bread, Pan de Coco, Ensaymada",
      tag: "Daily Bake"
    },
    {
      id: "hopia",
      label: "Hopia & Dice Hopia",
      sub: "Hopia Mongo, Hopia Ube, Hopia Baboy, Dice Hopia",
      tag: "Heritage Spec"
    },
    {
      id: "cookies-biscuits",
      label: "Cookies & Biscuits",
      sub: "Masa Podrida, Pacencia, Polvoron, Masa Real, Galletas, Ampao",
      tag: "Pasalubong"
    },
    {
      id: "pastries-tarts",
      label: "Pastries & Tarts",
      sub: "Piyaya, Egg Tart, Pianono, Flaky Turnovers",
      tag: "Oven Fresh"
    },
    {
      id: "rice-cakes",
      label: "Glutinous / Rice Cakes",
      sub: "Tikoy (Plain & Flavored), Masi, Bilog, Biko",
      tag: "Specialty"
    },
    {
      id: "steamed-buns",
      label: "Steamed Buns & Savories",
      sub: "Siopao Asado, Bola-Bola, Chai Pao",
      tag: "Steamer"
    }
  ];

  const VALUE_ALIASES = {
    "milk / dairy": "dairy",
    "dairy / milk": "dairy",
    "wheat / gluten": "wheat",
    "eggs": "eggs",
    "egg": "eggs",
    "peanuts": "peanuts",
    "peanut": "peanuts",
    "tree nuts": "tree-nuts",
    "tree nut": "tree-nuts"
  };

  // Saved Dietary State (Values stored as human-readable strings / goal IDs matching backend)
  const dietaryState = {
    allergens: [],
    goals: [],
    ingredients: [],
    breads: []
  };

  // Modal Temporary Selection State
  let tempAllergenIds = new Set();
  let tempGoalIds = new Set();
  let tempIngredientIds = new Set();
  let tempBreadIds = new Set();

  let tempOtherAllergen = false;
  let tempOtherGoal = false;
  let tempOtherIngredient = false;
  let tempOtherBread = false;

  // Dynamic Header Height Sync
  const siteHeaderWrapper = document.getElementById("siteHeaderWrapper");
  function syncHeaderOffset() {
    if (siteHeaderWrapper) {
      document.documentElement.style.setProperty("--header-total-height", `${siteHeaderWrapper.offsetHeight}px`);
    }
  }
  syncHeaderOffset();
  window.addEventListener("resize", syncHeaderOffset);

  // Toast helper
  const toastNotification = document.getElementById("toastNotification");
  const toastMessage = document.getElementById("toastMessage");
  const toastIcon = document.getElementById("toastIcon");
  let toastTimer = null;

  function showToast(msg, kind = "success") {
    if (!toastNotification || !toastMessage) return;
    toastMessage.textContent = msg;
    toastIcon.textContent = kind === "success" ? "\u2713" : kind === "error" ? "!" : "i";
    toastNotification.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastNotification.classList.remove("is-visible");
    }, kind === "error" ? 6000 : 3500);
  }

  // ================= SYNC PERSONAL INFO UI =================
  const navbar = window.LaFortunaNavbar;
  const heroDisplayName = document.getElementById("heroDisplayName");
  const heroAvatarInitials = document.getElementById("heroAvatarInitials");
  const heroJoinedText = document.getElementById("heroJoinedText");
  const cardDisplayName = document.getElementById("cardDisplayName");
  const cardMonogram = document.getElementById("cardMonogram");
  const displayUserId = document.getElementById("displayUserId");
  const tileFullName = document.getElementById("tileFullName");
  const tileEmail = document.getElementById("tileEmail");
  const tileUsername = document.getElementById("tileUsername");
  const tileBirthdate = document.getElementById("tileBirthdate");
  const heroAvatarImg = document.getElementById("heroAvatarImg");
  const portraitSlots = [
    [heroAvatarImg, heroAvatarInitials],
    [document.getElementById("cardAvatarImg"), cardMonogram, document.getElementById("cardMonogramYear")]
  ];

  function syncPersonalUI() {
    const hasName = profileState.firstName || profileState.lastName;
    const fullName = hasName ? `${profileState.firstName} ${profileState.lastName}`.trim() : "—";
    const shortName = hasName
      ? `${profileState.firstName.split(/\s+/)[0]} ${profileState.lastName}`.trim()
      : "Member Name";

    const initials = hasName
      ? `${(profileState.firstName[0] || "").toUpperCase()}${(profileState.lastName[0] || "").toUpperCase()}` || "--"
      : "--";

    if (heroDisplayName) heroDisplayName.textContent = shortName;
    if (heroAvatarInitials) heroAvatarInitials.textContent = initials;
    if (cardDisplayName) cardDisplayName.textContent = fullName;
    if (cardMonogram) cardMonogram.textContent = initials;

    if (tileFullName) tileFullName.textContent = fullName;
    if (tileEmail) tileEmail.textContent = profileState.email || "—";
    if (tileBirthdate) tileBirthdate.textContent = profileState.birthdate || "—";

    if (hasName && !profileState.username) {
      profileState.username = `${profileState.firstName.split(/\s+/)[0]}.${profileState.lastName}`
        .toLowerCase()
        .replace(/[^a-z0-9.]/g, "");
    }
    if (tileUsername) tileUsername.textContent = profileState.username || "—";

    if (hasName && !profileState.userId) {
      profileState.userId = `${initials}-CEB-1953`;
    }
    if (displayUserId) displayUserId.textContent = profileState.userId || "—";

    if (profileState.joinedDate && heroJoinedText) {
      heroJoinedText.textContent = `Joined since ${profileState.joinedDate}`;
    }

    renderPortrait();
  }

  // ================= PORTRAIT UPLOAD =================
  const portraitFileInput = document.getElementById("portraitFileInput");
  const portraitStatusLabel = document.getElementById("portraitStatusLabel");
  const savePortraitBtn = document.getElementById("savePortraitBtn");
  const removePortraitBtn = document.getElementById("removePortraitBtn");
  const portraitPickers = [
    document.getElementById("heroCamTrigger"),
    document.getElementById("cardCamTrigger"),
    document.getElementById("changePortraitBtn")
  ].filter(Boolean);
  let portraitFile = null;
  let portraitPreview = "";
  let portraitBusy = false;
  let portraitReady = false;
  let failedPortraitSource = "";

  function renderPortrait() {
    const savedUrl = profileState.profileImageUrl;
    const source = portraitPreview || navbar.imageUrl(savedUrl);
    const visibleSource = source && source !== failedPortraitSource ? source : "";
    navbar.render({
      first_name: profileState.firstName, last_name: profileState.lastName,
      username: profileState.username, profile_image_url: visibleSource ? savedUrl : ""
    }, visibleSource && portraitPreview ? portraitPreview : "");
    for (const [image, ...fallback] of portraitSlots) {
      if (visibleSource && image.getAttribute("src") !== visibleSource) image.src = visibleSource;
      if (!visibleSource) image.removeAttribute("src");
      image.hidden = !visibleSource;
      fallback.forEach(element => { element.hidden = Boolean(visibleSource); });
    }
    portraitStatusLabel.textContent = portraitFile
      ? "Preview · Save to keep it"
      : savedUrl ? (visibleSource ? "Saved" : "Portrait unavailable") : "No portrait uploaded";
    savePortraitBtn.hidden = !portraitFile;
    removePortraitBtn.hidden = !savedUrl && !portraitFile;
    removePortraitBtn.textContent = portraitFile ? "Discard preview" : "Remove portrait";
    for (const button of [...portraitPickers, savePortraitBtn, removePortraitBtn]) {
      button.disabled = !portraitReady || portraitBusy;
    }
  }

  for (const [image] of portraitSlots) {
    image.addEventListener("error", () => {
      failedPortraitSource = image.getAttribute("src") || "";
      if (failedPortraitSource) renderPortrait();
    });
  }

  function clearPortraitPreview() {
    if (portraitPreview) URL.revokeObjectURL(portraitPreview);
    portraitFile = null;
    portraitPreview = "";
  }

  portraitPickers.forEach(button => {
    button.addEventListener("click", () => portraitFileInput.click());
  });

  portraitFileInput.addEventListener("change", () => {
    const file = portraitFileInput.files[0];
    portraitFileInput.value = "";
    if (!file || portraitBusy || !portraitReady) return;
    if (!["", "application/octet-stream", "image/jpeg", "image/jpg", "image/pjpeg",
          "image/png", "image/x-png", "image/webp"].includes(file.type)) {
      showToast("Please select a valid JPG, PNG, or WebP image.", "error");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showToast("Image file size must not exceed 5 MB.", "error");
      return;
    }
    clearPortraitPreview();
    portraitFile = file;
    portraitPreview = URL.createObjectURL(file);
    renderPortrait();
    savePortraitBtn.focus();
    showToast("Portrait preview ready. Select Save portrait to keep it.", "info");
  });

  async function savePortrait(options, message) {
    if (portraitBusy || !portraitReady) return;
    portraitBusy = true;
    renderPortrait();
    try {
      const result = await apiRequest("/api/auth/user/profile-photo", options);
      const savedUrl = result.profile_image_url;
      const validSave = typeof savedUrl === "string" && savedUrl.startsWith("/api/auth/user/profile-photo/");
      if (result.status !== "success" || (options.method === "PUT" ? !validSave : savedUrl !== null)) {
        throw new Error("The server could not confirm the portrait update. Please try again.");
      }
      profileState.profileImageUrl = savedUrl || "";
      failedPortraitSource = "";
      clearPortraitPreview();
      navbar.notify();
      showToast(message);
    } catch (error) {
      showToast(`Unable to update portrait: ${error.message || "Please try again."}`, "error");
    } finally {
      portraitBusy = false;
      renderPortrait();
    }
  }

  savePortraitBtn.addEventListener("click", () => {
    if (!portraitFile) return;
    const body = new FormData();
    body.append("image", portraitFile);
    savePortrait({ method: "PUT", body }, "Portrait saved.");
  });

  removePortraitBtn.addEventListener("click", () => {
    if (portraitFile) {
      clearPortraitPreview();
      renderPortrait();
    } else if (profileState.profileImageUrl) {
      savePortrait({ method: "DELETE" }, "Portrait removed.");
    }
  });

  // ================= SIDEBAR TABS =================
  const menuBtns = document.querySelectorAll(".profile-menu-btn");
  const tabPanels = document.querySelectorAll(".tab-panel");

  menuBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      menuBtns.forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      tabPanels.forEach((panel) => {
        panel.classList.toggle("is-active", panel.id === `tab-${target}`);
      });
    });
  });

  const initialTab =
    new URLSearchParams(window.location.search).get("tab") ||
    window.location.hash.replace("#", "");

  if (initialTab) {
    const targetTabBtn = document.querySelector(
      `.profile-menu-btn[data-tab="${CSS.escape(initialTab)}"]`
    );
    if (targetTabBtn) {
      targetTabBtn.click();
    }
  }

  // ================= MODAL 1: EDIT INFORMATION =================
  const editInfoModal = document.getElementById("editInfoModal");
  const inputFirstName = document.getElementById("inputFirstName");
  const inputLastName = document.getElementById("inputLastName");
  const inputBirthDate = document.getElementById("inputBirthDate");
  const inputEmail = document.getElementById("inputEmail");
  const editModalIdBadge = document.getElementById("editModalIdBadge");

  function openEditModal() {
    inputFirstName.value = profileState.firstName;
    inputLastName.value = profileState.lastName;
    inputBirthDate.value = profileState.birthdate;
    inputEmail.value = profileState.email;
    if (editModalIdBadge) editModalIdBadge.textContent = profileState.userId || "PATRON LEDGER";

    editInfoModal.classList.add("is-visible");
    editInfoModal.setAttribute("aria-hidden", "false");
  }

  function closeEditModal() {
    editInfoModal.classList.remove("is-visible");
    editInfoModal.setAttribute("aria-hidden", "true");
  }

  document.getElementById("openEditModalBtn")?.addEventListener("click", openEditModal);
  document.getElementById("cancelEditModalBtn")?.addEventListener("click", closeEditModal);
  editInfoModal?.addEventListener("click", (e) => {
    if (e.target === editInfoModal) closeEditModal();
  });

  document.getElementById("editInfoForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      first_name: inputFirstName.value.trim(),
      last_name: inputLastName.value.trim(),
      birthdate: inputBirthDate.value.trim(),
      email: inputEmail.value.trim()
    };

    try {
      const res = await apiRequest("/api/user/profile", {
        method: "PUT",
        body: JSON.stringify(payload)
      });

      const u = res.user || payload;
      profileState.firstName = u.first_name ?? payload.first_name;
      profileState.lastName = u.last_name ?? payload.last_name;
      profileState.birthdate = u.birthdate ?? payload.birthdate;
      profileState.email = u.email ?? payload.email;
      if (u.username) profileState.username = u.username;

      navbar.notify();
      syncPersonalUI();
      closeEditModal();
      showToast("Personal information updated.");
    } catch (err) {
      showToast(err.message || "Unable to save personal information.", "error");
    }
  });

  // ================= MODAL 2: EDIT DIETARY PREFERENCES (SYNCED + OTHER) =================
  const dietaryPrefsModal = document.getElementById("dietaryPrefsModal");
  const modalAllergenGrid = document.getElementById("modalAllergenGrid");
  const modalGoalsGrid = document.getElementById("modalGoalsGrid");
  const modalIngredientGrid = document.getElementById("modalIngredientGrid");
  const modalBreadList = document.getElementById("modalBreadList");

  const otherAllergenWrap = document.getElementById("otherAllergenWrap");
  const otherAllergenInput = document.getElementById("otherAllergenInput");
  const otherGoalWrap = document.getElementById("otherGoalWrap");
  const otherGoalInput = document.getElementById("otherGoalInput");
  const otherIngredientWrap = document.getElementById("otherIngredientWrap");
  const otherIngredientInput = document.getElementById("otherIngredientInput");
  const otherBreadWrap = document.getElementById("otherBreadWrap");
  const otherBreadInput = document.getElementById("otherBreadInput");

  const checkSvg = `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="3"><polyline points="20 6 9 17 4 12"></polyline></svg>`;

  function mergeDbOptions(options) {
    if (!options) return;

    if (Array.isArray(options.allergens) && options.allergens.length) {
      const existingLower = new Set(allergenCatalog.map((a) => a.label.toLowerCase()));
      options.allergens.forEach((name) => {
        const clean = String(name || "").trim();
        if (!clean || existingLower.has(clean.toLowerCase())) return;
        const alreadyCovered = allergenCatalog.some(
          (a) =>
            a.label.toLowerCase().includes(clean.toLowerCase()) ||
            clean.toLowerCase().includes(a.label.toLowerCase())
        );
        if (!alreadyCovered) {
          allergenCatalog.push({
            id: clean.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
            label: clean,
            sub: "Bakery allergen notice"
          });
          existingLower.add(clean.toLowerCase());
        }
      });
    }

    if (Array.isArray(options.dietary_goals) && options.dietary_goals.length) {
      goalsCatalog = options.dietary_goals.map((g) => ({
        id: g.id,
        label: g.label,
        sub: g.desc || ""
      }));
    }

    if (Array.isArray(options.categories) && options.categories.length) {
      const existingLower = new Set(breadCatalog.map((b) => b.label.toLowerCase()));
      options.categories.forEach((cat) => {
        const clean = String(cat || "").trim();
        if (!clean || existingLower.has(clean.toLowerCase())) return;
        const alreadyCovered = breadCatalog.some(
          (b) =>
            b.label.toLowerCase().includes(clean.toLowerCase()) ||
            clean.toLowerCase().includes(b.label.toLowerCase())
        );
        if (!alreadyCovered) {
          breadCatalog.push({
            id: clean.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
            label: clean,
            sub: "Fresh bakeshop category",
            tag: "Bakeshop"
          });
          existingLower.add(clean.toLowerCase());
        }
      });
    }

    if (Array.isArray(options.ingredients) && options.ingredients.length) {
      const existingLower = new Set(ingredientCatalog.map((i) => i.label.toLowerCase()));
      options.ingredients.forEach((ing) => {
        const clean = String(ing || "").trim();
        if (!clean || existingLower.has(clean.toLowerCase())) return;
        const alreadyCovered = ingredientCatalog.some(
          (i) =>
            i.label.toLowerCase().includes(clean.toLowerCase()) ||
            clean.toLowerCase().includes(i.label.toLowerCase())
        );
        if (!alreadyCovered) {
          ingredientCatalog.push({
            id: clean.toLowerCase().replace(/[^a-z0-9]+/g, "-"),
            label: clean
          });
          existingLower.add(clean.toLowerCase());
        }
      });
    }
  }

  function partitionSavedValues(savedList, catalog) {
    const matchedIds = new Set();
    const customItems = [];

    (savedList || []).forEach((raw) => {
      const val = String(raw || "").trim();
      if (!val) return;
      const lower = val.toLowerCase();
      const aliasId = VALUE_ALIASES[lower];

      const found = catalog.find(
        (item) =>
          item.id.toLowerCase() === lower ||
          item.label.toLowerCase() === lower ||
          (aliasId && item.id.toLowerCase() === aliasId)
      );

      if (found) {
        matchedIds.add(found.id);
      } else {
        customItems.push(val);
      }
    });

    return { matchedIds, customItems };
  }

  function parseCustomText(rawText) {
    return String(rawText || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function renderDietaryModalOptions() {
    // 1. Allergens + Other
    modalAllergenGrid.innerHTML = "";
    allergenCatalog.forEach((item) => {
      const checked = tempAllergenIds.has(item.id);
      const card = document.createElement("div");
      card.className = `select-option-card ${checked ? "is-checked" : ""}`;
      card.innerHTML = `
        <span class="check-square">${checked ? checkSvg : ""}</span>
        <div>
          <div class="opt-title">${item.label}</div>
          <div class="opt-sub">${item.sub}</div>
        </div>
      `;
      card.addEventListener("click", () => {
        if (tempAllergenIds.has(item.id)) tempAllergenIds.delete(item.id);
        else tempAllergenIds.add(item.id);
        renderDietaryModalOptions();
      });
      modalAllergenGrid.appendChild(card);
    });

    const otherAllergenCard = document.createElement("div");
    otherAllergenCard.className = `select-option-card ${tempOtherAllergen ? "is-checked" : ""}`;
    otherAllergenCard.innerHTML = `
      <span class="check-square">${tempOtherAllergen ? checkSvg : ""}</span>
      <div>
        <div class="opt-title">Other</div>
        <div class="opt-sub">Specify custom allergen</div>
      </div>
    `;
    otherAllergenCard.addEventListener("click", () => {
      tempOtherAllergen = !tempOtherAllergen;
      renderDietaryModalOptions();
      if (tempOtherAllergen) otherAllergenInput?.focus();
    });
    modalAllergenGrid.appendChild(otherAllergenCard);
    if (otherAllergenWrap) otherAllergenWrap.hidden = !tempOtherAllergen;

    // 2. Dietary & Nutrition Goals + Other
    modalGoalsGrid.innerHTML = "";
    goalsCatalog.forEach((item) => {
      const checked = tempGoalIds.has(item.id);
      const card = document.createElement("div");
      card.className = `select-option-card ${checked ? "is-checked" : ""}`;
      card.innerHTML = `
        <span class="check-square">${checked ? checkSvg : ""}</span>
        <div>
          <div class="opt-title">${item.label}</div>
          <div class="opt-sub">${item.sub}</div>
        </div>
      `;
      card.addEventListener("click", () => {
        if (tempGoalIds.has(item.id)) tempGoalIds.delete(item.id);
        else tempGoalIds.add(item.id);
        renderDietaryModalOptions();
      });
      modalGoalsGrid.appendChild(card);
    });

    const otherGoalCard = document.createElement("div");
    otherGoalCard.className = `select-option-card ${tempOtherGoal ? "is-checked" : ""}`;
    otherGoalCard.innerHTML = `
      <span class="check-square">${tempOtherGoal ? checkSvg : ""}</span>
      <div>
        <div class="opt-title">Other</div>
        <div class="opt-sub">Specify custom nutrition goal</div>
      </div>
    `;
    otherGoalCard.addEventListener("click", () => {
      tempOtherGoal = !tempOtherGoal;
      renderDietaryModalOptions();
      if (tempOtherGoal) otherGoalInput?.focus();
    });
    modalGoalsGrid.appendChild(otherGoalCard);
    if (otherGoalWrap) otherGoalWrap.hidden = !tempOtherGoal;

    // 3. Ingredients to Avoid + Other
    modalIngredientGrid.innerHTML = "";
    ingredientCatalog.forEach((item) => {
      const checked = tempIngredientIds.has(item.id);
      const pill = document.createElement("div");
      pill.className = `ingredient-option-pill ${checked ? "is-checked" : ""}`;
      pill.innerHTML = `
        <span class="check-square">${checked ? checkSvg : ""}</span>
        <span>${item.label}</span>
      `;
      pill.addEventListener("click", () => {
        if (tempIngredientIds.has(item.id)) tempIngredientIds.delete(item.id);
        else tempIngredientIds.add(item.id);
        renderDietaryModalOptions();
      });
      modalIngredientGrid.appendChild(pill);
    });

    const otherIngPill = document.createElement("div");
    otherIngPill.className = `ingredient-option-pill ${tempOtherIngredient ? "is-checked" : ""}`;
    otherIngPill.innerHTML = `
      <span class="check-square">${tempOtherIngredient ? checkSvg : ""}</span>
      <span>Other (Specify)</span>
    `;
    otherIngPill.addEventListener("click", () => {
      tempOtherIngredient = !tempOtherIngredient;
      renderDietaryModalOptions();
      if (tempOtherIngredient) otherIngredientInput?.focus();
    });
    modalIngredientGrid.appendChild(otherIngPill);
    if (otherIngredientWrap) otherIngredientWrap.hidden = !tempOtherIngredient;

    // 4. Bread & Bakeshop Preferences + Other
    modalBreadList.innerHTML = "";
    breadCatalog.forEach((item) => {
      const checked = tempBreadIds.has(item.id);
      const row = document.createElement("div");
      row.className = `bread-option-row ${checked ? "is-checked" : ""}`;
      row.innerHTML = `
        <div class="bread-opt-left">
          <span class="check-square">${checked ? checkSvg : ""}</span>
          <div>
            <div class="opt-title">${item.label}</div>
            <div class="opt-sub">${item.sub}</div>
          </div>
        </div>
        <span class="bread-badge-tag">${item.tag}</span>
      `;
      row.addEventListener("click", () => {
        if (tempBreadIds.has(item.id)) tempBreadIds.delete(item.id);
        else tempBreadIds.add(item.id);
        renderDietaryModalOptions();
      });
      modalBreadList.appendChild(row);
    });

    const otherBreadRow = document.createElement("div");
    otherBreadRow.className = `bread-option-row ${tempOtherBread ? "is-checked" : ""}`;
    otherBreadRow.innerHTML = `
      <div class="bread-opt-left">
        <span class="check-square">${tempOtherBread ? checkSvg : ""}</span>
        <div>
          <div class="opt-title">Other</div>
          <div class="opt-sub">Specify another bread, cookie, or pastry preference</div>
        </div>
      </div>
      <span class="bread-badge-tag">Custom</span>
    `;
    otherBreadRow.addEventListener("click", () => {
      tempOtherBread = !tempOtherBread;
      renderDietaryModalOptions();
      if (tempOtherBread) otherBreadInput?.focus();
    });
    modalBreadList.appendChild(otherBreadRow);
    if (otherBreadWrap) otherBreadWrap.hidden = !tempOtherBread;
  }

  function syncDietarySummaryUI() {
    const summaryAllergensWrap = document.getElementById("summaryAllergensWrap");
    const summaryDietaryGoalsWrap = document.getElementById("summaryDietaryGoalsWrap");
    const summaryBreadPrefsWrap = document.getElementById("summaryBreadPrefsWrap");
    const summaryIngredientsWrap = document.getElementById("summaryIngredientsWrap");

    // 1. Allergens Summary
    summaryAllergensWrap.innerHTML = "";
    if (dietaryState.allergens.length === 0) {
      summaryAllergensWrap.innerHTML = `<span class="empty-state-text">No allergens selected</span>`;
    } else {
      dietaryState.allergens.forEach((label) => {
        const chip = document.createElement("span");
        chip.className = "allergen-chip";
        chip.innerHTML = `
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
            <circle cx="12" cy="12" r="10"></circle>
            <line x1="12" y1="8" x2="12" y2="12"></line>
            <line x1="12" y1="16" x2="12.01" y2="16"></line>
          </svg>
          <span>${label}</span>
        `;
        summaryAllergensWrap.appendChild(chip);
      });
    }

    // 2. Dietary & Nutrition Goals Summary
    summaryDietaryGoalsWrap.innerHTML = "";
    if (dietaryState.goals.length === 0) {
      summaryDietaryGoalsWrap.innerHTML = `<span class="empty-state-text">No dietary goals selected</span>`;
    } else {
      dietaryState.goals.forEach((val) => {
        const found = goalsCatalog.find(
          (g) => g.id.toLowerCase() === val.toLowerCase() || g.label.toLowerCase() === val.toLowerCase()
        );
        const pill = document.createElement("div");
        pill.className = "bread-pref-pill";
        pill.textContent = found ? found.label : val;
        summaryDietaryGoalsWrap.appendChild(pill);
      });
    }

    // 3. Bread & Pastry Preferences Summary
    summaryBreadPrefsWrap.innerHTML = "";
    if (dietaryState.breads.length === 0) {
      summaryBreadPrefsWrap.innerHTML = `<span class="empty-state-text">No bread preferences selected</span>`;
    } else {
      dietaryState.breads.forEach((label) => {
        const pill = document.createElement("div");
        pill.className = "bread-pref-pill";
        pill.textContent = label;
        summaryBreadPrefsWrap.appendChild(pill);
      });
    }

    // 4. Ingredients to Avoid Summary
    summaryIngredientsWrap.innerHTML = "";
    if (dietaryState.ingredients.length === 0) {
      summaryIngredientsWrap.innerHTML = `<span class="empty-state-text">No ingredients excluded</span>`;
    } else {
      dietaryState.ingredients.forEach((label) => {
        const tag = document.createElement("span");
        tag.className = "ingredient-chip";
        tag.textContent = label;
        summaryIngredientsWrap.appendChild(tag);
      });
    }
  }

  function openDietaryModal() {
    const aPart = partitionSavedValues(dietaryState.allergens, allergenCatalog);
    tempAllergenIds = aPart.matchedIds;
    tempOtherAllergen = aPart.customItems.length > 0;
    if (otherAllergenInput) otherAllergenInput.value = aPart.customItems.join(", ");

    const gPart = partitionSavedValues(dietaryState.goals, goalsCatalog);
    tempGoalIds = gPart.matchedIds;
    tempOtherGoal = gPart.customItems.length > 0;
    if (otherGoalInput) otherGoalInput.value = gPart.customItems.join(", ");

    const iPart = partitionSavedValues(dietaryState.ingredients, ingredientCatalog);
    tempIngredientIds = iPart.matchedIds;
    tempOtherIngredient = iPart.customItems.length > 0;
    if (otherIngredientInput) otherIngredientInput.value = iPart.customItems.join(", ");

    const bPart = partitionSavedValues(dietaryState.breads, breadCatalog);
    tempBreadIds = bPart.matchedIds;
    tempOtherBread = bPart.customItems.length > 0;
    if (otherBreadInput) otherBreadInput.value = bPart.customItems.join(", ");

    renderDietaryModalOptions();
    dietaryPrefsModal.classList.add("is-visible");
    dietaryPrefsModal.setAttribute("aria-hidden", "false");
  }

  function closeDietaryModal() {
    dietaryPrefsModal.classList.remove("is-visible");
    dietaryPrefsModal.setAttribute("aria-hidden", "true");
  }

  document.getElementById("openDietaryModalBtn")?.addEventListener("click", openDietaryModal);
  document.getElementById("closeDietaryModalBtn")?.addEventListener("click", closeDietaryModal);
  document.getElementById("cancelDietaryModalBtn")?.addEventListener("click", closeDietaryModal);
  dietaryPrefsModal?.addEventListener("click", (e) => {
    if (e.target === dietaryPrefsModal) closeDietaryModal();
  });

  document.getElementById("saveDietaryPrefsBtn")?.addEventListener("click", async () => {
    const allergens = [
      ...[...tempAllergenIds].map((id) => allergenCatalog.find((a) => a.id === id)?.label).filter(Boolean),
      ...(tempOtherAllergen ? parseCustomText(otherAllergenInput?.value) : [])
    ];

    const dietaryGoals = [
      ...[...tempGoalIds],
      ...(tempOtherGoal ? parseCustomText(otherGoalInput?.value) : [])
    ];

    const avoidedIngredients = [
      ...[...tempIngredientIds].map((id) => ingredientCatalog.find((i) => i.id === id)?.label).filter(Boolean),
      ...(tempOtherIngredient ? parseCustomText(otherIngredientInput?.value) : [])
    ];

    const breadPreferences = [
      ...[...tempBreadIds].map((id) => breadCatalog.find((b) => b.id === id)?.label).filter(Boolean),
      ...(tempOtherBread ? parseCustomText(otherBreadInput?.value) : [])
    ];

    try {
      await apiRequest("/api/user/preferences", {
        method: "POST",
        body: JSON.stringify({
          allergens,
          dietary_goals: dietaryGoals,
          avoided_ingredients: avoidedIngredients,
          bread_preferences: breadPreferences,
          onboarding_completed: true
        })
      });

      dietaryState.allergens = allergens;
      dietaryState.goals = dietaryGoals;
      dietaryState.ingredients = avoidedIngredients;
      dietaryState.breads = breadPreferences;

      syncDietarySummaryUI();
      closeDietaryModal();
      showToast("Dietary preferences updated.");
    } catch (err) {
      showToast(err.message || "Unable to save dietary preferences.", "error");
    }
  });

  // ================= VIEW 3: CHANGE PASSWORD FORM =================
  const changePasswordForm = document.getElementById("changePasswordForm");
  const currentPwdInput = document.getElementById("currentPwdInput");
  const newPwdInput = document.getElementById("newPwdInput");
  const pwdFormFeedback = document.getElementById("pwdFormFeedback");

  changePasswordForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    pwdFormFeedback.classList.remove("is-visible");

    const curVal = currentPwdInput.value;
    const newVal = newPwdInput.value;

    if (newVal.length < 8) {
      pwdFormFeedback.textContent = "New password must be at least 8 characters long.";
      pwdFormFeedback.classList.add("is-visible");
      return;
    }

    if (curVal === newVal) {
      pwdFormFeedback.textContent = "New password must differ from your current password.";
      pwdFormFeedback.classList.add("is-visible");
      return;
    }

    try {
      await apiRequest("/api/user/password", {
        method: "PUT",
        skipAuthRedirect: true,
        body: JSON.stringify({
          current_password: curVal,
          new_password: newVal
        })
      });

      currentPwdInput.value = "";
      newPwdInput.value = "";
      showToast("Password updated successfully.");
    } catch (err) {
      pwdFormFeedback.textContent = err.message || "Unable to update password.";
      pwdFormFeedback.classList.add("is-visible");
    }
  });

  // ================= MODAL 3: DELETE ACCOUNT =================
  const deleteAccountModal = document.getElementById("deleteAccountModal");
  const deletePasswordInput = document.getElementById("deletePasswordInput");
  const deletePasswordError = document.getElementById("deletePasswordError");

  function openDeleteModal() {
    deletePasswordInput.value = "";
    deletePasswordInput.type = "password";
    deletePasswordError.classList.remove("is-visible");
    deleteAccountModal.classList.add("is-visible");
    deleteAccountModal.setAttribute("aria-hidden", "false");
  }

  function closeDeleteModal() {
    deleteAccountModal.classList.remove("is-visible");
    deleteAccountModal.setAttribute("aria-hidden", "true");
    deletePasswordError.classList.remove("is-visible");
  }

  document.getElementById("openDeleteModalBtn")?.addEventListener("click", openDeleteModal);
  document.getElementById("closeDeleteModalBtn")?.addEventListener("click", closeDeleteModal);
  document.getElementById("cancelDeleteModalBtn")?.addEventListener("click", closeDeleteModal);
  deleteAccountModal?.addEventListener("click", (e) => {
    if (e.target === deleteAccountModal) closeDeleteModal();
  });

  deletePasswordInput?.addEventListener("input", () => {
    if (deletePasswordInput.value.trim().length > 0) {
      deletePasswordError.classList.remove("is-visible");
    }
  });

  document.getElementById("deleteAccountForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pwd = deletePasswordInput.value.trim();
    if (!pwd) {
      deletePasswordError.classList.add("is-visible");
      deletePasswordInput.focus();
      return;
    }

    try {
      await apiRequest("/api/user/account", {
        method: "DELETE",
        skipAuthRedirect: true,
        body: JSON.stringify({ password: pwd })
      });

      closeDeleteModal();
      showToast("Account deactivated. Redirecting...");
      setTimeout(() => window.location.replace("login.html"), 900);
    } catch (err) {
      deletePasswordError.textContent = err.message || "Incorrect password.";
      deletePasswordError.classList.add("is-visible");
    }
  });

  // Shared Password Visibility Toggle Buttons
  document.querySelectorAll(".toggle-eye-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-target");
      const input = document.getElementById(targetId);
      if (!input) return;
      input.type = input.type === "password" ? "text" : "password";
    });
  });

  // Escape Key Closes Any Active Modal
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (editInfoModal?.classList.contains("is-visible")) closeEditModal();
      if (dietaryPrefsModal?.classList.contains("is-visible")) closeDietaryModal();
      if (deleteAccountModal?.classList.contains("is-visible")) closeDeleteModal();
    }
  });

  // ==========================================
  // LOGOUT
  // ==========================================
  const logoutBtn =
    document.getElementById("logoutBtn") ||
    document.querySelector(".logout-item");

  if (logoutBtn) {
    logoutBtn.addEventListener("click", async (event) => {
      event.preventDefault();
      logoutBtn.style.pointerEvents = "none";

      window.dispatchEvent(new Event("lf-ai-logout"));

      try {
        localStorage.setItem(
          "lf_ai_logout_event",
          String(Date.now()) + "-" + Math.random()
        );
      } catch (error) {
        // Browser storage may be unavailable.
      }

      try {
        sessionStorage.removeItem("lf_ai_history_v1");
        sessionStorage.removeItem("lf_ai_history_v2");
      } catch (error) {
        // Browser storage may be unavailable.
      }

      try {
        await apiRequest("/api/auth/user/logout", {
          method: "POST",
          skipAuthRedirect: true,
          body: JSON.stringify({})
        });
      } catch (error) {
        console.error("Logout failed:", error);
      } finally {
        window.location.replace("login.html");
      }
    });
  }

  // ================= LOAD PROFILE & PREFERENCES FROM BACKEND =================
  function applyProfile(user) {
    if (portraitBusy) return;
    profileState.firstName = user.first_name || "";
    profileState.lastName = user.last_name || "";
    profileState.email = user.email || "";
    profileState.birthdate = user.birthdate || "";
    profileState.username = user.username || "";
    profileState.profileImageUrl = user.profile_image_url || "";
    portraitReady = true;
    failedPortraitSource = "";
    if (user.id != null) {
      const initials = `${(profileState.firstName[0] || "M").toUpperCase()}${(profileState.lastName[0] || "B").toUpperCase()}`;
      profileState.userId = `${initials}-${String(user.id).padStart(4, "0")}`;
    }
    if (user.joined_date) profileState.joinedDate = user.joined_date;
    syncPersonalUI();
  }

  function loadProfile() {
    return navbar.requireUser().then(applyProfile);
  }

  function reportProfileLoadError(error) {
    if ([401, 403].includes(error.status)) return;
    console.error("Failed to load profile data:", error);
    showToast("Unable to load your profile. Refresh to try again.", "error");
  }

  window.addEventListener("lf:navbar-profile", event => applyProfile(event.detail));
  window.addEventListener("pageshow", event => {
    if (event.persisted && !portraitBusy) {
      clearPortraitPreview();
      portraitReady = false;
      loadProfile().catch(reportProfileLoadError);
    }
  });

  syncPersonalUI();
  syncDietarySummaryUI();
  loadProfile().catch(reportProfileLoadError);

  try {
    const prefData = await apiRequest("/api/user/preferences").catch(() => null);

    if (prefData?.options) {
      mergeDbOptions(prefData.options);
    }

    const prefs = prefData?.preferences || (await apiRequest("/api/user/dashboard")).preferences || {};
    dietaryState.allergens = Array.isArray(prefs.allergens) ? prefs.allergens : [];
    dietaryState.goals = Array.isArray(prefs.dietary_goals) ? prefs.dietary_goals : [];
    dietaryState.ingredients = Array.isArray(prefs.avoided_ingredients) ? prefs.avoided_ingredients : [];
    dietaryState.breads = Array.isArray(prefs.bread_preferences) ? prefs.bread_preferences : [];

    syncDietarySummaryUI();
  } catch (err) {
    console.error("Failed to load dietary preferences:", err);
  }
});
