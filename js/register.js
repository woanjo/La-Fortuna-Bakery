
document.addEventListener("DOMContentLoaded", () => {
    // =====================================================
    // API CONFIGURATION
    // =====================================================

    const API_BASE = window.LaFortunaAPI.base;

    const $ = (id) => document.getElementById(id);
    const form = $("registerForm");
    const hint = $("pwHint");
    const submitButton = form.querySelector('button[type="submit"]');

    let isSubmitting = false;

    // =====================================================
    // DYNAMIC FOOTER YEAR
    // =====================================================

    if ($("year")) {
        $("year").textContent = new Date().getFullYear();
    }

    // =====================================================
    // BIRTHDATE CONFIGURATION
    // =====================================================

    const today = new Date();
    const localDate = [
        today.getFullYear(),
        String(today.getMonth() + 1).padStart(2, "0"),
        String(today.getDate()).padStart(2, "0")
    ].join("-");

    $("birthdate").max = localDate;

    // =====================================================
    // PASSWORD VISIBILITY
    // =====================================================

    document.querySelectorAll("[data-toggle]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = $(btn.dataset.toggle);

            if (!input) return;

            const show = input.type === "password";

            input.type = show ? "text" : "password";

            btn.setAttribute(
                "aria-label",
                show ? "Hide password" : "Show password"
            );
        });
    });

    // =====================================================
    // PASSWORD VALIDATION
    // =====================================================

    const passwordOk = (value) => {
        return (
            value.length >= 8 &&
            value.length <= 128 &&
            /\d/.test(value) &&
            /[^A-Za-z0-9\s]/.test(value)
        );
    };

    $("password").addEventListener("input", (event) => {
        const value = event.target.value;

        if (hint) {
            hint.classList.toggle("is-ok", passwordOk(value));

            hint.classList.toggle(
                "is-bad",
                value.length > 0 && !passwordOk(value)
            );
        }
    });

    // =====================================================
    // VALIDATION RULES
    // =====================================================

    const validators = {
        firstName: (value) => {
            if (!value.trim()) return "First name is required.";

            if (value.trim().length > 100) {
                return "First name is too long.";
            }

            return "";
        },

        lastName: (value) => {
            if (!value.trim()) return "Last name is required.";

            if (value.trim().length > 100) {
                return "Last name is too long.";
            }

            return "";
        },

        email: (value) => {
            if (!value.trim()) return "Email address is required.";

            if (
                value.trim().length > 255 ||
                !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim())
            ) {
                return "Please enter a valid email address.";
            }

            return "";
        },

        birthdate: (value) => {
            if (!value) return "Birthdate is required.";

            if (
                Number.isNaN(Date.parse(value)) ||
                value > localDate
            ) {
                return "Please enter a valid birthdate.";
            }

            return "";
        },

        username: (value) => {
            value = value.trim();

            if (!value) return "Username is required.";

            if (!/^[A-Za-z0-9_]{3,80}$/.test(value)) {
                return "Use 3–80 letters, numbers, or underscores.";
            }

            return "";
        },

        password: (value) => {
            if (!value) return "Password is required.";

            if (!passwordOk(value)) {
                return "Use 8–128 characters, at least one number and one symbol.";
            }

            return "";
        },

        confirm: (value) => {
            if (!value) return "Please confirm your password.";

            if (value !== $("password").value) {
                return "Passwords do not match.";
            }

            return "";
        }
    };

    // =====================================================
    // FIELD ERROR DISPLAY
    // =====================================================

    function show(id, message) {
        const input = $(id);

        if (!input) return false;

        const field =
            input.closest(".field") ||
            input.closest(".check") ||
            input.parentElement;

        let error = field.querySelector(".validation-error");

        if (!error) {
            error = document.createElement("p");
            error.className = "validation-error";
            error.style.color = "#b42318";
            error.style.fontSize = "12px";
            error.style.marginTop = "5px";
            error.setAttribute("role", "alert");

            field.appendChild(error);
        }

        error.textContent = message;
        error.hidden = !message;

        field.classList.toggle("is-invalid", Boolean(message));

        input.setAttribute(
            "aria-invalid",
            message ? "true" : "false"
        );

        return !message;
    }

    // =====================================================
    // FORM STATUS MESSAGE
    // =====================================================

    const statusMessage = document.createElement("div");

    statusMessage.setAttribute("role", "status");
    statusMessage.style.display = "none";
    statusMessage.style.padding = "12px";
    statusMessage.style.marginBottom = "15px";
    statusMessage.style.borderRadius = "6px";
    statusMessage.style.fontSize = "14px";

    form.prepend(statusMessage);

    function showStatus(message, success = false) {
        statusMessage.textContent = message;
        statusMessage.style.display = "block";

        statusMessage.style.color =
            success ? "#166534" : "#b42318";

        statusMessage.style.backgroundColor =
            success ? "#dcfce7" : "#fef2f2";

        statusMessage.style.border =
            success ? "1px solid #86efac" : "1px solid #fecaca";
    }

    // =====================================================
    // LIVE FIELD VALIDATION
    // =====================================================

    Object.keys(validators).forEach((id) => {
        const input = $(id);

        input.addEventListener("blur", () => {
            show(id, validators[id](input.value));
        });

        input.addEventListener("input", () => {
            const field = input.closest(".field");

            if (field?.classList.contains("is-invalid")) {
                show(id, validators[id](input.value));
            }
        });
    });

    $("terms").addEventListener("change", () => {
        show(
            "terms",
            $("terms").checked
                ? ""
                : "Please agree to the terms."
        );
    });

    // =====================================================
    // CUSTOMER REGISTRATION
    // =====================================================

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (isSubmitting) return;

        statusMessage.style.display = "none";

        let valid = true;

        Object.keys(validators).forEach((id) => {
            valid = show(
                id,
                validators[id]($(id).value)
            ) && valid;
        });

        valid = show(
            "terms",
            $("terms").checked
                ? ""
                : "Agree to the terms to create your account."
        ) && valid;

        if (!valid) {
            form.querySelector(
                '[aria-invalid="true"]'
            )?.focus();

            return;
        }

        const payload = {
          first_name: $("firstName").value.trim(),
          last_name: $("lastName").value.trim(),
          email: $("email").value.trim().toLowerCase(),
          birthdate: $("birthdate").value,
          username: $("username").value.trim(),
          password: $("password").value,
          terms: $("terms").checked
        };

        const originalButtonText = submitButton.textContent;

        isSubmitting = true;
        submitButton.disabled = true;
        submitButton.textContent = "Creating account...";

        let registered = false;

        try {
            const response = await fetch(
                `${API_BASE}/api/auth/user/register`,
                {
                    method: "POST",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(payload)
                }
            );

            const data = await response.json().catch(() => ({}));

            if (!response.ok || data.status !== "success") {
                showStatus(
                    data.message || "Unable to create your account."
                );

                return;
            }

            registered = true;

            showStatus(
                data.message || "Account created successfully!",
                true
            );

            form.reset();

            setTimeout(() => {
                window.location.href = "login.html";
            }, 1500);

        } catch (error) {
            console.error("Registration request failed:", error);

            showStatus(
                "Unable to connect to the server. Please make sure Flask is running."
            );

        } finally {
            if (!registered) {
                isSubmitting = false;
                submitButton.disabled = false;
                submitButton.textContent = originalButtonText;
            }
        }
    });
});
