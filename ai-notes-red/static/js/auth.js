"use strict";

const form = document.querySelector("#login-form");
const error = document.querySelector("#login-error");

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    try {
        const response = await fetch("/api/auth/login", {
            method: "POST",
            headers: {"Content-Type": "application/json", Accept: "application/json"},
            body: JSON.stringify({
                email: form.elements.email.value,
                password: form.elements.password.value,
            }),
        });
        const payload = await response.json();
        if (!response.ok) {
            throw new Error(payload.detail || "Connexion impossible.");
        }
        window.location.assign("/");
    } catch (exception) {
        error.textContent = exception instanceof Error ? exception.message : "Connexion impossible.";
        error.hidden = false;
    }
});
