document.addEventListener("DOMContentLoaded", () => {
    const API_BASE = window.LaFortunaAPI.base;
    const $ = (id) => document.getElementById(id);

    const form = $("loginForm");
    const identifier = $("identifier");
    const password = $("password");
    const togglePw = $("togglePw");
    const remember = $("remember");
    const formError = $("formError");

    if (!form) return;

    const submitButton = form.querySelector('button[type="submit"]');
    let isSubmitting = false;

    if ($("year")) {
        $("year").textContent = new Date().getFullYear();
    }

    function bindPasswordToggle(buttonEl, inputEl, showLabel, hideLabel) {
        if (!buttonEl || !inputEl) return;

        buttonEl.addEventListener("click", () => {
            const visible = inputEl.type === "password";
            inputEl.type = visible ? "text" : "password";
            buttonEl.setAttribute("aria-label", visible ? hideLabel : showLabel);
            buttonEl.setAttribute("aria-pressed", visible ? "true" : "false");
        });
    }

    bindPasswordToggle(togglePw, password, "Show password", "Hide password");

    function setError(input, errorId, message) {
        if (!input) return;
        const errorElement = $(errorId);
        const fieldBox = input.closest(".field_box");

        if (errorElement) {
            errorElement.textContent = message;
            errorElement.hidden = !message;
            errorElement.style.display = message ? "block" : "none";
        }

        fieldBox?.classList.toggle("is-invalid", Boolean(message));
        input.setAttribute("aria-invalid", message ? "true" : "false");
    }

    function showBannerMessage(element, message, isSuccess = false) {
        if (!element) return;

        element.textContent = message;
        element.hidden = !message;
        element.style.display = message ? "block" : "none";
        element.style.color = isSuccess ? "#1e6b43" : "#b42318";
    }

    function showFormError(message, isSuccess = false) {
        showBannerMessage(formError, message, isSuccess);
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
            setError(identifier, "identifierError", "Please enter your username or email.");
            valid = false;
        } else {
            setError(identifier, "identifierError", "");
        }

        if (!passwordValue) {
            setError(password, "passwordError", "Please enter your password.");
            valid = false;
        } else {
            setError(password, "passwordError", "");
        }

        if (!valid) return;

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
            const response = await fetch(`${API_BASE}/api/auth/user/login`, {
                method: "POST",
                credentials: "include",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });

            const data = await response.json().catch(() => ({}));

            if (!response.ok || data.status !== "success") {
                showFormError(data.message || "Invalid username or password.");
                return;
            }

            if (data.user?.role !== "customer") {
                showFormError("This account is not a customer account.");
                return;
            }

            loggedIn = true;
            submitButton.textContent = "Login successful!";
            window.location.href = "dashboard.html";
        } catch (error) {
            console.error("Customer login failed:", error);
            showFormError("Unable to connect to the server. Please make sure Flask is running.");
        } finally {
            if (!loggedIn) {
                isSubmitting = false;
                submitButton.disabled = false;
                submitButton.textContent = originalButtonText;
            }
        }
    });

    // =====================================================
    // 3-MODAL FORGOT PASSWORD FLOW
    // =====================================================

    const forgotLink = $("forgot");
    const forgotBackdrop = $("forgotBackdrop");

    const modalEmail = $("fpModalEmail");
    const modalCode = $("fpModalCode");
    const modalPassword = $("fpModalPassword");

    const formEmail = $("fpFormEmail");
    const emailInput = $("fpEmailInput");
    const serverError1 = $("fpServerError1");
    const sendCodeBtn = $("fpSendCodeBtn");

    const formCode = $("fpFormCode");
    const codeSubtitle = $("fpCodeSubtitle");
    const codeInput = $("fpCodeInput");
    const serverError2 = $("fpServerError2");
    const verifyCodeBtn = $("fpVerifyCodeBtn");
    const resendBtn = $("fpResendBtn");
    const changeEmailBtn = $("fpChangeEmailBtn");

    const formPassword = $("fpFormPassword");
    const newPwInput = $("fpNewPwInput");
    const confirmPwInput = $("fpConfirmPwInput");
    const serverError3 = $("fpServerError3");
    const savePwBtn = $("fpSavePwBtn");

    const recoveryState = {
        email: "",
        challengeToken: "",
        resetToken: "",
        busy: false
    };

    bindPasswordToggle($("toggleFpNewPw"), newPwInput, "Show new password", "Hide new password");
    bindPasswordToggle($("toggleFpConfirmPw"), confirmPwInput, "Show confirm password", "Hide confirm password");

    function showRecoveryStep(step) {
        if (!forgotBackdrop) return;

        [modalEmail, modalCode, modalPassword].forEach((modal) => {
            if (modal) modal.hidden = true;
        });

        forgotBackdrop.classList.add("is-visible");
        forgotBackdrop.setAttribute("aria-hidden", "false");

        if (step === 1 && modalEmail) {
            modalEmail.hidden = false;
            window.setTimeout(() => emailInput?.focus(), 60);
        } else if (step === 2 && modalCode) {
            modalCode.hidden = false;
            window.setTimeout(() => codeInput?.focus(), 60);
        } else if (step === 3 && modalPassword) {
            modalPassword.hidden = false;
            window.setTimeout(() => newPwInput?.focus(), 60);
        }
    }

    function resetRecoveryFlow() {
        recoveryState.email = "";
        recoveryState.challengeToken = "";
        recoveryState.resetToken = "";

        formEmail?.reset();
        formCode?.reset();
        formPassword?.reset();

        setError(emailInput, "fpEmailError", "");
        setError(codeInput, "fpCodeError", "");
        setError(newPwInput, "fpNewPwError", "");
        setError(confirmPwInput, "fpConfirmPwError", "");

        showBannerMessage(serverError1, "");
        showBannerMessage(serverError2, "");
        showBannerMessage(serverError3, "");
    }

    function closeRecoveryModals(force = false) {
        if (!forgotBackdrop || (recoveryState.busy && !force)) return;

        forgotBackdrop.classList.remove("is-visible");
        forgotBackdrop.setAttribute("aria-hidden", "true");
        [modalEmail, modalCode, modalPassword].forEach((modal) => {
            if (modal) modal.hidden = true;
        });
    }

    forgotLink?.addEventListener("click", (event) => {
        event.preventDefault();
        resetRecoveryFlow();

        const typed = identifier.value.trim();
        if (typed.includes("@") && emailInput) {
            emailInput.value = typed;
        }

        showRecoveryStep(1);
    });

    document.querySelectorAll("[data-fp-close]").forEach((btn) => {
        btn.addEventListener("click", () => closeRecoveryModals());
    });

    forgotBackdrop?.addEventListener("click", (event) => {
        if (event.target === forgotBackdrop) {
            closeRecoveryModals();
        }
    });

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && forgotBackdrop?.classList.contains("is-visible")) {
            closeRecoveryModals();
        }
    });

    emailInput?.addEventListener("input", () => {
        setError(emailInput, "fpEmailError", "");
        showBannerMessage(serverError1, "");
    });

    codeInput?.addEventListener("input", () => {
        codeInput.value = codeInput.value.replace(/\D/g, "").slice(0, 6);
        setError(codeInput, "fpCodeError", "");
        showBannerMessage(serverError2, "");
    });

    newPwInput?.addEventListener("input", () => {
        setError(newPwInput, "fpNewPwError", "");
        showBannerMessage(serverError3, "");
    });

    confirmPwInput?.addEventListener("input", () => {
        setError(confirmPwInput, "fpConfirmPwError", "");
        showBannerMessage(serverError3, "");
    });

    async function requestOtpForEmail(emailValue) {
        const response = await fetch(`${API_BASE}/api/user/forgot-password`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email: emailValue })
        });

        const data = await response.json().catch(() => ({}));
        if (!response.ok || data.status !== "success") {
            throw new Error(data.message || "Unable to verify that email address.");
        }

        recoveryState.email = emailValue;
        recoveryState.challengeToken = data.challenge_token;
        return data;
    }

    // MODAL 1 SUBMIT: Validate email in DB & send 6-digit OTP
    formEmail?.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (recoveryState.busy) return;

        showBannerMessage(serverError1, "");
        const emailValue = (emailInput?.value || "").trim().toLowerCase();

        if (!emailValue || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(emailValue)) {
            setError(emailInput, "fpEmailError", "Please enter a valid Gmail or email address.");
            emailInput?.focus();
            return;
        }

        setError(emailInput, "fpEmailError", "");
        recoveryState.busy = true;
        if (sendCodeBtn) {
            sendCodeBtn.disabled = true;
            sendCodeBtn.textContent = "Checking & sending...";
        }

        try {
            await requestOtpForEmail(emailValue);

            if (codeSubtitle) {
                codeSubtitle.textContent =
                    `We sent a 6-digit verification code to ${emailValue}. Enter it below to continue.`;
            }
            if (codeInput) codeInput.value = "";
            setError(codeInput, "fpCodeError", "");
            showBannerMessage(serverError2, "");

            showRecoveryStep(2);
        } catch (error) {
            showBannerMessage(serverError1, error.message);
        } finally {
            recoveryState.busy = false;
            if (sendCodeBtn) {
                sendCodeBtn.disabled = false;
                sendCodeBtn.textContent = "Send Verification Code";
            }
        }
    });

    // MODAL 2: Change email or resend OTP
    changeEmailBtn?.addEventListener("click", () => {
        if (recoveryState.busy) return;
        showBannerMessage(serverError1, "");
        showRecoveryStep(1);
    });

    resendBtn?.addEventListener("click", async () => {
        if (recoveryState.busy || !recoveryState.email) return;

        recoveryState.busy = true;
        resendBtn.disabled = true;
        resendBtn.textContent = "Sending...";
        showBannerMessage(serverError2, "");

        try {
            const data = await requestOtpForEmail(recoveryState.email);
            if (codeInput) codeInput.value = "";
            showBannerMessage(
                serverError2,
                data.message || `A new 6-digit code was sent to ${recoveryState.email}.`,
                true
            );
            codeInput?.focus();
        } catch (error) {
            showBannerMessage(serverError2, error.message);
        } finally {
            recoveryState.busy = false;
            resendBtn.disabled = false;
            resendBtn.textContent = "Resend Code";
        }
    });

    // MODAL 2 SUBMIT: Validate 6-digit code -> open Modal 3 if correct
    formCode?.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (recoveryState.busy) return;

        showBannerMessage(serverError2, "");
        const codeValue = (codeInput?.value || "").trim();

        if (!/^\d{6}$/.test(codeValue)) {
            setError(codeInput, "fpCodeError", "Enter the 6-digit numeric code sent to your email.");
            codeInput?.focus();
            return;
        }

        setError(codeInput, "fpCodeError", "");
        recoveryState.busy = true;
        if (verifyCodeBtn) {
            verifyCodeBtn.disabled = true;
            verifyCodeBtn.textContent = "Verifying code...";
        }

        try {
            const response = await fetch(`${API_BASE}/api/user/verify-reset-code`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    challenge_token: recoveryState.challengeToken,
                    code: codeValue
                })
            });

            const data = await response.json().catch(() => ({}));
            if (!response.ok || data.status !== "success") {
                showBannerMessage(
                    serverError2,
                    data.message || "Incorrect verification code."
                );
                return;
            }

            recoveryState.resetToken = data.reset_token;
            formPassword?.reset();
            setError(newPwInput, "fpNewPwError", "");
            setError(confirmPwInput, "fpConfirmPwError", "");
            showBannerMessage(serverError3, "");

            showRecoveryStep(3);
        } catch (error) {
            console.error("OTP verification failed:", error);
            showBannerMessage(
                serverError2,
                "Unable to connect to the server. Please make sure Flask is running."
            );
        } finally {
            recoveryState.busy = false;
            if (verifyCodeBtn) {
                verifyCodeBtn.disabled = false;
                verifyCodeBtn.textContent = "Verify Code";
            }
        }
    });

    // MODAL 3 SUBMIT: Save new password to Neon PostgreSQL
    formPassword?.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (recoveryState.busy) return;

        showBannerMessage(serverError3, "");

        const newPw = newPwInput?.value || "";
        const confirmPw = confirmPwInput?.value || "";
        let valid = true;

        if (
            newPw.length < 8 ||
            newPw.length > 128 ||
            !/\d/.test(newPw) ||
            !/[^A-Za-z0-9\s]/.test(newPw)
        ) {
            setError(
                newPwInput,
                "fpNewPwError",
                "Use 8–128 characters with at least one number and one symbol."
            );
            valid = false;
        } else {
            setError(newPwInput, "fpNewPwError", "");
        }

        if (!confirmPw || confirmPw !== newPw) {
            setError(confirmPwInput, "fpConfirmPwError", "Passwords do not match.");
            valid = false;
        } else {
            setError(confirmPwInput, "fpConfirmPwError", "");
        }

        if (!valid) return;

        recoveryState.busy = true;
        if (savePwBtn) {
            savePwBtn.disabled = true;
            savePwBtn.textContent = "Saving password...";
        }

        try {
            const response = await fetch(`${API_BASE}/api/user/reset-password`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    reset_token: recoveryState.resetToken,
                    new_password: newPw
                })
            });

            const data = await response.json().catch(() => ({}));
            if (!response.ok || data.status !== "success") {
                showBannerMessage(
                    serverError3,
                    data.message || "Unable to reset password."
                );
                return;
            }

            const recoveredEmail = recoveryState.email;
            closeRecoveryModals(true);

            if (recoveredEmail && !identifier.value.trim()) {
                identifier.value = recoveredEmail;
            }
            password.value = "";

            showFormError(
                data.message || "Your password has been updated. You can now sign in.",
                true
            );
            password.focus();
        } catch (error) {
            console.error("Password reset failed:", error);
            showBannerMessage(
                serverError3,
                "Unable to connect to the server. Please make sure Flask is running."
            );
        } finally {
            recoveryState.busy = false;
            if (savePwBtn) {
                savePwBtn.disabled = false;
                savePwBtn.textContent = "Save New Password";
            }
        }
    });
});