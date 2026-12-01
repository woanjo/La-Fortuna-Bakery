
document.addEventListener("DOMContentLoaded", () => {
    // =====================================================
    // API CONFIGURATION
    // =====================================================

    const API_BASE = "http://127.0.0.1:5000";

    const $ = (id) => document.getElementById(id);

    const form = $("loginForm");
    const identifier = $("identifier");
    const password = $("password");
    const togglePw = $("togglePw");
    const remember = $("remember");
    const formError = $("formError");

    if (!form) return;

    const submitButton = form.querySelector(
        'button[type="submit"]'
    );

    let isSubmitting = false;

    // =====================================================
    // DYNAMIC FOOTER YEAR
    // =====================================================

    if ($("year")) {
        $("year").textContent = new Date().getFullYear();
    }

    // =====================================================
    // PASSWORD VISIBILITY
    // =====================================================

    togglePw?.addEventListener("click", () => {
        const visible = password.type === "password";

        password.type = visible ? "text" : "password";

        togglePw.setAttribute(
            "aria-label",
            visible ? "Hide password" : "Show password"
        );
    });

    // =====================================================
    // FIELD VALIDATION
    // =====================================================

    function setError(input, errorId, message) {
        const errorElement = $(errorId);
        const fieldBox = input.closest(".field_box");

        if (errorElement) {
            errorElement.textContent = message;
            errorElement.hidden = !message;
            errorElement.style.display = message
                ? "block"
                : "none";
        }

        fieldBox?.classList.toggle(
            "is-invalid",
            Boolean(message)
        );

        input.setAttribute(
            "aria-invalid",
            message ? "true" : "false"
        );
    }

    function showFormError(message) {
        if (!formError) return;

        formError.textContent = message;
        formError.hidden = !message;
        formError.style.display = message
            ? "block"
            : "none";

        formError.style.color = "#b42318";
    }

    identifier.addEventListener("input", () => {
        setError(identifier, "identifierError", "");
        showFormError("");
    });

    password.addEventListener("input", () => {
        setError(password, "passwordError", "");
        showFormError("");
    });

    // =====================================================
    // CUSTOMER LOGIN
    // =====================================================

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (isSubmitting) return;

        showFormError("");

        const identifierValue = identifier.value.trim();
        const passwordValue = password.value;

        let valid = true;

        if (!identifierValue) {
            setError(
                identifier,
                "identifierError",
                "Please enter your username or email."
            );

            valid = false;
        } else {
            setError(identifier, "identifierError", "");
        }

        if (!passwordValue) {
            setError(
                password,
                "passwordError",
                "Please enter your password."
            );

            valid = false;
        } else {
            setError(password, "passwordError", "");
        }

        if (!valid) return;

        // Matches Flask customer_login()
        const payload = {
            identifier: identifierValue,
            password: passwordValue,
            remember_me: remember?.checked === true
        };

        const originalButtonText = submitButton.textContent;

        isSubmitting = true;
        submitButton.disabled = true;
        submitButton.textContent = "Signing in...";

        let loggedIn = false;

        try {
            const response = await fetch(
                `${API_BASE}/api/auth/user/login`,
                {
                    method: "POST",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(payload)
                }
            );

            const data = await response.json()
                .catch(() => ({}));

            if (!response.ok || data.status !== "success") {
                showFormError(
                    data.message ||
                    "Invalid username or password."
                );

                return;
            }

            // Verify customer role
            if (data.user?.role !== "customer") {
                showFormError(
                    "This account is not a customer account."
                );

                return;
            }

            loggedIn = true;

            submitButton.textContent = "Login successful!";

            // Redirect to customer homepage
            window.location.href = "dashboard.html";

        } catch (error) {
            console.error("Customer login failed:", error);

            showFormError(
                "Unable to connect to the server. Please make sure Flask is running."
            );

        } finally {
            if (!loggedIn) {
                isSubmitting = false;
                submitButton.disabled = false;
                submitButton.textContent = originalButtonText;
            }
        }
    });

    // =====================================================
    // FORGOT PASSWORD
    // =====================================================

    $("forgot")?.addEventListener("click", (event) => {
        event.preventDefault();

        alert(
            "Password recovery is not yet available."
        );
    });
});
