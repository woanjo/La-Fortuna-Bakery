document.addEventListener("DOMContentLoaded", () => {
  const API_BASE = window.LaFortunaAPI.base;

  const adminProfileState = {
    fullName: "",
    username: "",
    email: "",
    photoUrl: "",
    isActive: true
  };

  const mainWrapper = document.querySelector(".main-wrapper");
  const editProfileModal = document.getElementById("editProfileModal");
  const openEditModalBtn = document.getElementById("openEditModalBtn");
  const closeEditModalBtn = document.getElementById("closeEditModalBtn");
  const cancelEditBtn = document.getElementById("cancelEditBtn");
  const editProfileForm = document.getElementById("editProfileForm");

  const adminRoleLabel = document.getElementById("adminRoleLabel");
  const displayBannerName = document.getElementById("displayBannerName");
  const displayFullName = document.getElementById("displayFullName");
  const displayEmail = document.getElementById("displayEmail");
  const displayUsername = document.getElementById("displayUsername");
  const displayAccountStatus = document.getElementById("displayAccountStatus");
  const modalAccountStatus = document.getElementById("modalAccountStatus");
  const mainAvatarInitials = document.getElementById("mainAvatarInitials");
  const mainAvatarImg = document.getElementById("mainAvatarImg");

  const inputFullName = document.getElementById("inputFullName");
  const inputUsername = document.getElementById("inputUsername");
  const inputEmail = document.getElementById("inputEmail");
  const photoInput = document.getElementById("photoInput");
  const changePhotoBtn = document.getElementById("changePhotoBtn");
  const removePhotoBtn = document.getElementById("removePhotoBtn");
  const modalAvatarInitials = document.getElementById("modalAvatarInitials");
  const modalAvatarImg = document.getElementById("modalAvatarImg");

  const toastNotification = document.getElementById("toastNotification");
  const toastIcon = document.getElementById("toastIcon");
  const toastMessage = document.getElementById("toastMessage");

  let tempPhotoDataUrl = "";
  let selectedPhoto = null;
  let removePhotoRequested = false;
  let savingProfile = false;
  let toastTimer = null;

  // ==========================================
  // TOAST NOTIFICATION
  // ==========================================

  function showToast(message, type = "success") {
    if (!toastNotification || !toastMessage || !toastIcon) return;

    if (toastTimer) {
      clearTimeout(toastTimer);
    }

    const isError = type === "error";
    toastNotification.classList.toggle("is-error", isError);
    toastNotification.classList.toggle("is-success", !isError);

    toastIcon.innerHTML = isError
      ? `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4">
           <circle cx="12" cy="12" r="10"></circle>
           <line x1="12" y1="8" x2="12" y2="12"></line>
           <line x1="12" y1="16" x2="12.01" y2="16"></line>
         </svg>`
      : `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6">
           <polyline points="20 6 9 17 4 12"></polyline>
         </svg>`;

    toastMessage.textContent = message;
    toastNotification.classList.add("is-visible");

    toastTimer = setTimeout(() => {
      toastNotification.classList.remove("is-visible");
    }, 3500);
  }

  // ==========================================
  // API REQUEST
  // ==========================================

  async function apiRequest(endpoint, options = {}) {
    const headers = {
      ...(options.body && !(options.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {})
    };

    let response;
    try {
      response = await fetch(`${API_BASE}${endpoint}`, {
        ...options,
        credentials: "include",
        headers
      });
    } catch (error) {
      throw new Error("Cannot reach the Flask server. Make sure the backend is running.");
    }

    const result = await response.json().catch(() => ({}));

    if (response.status === 401 || response.status === 403) {
      window.location.href = "login.html";
      throw new Error("Your administrator session has expired.");
    }

    if (!response.ok) {
      throw new Error(
        result.message || `Request failed with status ${response.status}.`
      );
    }

    return result;
  }

  // ==========================================
  // PROFILE HELPERS
  // ==========================================

  function getInitials(name) {
    const clean = (name || "").trim();

    if (!clean || clean === "—") {
      return "--";
    }

    const parts = clean.split(/\s+/);

    if (parts.length === 1) {
      return parts[0].substring(0, 2).toUpperCase();
    }

    return (
      parts[0][0] + parts[parts.length - 1][0]
    ).toUpperCase();
  }

  function populateProfile(user) {
    if (!user || typeof user !== "object") {
      return;
    }

    const combinedName = [
      user.first_name || "",
      user.last_name || ""
    ].filter(Boolean).join(" ").trim();

    adminProfileState.fullName = (user.full_name || combinedName).trim();
    adminProfileState.username = user.username || "";
    adminProfileState.email = user.email || "";
    adminProfileState.photoUrl = window.LaFortunaNavbar.imageUrl(user.profile_image_url);
    adminProfileState.isActive = user.is_active !== false;
  }

  function renderProfile() {
    const {
      fullName,
      username,
      email,
      photoUrl,
      isActive
    } = adminProfileState;

    const resolvedName = fullName || username || email || "Administrator";

    if (adminRoleLabel) {
      adminRoleLabel.textContent = "Admin";
    }

    displayBannerName.textContent = fullName || username || "—";
    displayFullName.textContent = fullName || "—";
    displayUsername.textContent = username || "—";
    displayEmail.textContent = email || "—";

    if (displayAccountStatus) {
      displayAccountStatus.classList.toggle("active", isActive);
      displayAccountStatus.innerHTML = `
        <span class="status-dot"></span>
        ${isActive ? "ACTIVE" : "INACTIVE"}
      `;
    }

    if (modalAccountStatus) {
      modalAccountStatus.innerHTML = `
        <span class="status-dot"></span>
        ${isActive ? "Active" : "Inactive"}
      `;
    }

    mainAvatarInitials.textContent = getInitials(resolvedName);

    if (photoUrl) {
      mainAvatarImg.src = photoUrl;
      mainAvatarImg.hidden = false;
      mainAvatarInitials.hidden = true;
    } else {
      mainAvatarImg.removeAttribute("src");
      mainAvatarImg.hidden = true;
      mainAvatarInitials.hidden = false;
    }
  }

  function updateModalAvatarPreview(photoUrl, fullName) {
    modalAvatarInitials.textContent = getInitials(fullName);

    if (photoUrl) {
      modalAvatarImg.src = photoUrl;
      modalAvatarImg.hidden = false;
      modalAvatarInitials.hidden = true;
    } else {
      modalAvatarImg.removeAttribute("src");
      modalAvatarImg.hidden = true;
      modalAvatarInitials.hidden = false;
    }
  }

  // ==========================================
  // LOAD PROFILE FROM POSTGRESQL
  // ==========================================

  async function loadProfile() {
    try {
      const user = await window.LaFortunaNavbar.requireUser();
      populateProfile(user);
      renderProfile();
    } catch (error) {
      if ([401, 403].includes(error.status)) return;
      console.error("Unable to load administrator profile:", error);

      if (!window.location.href.includes("login.html")) {
        showToast(error.message || "Unable to load your account information.", "error");
      }
    }
  }

  // ==========================================
  // MODAL
  // ==========================================

  function openModal() {
    if (savingProfile) return;
    inputFullName.value = adminProfileState.fullName;
    inputUsername.value = adminProfileState.username;
    inputEmail.value = adminProfileState.email;

    tempPhotoDataUrl = adminProfileState.photoUrl;
    selectedPhoto = null;
    removePhotoRequested = false;

    updateModalAvatarPreview(
      tempPhotoDataUrl,
      inputFullName.value
    );

    mainWrapper.classList.add("modal-open");
    editProfileModal.classList.add("is-visible");
    editProfileModal.setAttribute("aria-hidden", "false");
  }

  function closeModal() {
    if (savingProfile) return;
    if (selectedPhoto) URL.revokeObjectURL(tempPhotoDataUrl);
    selectedPhoto = null;
    mainWrapper.classList.remove("modal-open");
    editProfileModal.classList.remove("is-visible");
    editProfileModal.setAttribute("aria-hidden", "true");

    photoInput.value = "";
  }

  openEditModalBtn.addEventListener("click", openModal);
  closeEditModalBtn.addEventListener("click", closeModal);
  cancelEditBtn.addEventListener("click", closeModal);

  editProfileModal.addEventListener("click", (event) => {
    if (event.target === editProfileModal) {
      closeModal();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      editProfileModal.classList.contains("is-visible")
    ) {
      closeModal();
    }
  });

  inputFullName.addEventListener("input", () => {
    if (!tempPhotoDataUrl) {
      modalAvatarInitials.textContent = getInitials(
        inputFullName.value
      );
    }
  });

  // ==========================================
  // PROFILE PHOTO PREVIEW
  // ==========================================

  changePhotoBtn.addEventListener("click", () => {
    photoInput.click();
  });

  photoInput.addEventListener("change", (event) => {
    const file = event.target.files[0];

    if (!file) {
      return;
    }

    const validTypes = [
      "image/jpeg",
      "image/png",
      "image/webp"
    ];

    const maxSizeBytes = 5 * 1024 * 1024;

    if (!validTypes.includes(file.type)) {
      showToast("Please select a valid JPG, PNG, or WebP image.", "error");
      photoInput.value = "";
      return;
    }

    if (file.size > maxSizeBytes) {
      showToast("Image file size must not exceed 5MB.", "error");
      photoInput.value = "";
      return;
    }

    if (selectedPhoto) URL.revokeObjectURL(tempPhotoDataUrl);
    tempPhotoDataUrl = URL.createObjectURL(file);
    selectedPhoto = file;
    removePhotoRequested = false;
    updateModalAvatarPreview(tempPhotoDataUrl, inputFullName.value);
  });

  removePhotoBtn.addEventListener("click", () => {
    if (selectedPhoto) URL.revokeObjectURL(tempPhotoDataUrl);
    tempPhotoDataUrl = "";
    selectedPhoto = null;
    removePhotoRequested = true;
    photoInput.value = "";

    updateModalAvatarPreview(
      "",
      inputFullName.value
    );
  });

  // ==========================================
  // SAVE PROFILE TO POSTGRESQL
  // ==========================================

  editProfileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (savingProfile) return;

    const updatedName = inputFullName.value.trim();
    const updatedUsername = inputUsername.value.trim();
    const updatedEmail = inputEmail.value.trim();

    if (!updatedName || !updatedUsername || !updatedEmail) {
      showToast("Please complete all required fields.", "error");
      return;
    }

    const saveButton = editProfileForm.querySelector(
      'button[type="submit"]'
    );

    if (saveButton) {
      saveButton.disabled = true;
    }

    savingProfile = true;
    changePhotoBtn.disabled = true;
    removePhotoBtn.disabled = true;
    try {
      const payload = {
        full_name: updatedName,
        username: updatedUsername,
        email: updatedEmail
      };

      if (removePhotoRequested) {
        payload.profile_image_url = null;
      } else if (selectedPhoto) {
        const body = new FormData();
        body.append("purpose", "profile");
        body.append("image", selectedPhoto);
        const upload = await apiRequest("/api/auth/admin/images", { method: "POST", body });
        payload.profile_image_token = upload.photo_token;
      }

      const result = await apiRequest("/api/auth/profile", {
        method: "PUT",
        body: JSON.stringify(payload)
      });

      populateProfile(result.user);
      renderProfile();
      window.LaFortunaNavbar.render(result.user);
      window.LaFortunaNavbar.notify();
      savingProfile = false;
      closeModal();
      showToast(result.message || "Administrator profile updated successfully.", "success");
    } catch (error) {
      console.error("Profile update failed:", error);
      showToast(error.message || "Unable to save account settings.", "error");
    } finally {
      savingProfile = false;
      changePhotoBtn.disabled = false;
      removePhotoBtn.disabled = false;
      if (saveButton) {
        saveButton.disabled = false;
      }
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

      try {
        await apiRequest("/api/auth/logout", {
          method: "POST",
          body: JSON.stringify({})
        });
      } catch (error) {
        console.error("Logout failed:", error);
      } finally {
        window.location.replace("login.html");
      }
    });
  }

  // ==========================================
  // ADMIN SIDEBAR NAVIGATION
  // ==========================================

  const adminPageRoutes = {
    "dashboard": "dashboard.html",
    "bread management": "bread_management.html",
    "ingredient management": "ingredient_management.html",
    "feedback & inquiries": "feedback_management.html",
    "account settings": "account_settings.html"
  };

  document.querySelectorAll(".sidebar-nav .nav-item").forEach((item) => {
    if (item.id === "logoutBtn" || item.classList.contains("logout-item")) {
      return;
    }

    item.addEventListener("click", (event) => {
      const href = item.getAttribute("href");

      if (!href || href.trim() === "" || href.trim() === "#") {
        event.preventDefault();
        const label = item.textContent.trim().toLowerCase();
        if (adminPageRoutes[label]) {
          window.location.href = adminPageRoutes[label];
        }
      }
    });
  });

  loadProfile();
});