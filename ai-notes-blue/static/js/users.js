"use strict";

const inviteForm = document.querySelector("#invite-form");
const membersList = document.querySelector("#members-list");
const membersError = document.querySelector("#members-error");
const inviteMessage = document.querySelector("#invite-message");
const inviteResult = document.querySelector("#invite-result");
const roleNames = {director: "Director", supervisor: "Supervisor", employee: "Employee"};

function csrfHeader() {
    const token = document.cookie.split(";").map((part) => part.trim())
        .find((part) => part.startsWith("ai_notes_blue_csrf="))?.slice("ai_notes_blue_csrf=".length);
    return token ? {"X-CSRF-Token": decodeURIComponent(token)} : {};
}

async function api(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {Accept: "application/json", ...(options.body ? {"Content-Type": "application/json"} : {}),
            ...(options.method && options.method !== "GET" ? csrfHeader() : {}), ...options.headers},
    });
    const payload = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(payload?.detail || "Une erreur est survenue.");
    return payload;
}

async function loadMembers() {
    try {
        const profile = await api("/api/auth/me");
        if (!profile.can_manage_users) throw new Error("Member management is reserved for authorized managers.");
        const users = await api("/api/auth/users");
        membersList.replaceChildren();
        if (!users.length) {
            const empty = document.createElement("p");
            empty.className = "field-hint";
            empty.textContent = "No members to display.";
            membersList.append(empty);
            return;
        }
        for (const user of users) {
            const row = document.createElement("article");
            row.className = "member-row";
            const identity = document.createElement("div");
            const name = document.createElement("strong");
            name.textContent = user.full_name;
            const email = document.createElement("span");
            email.textContent = user.email;
            identity.append(name, email);
            const badge = document.createElement("span");
            badge.className = `member-role ${user.is_active ? "" : "is-inactive"}`;
            badge.textContent = user.is_active ? roleNames[user.role] || user.role : "Disabled";
            row.append(identity, badge);
            membersList.append(row);
        }
    } catch (error) {
        membersList.replaceChildren();
        membersError.textContent = error instanceof Error ? error.message : "Could not load the members.";
        membersError.hidden = false;
    }
}

inviteForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    inviteMessage.hidden = true;
    inviteResult.hidden = true;
    const button = inviteForm.querySelector("button[type='submit']");
    button.disabled = true;
    try {
        const invitation = await api("/api/auth/invites", {
            method: "POST", body: JSON.stringify({role: inviteForm.elements.role.value}),
        });
        const signupUrl = new URL(invitation.signup_url, window.location.origin);
        signupUrl.hash = new URLSearchParams({invite: invitation.invite_code}).toString();
        document.querySelector("#invite-link").value = signupUrl.href;
        document.querySelector("#invite-expires").textContent = `Invitation valable jusqu’au ${new Date(invitation.expires_at).toLocaleString("fr-FR")} et utilisable une seule fois.`;
        inviteResult.hidden = false;
        inviteMessage.textContent = "Invitation created. Copy the link and share it with the new member.";
        inviteMessage.hidden = false;
    } catch (error) {
        inviteMessage.className = "auth-message auth-message-error";
        inviteMessage.textContent = error instanceof Error ? error.message : "Could not create the invitation.";
        inviteMessage.hidden = false;
    } finally {
        button.disabled = false;
    }
});

document.querySelector("#copy-invite-link").addEventListener("click", async () => {
    const input = document.querySelector("#invite-link");
    try {
        await navigator.clipboard.writeText(input.value);
    } catch {
        input.select();
        document.execCommand("copy");
    }
    const button = document.querySelector("#copy-invite-link");
    button.textContent = "Copied";
    window.setTimeout(() => { button.textContent = "Copy"; }, 1800);
});

loadMembers();
