"use strict";

const signupForm = document.querySelector("#signup-form");
const signupError = document.querySelector("#signup-error");
const inviteField = signupForm.elements.invite_code;
const inviteFromLink = new URLSearchParams(window.location.hash.slice(1)).get("invite");
if (inviteFromLink) inviteField.value = inviteFromLink;

signupForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    signupError.hidden = true;
    if (!signupForm.reportValidity()) return;
    if (signupForm.elements.password.value !== signupForm.elements.confirm_password.value) {
        signupError.textContent = "Les deux mots de passe ne correspondent pas.";
        signupError.hidden = false;
        signupForm.elements.confirm_password.focus();
        return;
    }
    const submit = signupForm.querySelector("button[type='submit']");
    submit.disabled = true;
    submit.textContent = "Création du compte…";
    try {
        const response = await fetch("/api/auth/signup", {
            method: "POST",
            headers: {"Content-Type": "application/json", Accept: "application/json"},
            body: JSON.stringify({
                invite_code: inviteField.value.trim(),
                full_name: signupForm.elements.full_name.value.trim(),
                email: signupForm.elements.email.value.trim(),
                password: signupForm.elements.password.value,
            }),
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.detail || "Impossible de créer le compte.");
        window.location.assign("/");
    } catch (exception) {
        signupError.textContent = exception instanceof Error ? exception.message : "Impossible de créer le compte.";
        signupError.hidden = false;
    } finally {
        submit.disabled = false;
        submit.innerHTML = 'Créer mon compte <span aria-hidden="true">→</span>';
    }
});
