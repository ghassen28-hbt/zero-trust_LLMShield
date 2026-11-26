"use strict";

const roleLabels = {
    director: "Directeur",
    supervisor: "Superviseur",
    employee: "Employé",
};

function initials(fullName) {
    return fullName.split(/\s+/u).filter(Boolean).slice(0, 2)
        .map((part) => part[0].toLocaleUpperCase("fr-FR")).join("") || "U";
}

async function loadCurrentUser() {
    const cards = document.querySelectorAll("[data-current-user]");
    if (!cards.length) return;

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
    } catch {
        // The account panel stays hidden if the session cannot be loaded.
    }
}

loadCurrentUser();
