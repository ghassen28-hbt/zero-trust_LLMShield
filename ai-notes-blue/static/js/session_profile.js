"use strict";

const roleLabels = {
    director: "Director",
    supervisor: "Supervisor",
    employee: "Employee",
};

function initials(fullName) {
    return fullName.split(/\s+/u).filter(Boolean).slice(0, 2)
        .map((part) => part[0].toLocaleUpperCase("fr-FR")).join("") || "U";
}

async function loadCurrentUser() {
    const cards = document.querySelectorAll("[data-current-user]");
    const managerOnly = document.querySelectorAll("[data-manager-only]");
    const invitePanel = document.querySelector("#invite-panel");
    if (!cards.length && !managerOnly.length && !invitePanel) return;

    try {
        const response = await fetch("/api/auth/me", {headers: {Accept: "application/json"}});
        if (!response.ok) return;
        const user = await response.json();
        cards.forEach((card) => {
            card.querySelector("[data-current-user-name]").textContent = user.full_name;
            card.querySelector("[data-current-user-role]").textContent = roleLabels[user.role] || user.role;
            card.querySelector("[data-current-user-initials]").textContent = initials(user.full_name);
            card.hidden = false;
        });
        // Management surfaces are hidden for roles without the permission.
        managerOnly.forEach((element) => {
            element.hidden = !user.can_manage_users;
        });
        if (invitePanel) {
            invitePanel.hidden = !user.can_manage_users;
        }
    } catch {
        // The account panel stays hidden if the session cannot be loaded.
    }
}

function csrfToken() {
    const match = document.cookie.split(";").map((part) => part.trim())
        .find((part) => part.includes("_csrf="));
    return match ? decodeURIComponent(match.slice(match.indexOf("=") + 1)) : "";
}

function setupLogout() {
    const form = document.querySelector(".sidebar-logout");
    if (!form) return;
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const token = csrfToken();
        try {
            await fetch("/api/auth/logout", {
                method: "POST",
                headers: token ? {"X-CSRF-Token": token} : {},
                credentials: "same-origin",
            });
        } catch {
            // Still leave the protected page if the request fails.
        }
        window.location.assign("/login");
    });
}

loadCurrentUser();
setupLogout();
