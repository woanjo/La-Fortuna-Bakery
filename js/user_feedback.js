document.addEventListener("DOMContentLoaded", () => {
  const API_BASE = window.LaFortunaAPI.base;

  async function loadCustomerProfile() {
    const nameElement = document.getElementById("userName");
    const avatar = document.getElementById("avatar");
    const avatarImg = document.getElementById("navAvatarImg");

    try {
      const response = await fetch(
        `${API_BASE}/api/auth/user/me`,
        {
          method: "GET",
          credentials: "include",
          cache: "no-store"
        }
      );

      if (response.status === 401) {
        window.location.replace("login.html");
        return;
      }

      if (!response.ok) {
        throw new Error("Unable to load customer profile.");
      }

      const data = await response.json();
      const user = data.user;

      if (!user) return;

      const fullName = [
        user.first_name,
        user.last_name
      ].filter(Boolean).join(" ");

      const initials = (
        (user.first_name?.[0] || "") +
        (user.last_name?.[0] || "")
      ).toUpperCase();

      if (nameElement) {
        nameElement.textContent =
          fullName || user.username || "Member Profile";
      }

      if (avatar) {
        avatar.textContent = initials || "LF";
        avatar.hidden = false;
      }

      if (avatarImg) {
        avatarImg.hidden = true;

        avatarImg.onload = () => {
          avatarImg.hidden = false;
          if (avatar) avatar.hidden = true;
        };

        avatarImg.onerror = () => {
          avatarImg.hidden = true;
          if (avatar) avatar.hidden = false;
        };

        if (user.profile_image_url) {
          avatarImg.src = user.profile_image_url;
        }
      }

      // Automatically fill the feedback contact fields.
      const feedbackName =
        document.getElementById("feedbackName");

      const feedbackEmail =
        document.getElementById("feedbackEmail");

      if (feedbackName && !feedbackName.value) {
        feedbackName.value = fullName;
      }

      if (feedbackEmail && !feedbackEmail.value) {
        feedbackEmail.value = user.email || "";
      }

    } catch (error) {
      console.error("Profile loading failed:", error);
    }
  }

  loadCustomerProfile();

  const form = document.getElementById("feedbackForm");
  const submitButton = document.getElementById("feedbackSubmit");
  const errorBox = document.getElementById("feedbackError");
  const messageInput = document.getElementById("feedbackMessage");
  const messageCount = document.getElementById("messageCount");
  const formView = document.getElementById("feedbackFormView");
  const successView = document.getElementById("feedbackSuccess");
  const successText = document.getElementById("feedbackSuccessText");
  const sendAnotherButton = document.getElementById("sendAnotherFeedback");

  document.getElementById("feedbackYear").textContent = new Date().getFullYear();

  messageInput.addEventListener("input", () => {
    messageCount.textContent = messageInput.value.length;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.hidden = true;
    errorBox.textContent = "";

    if (!form.reportValidity()) return;

    const payload = {
      name: document.getElementById("feedbackName").value.trim(),
      email: document.getElementById("feedbackEmail").value.trim(),
      category: document.getElementById("feedbackCategory").value,
      subject: document.getElementById("feedbackSubject").value.trim(),
      message: messageInput.value.trim(),
      website: document.getElementById("feedbackWebsite").value
    };

    submitButton.disabled = true;
    submitButton.textContent = "Sending...";

    try {
      const response = await fetch(`${API_BASE}/api/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify(payload)
      });

      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.message || "Your message could not be sent.");
      }

      successText.textContent = `${result.message} Your reference number is #${result.submission.id}.`;
      formView.hidden = true;
      successView.hidden = false;
      successView.querySelector("button").focus();

    } catch (error) {
      errorBox.textContent = error.message || "Unable to connect to the bakery server. Please try again.";
      errorBox.hidden = false;

    } finally {
      submitButton.disabled = false;
      submitButton.innerHTML = 'Send Message <span aria-hidden="true">→</span>';
    }
  });

  sendAnotherButton.addEventListener("click", () => {
    form.reset();
    messageCount.textContent = "0";
    errorBox.hidden = true;
    successView.hidden = true;
    formView.hidden = false;
    document.getElementById("feedbackName").focus();
  });
});
