"use strict";

const $ = id => document.getElementById(id);

let last = null;
let snapshot = null;
let busy = false;
let fetching = false;

let chatKey = "";
let eventKey = "";
let ledgerKey = "";
let previousPhone = "";

function node(tag, cls, text) {
    const el = document.createElement(tag);

    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;

    return el;
}

const label = s => String(s ?? "unknown").replaceAll("_", " ");

function feedback(id, message, error = false) {
    $(id).textContent = message;
    $(id).dataset.error = String(error);
}

function updateText(id, value) {
    if ($(id).textContent !== String(value)) {
        $(id).textContent = value;
    }
}

/* API communication */

async function api(path, data) {
    const options = data === undefined ? {} : {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    };

    const response = await fetch(path, options);
    const result = await response.json();

    if (!response.ok) {
        throw new Error(
            typeof result.detail === "string"
                ? result.detail
                : "Request failed (" + response.status + ")"
        );
    }

    return result;
}

/* Dashboard rendering */

function render(data) {
    snapshot = data;

    for (const [key, value] of Object.entries(data.metrics)) {
        if ($(key)) updateText(key, value);
    }

    $("review").dataset.nonzero =
        String(Number(data.metrics.review) > 0);

    updateText("database", data.database);

    const providerName = data.provider?.ai_provider;

    const model =
        data.provider?.ai_model ||
        data.provider?.gemini_model;

    updateText(
        "ai-provider",
        providerName
            ? "AI: " + providerName + (model ? " · " + model : "")
            : "SMS / CRM sandbox"
    );

    $("provider").textContent = data.provider_online
        ? "● Provider online"
        : "○ Provider offline";

    $("provider").style.color = data.provider_online
        ? "var(--accent)"
        : "var(--warn)";

    updateText(
        "actual-sms",
        data.provider?.sms?.length ?? "—"
    );

    updateText(
        "ai-calls",
        data.provider?.ai_calls ?? "—"
    );

    renderConversation(data);
    renderEvents(data);
    renderLedger(data);
}

/* Live conversation */

function renderConversation(data) {
    const phone = $("phone").value;
    const conversation = $("conversation");

    updateText("contact", phone);

    const nearBottom =
        conversation.scrollHeight -
        conversation.scrollTop -
        conversation.clientHeight < 45;

    const messages = data.messages
        .filter(m => m.phone === phone)
        .reverse();

    const nextChatKey = JSON.stringify([phone, messages]);

    // Avoid rebuilding an unchanged conversation.
    if (nextChatKey === chatKey) return;

    const changedContact = phone !== previousPhone;
    const oldScroll = conversation.scrollTop;

    chatKey = nextChatKey;
    previousPhone = phone;

    conversation.replaceChildren();

    if (!messages.length) {
        conversation.append(
            node(
                "div",
                "empty",
                "Start by sending a new webhook."
            )
        );
    }

    for (const m of messages) {
        const incoming = node("div", "bubble");

        incoming.append(
            node(
                "small",
                "",
                "CUSTOMER · " + m.sid.slice(-12)
            ),
            node("div", "", m.body)
        );

        conversation.append(incoming);

        if (
            m.reply &&
            !["suppressed", "failed"].includes(m.status)
        ) {
            const outbound = node("div", "bubble outbound");

            outbound.append(
                node(
                    "small",
                    "",
                    "AGENT · " + label(m.status).toUpperCase()
                ),
                node("div", "", m.reply)
            );

            conversation.append(outbound);

        } else if (
            ["queued", "generating"].includes(m.status)
        ) {
            const typing = node("div", "typing");

            for (let i = 0; i < 3; i++) {
                const dot = node("i");
                dot.setAttribute("aria-hidden", "true");
                typing.append(dot);
            }

            typing.append(
                node(
                    "span",
                    "",
                    m.status === "generating"
                        ? "Generating reply…"
                        : "Queued for processing…"
                )
            );

            conversation.append(typing);

        } else if (
            ["suppressed", "failed", "uncertain"].includes(m.status)
        ) {
            conversation.append(
                node(
                    "small",
                    "muted",
                    "Status: " + label(m.status)
                )
            );
        }
    }

    conversation.scrollTop =
        nearBottom || changedContact
            ? conversation.scrollHeight
            : oldScroll;
}

/* Event stream */

function renderEvents(data) {
    const nextEventKey = JSON.stringify(data.events);

    if (eventKey === nextEventKey) return;

    eventKey = nextEventKey;

    const events = $("events");
    const oldScroll = events.scrollTop;

    events.replaceChildren();

    if (!data.events.length) {
        events.append(
            node(
                "div",
                "empty",
                "Events will appear as messages are processed."
            )
        );
    }

    for (const e of data.events) {
        const warning =
            /duplicate|uncertain|failed|retry|opt_out|review/
                .test(e.kind);

        const element = node(
            "div",
            warning ? "event warn" : "event"
        );

        const body = node("div");

        body.append(
            node(
                "strong",
                "",
                label(e.kind).toUpperCase()
            ),
            node(
                "small",
                "",
                e.detail + (
                    e.sid ? " · " + e.sid.slice(-12) : ""
                )
            )
        );

        element.append(
            node("i"),
            body,
            node(
                "time",
                "",
                new Date(e.created_at).toLocaleTimeString()
            )
        );

        events.append(element);
    }

    events.scrollTop = oldScroll;
}

/* Message ledger */

function renderLedger(data) {
    const nextLedgerKey = JSON.stringify(data.messages);

    if (ledgerKey === nextLedgerKey) return;

    ledgerKey = nextLedgerKey;

    const ledger = $("ledger");

    ledger.replaceChildren();

    if (!data.messages.length) {
        const tr = node("tr");
        const td = node("td", "", "No records.");

        td.colSpan = 6;

        tr.append(td);
        ledger.append(tr);
    }

    for (const m of data.messages) {
        const tr = node("tr");

        for (const value of [m.sid, m.phone, m.body]) {
            tr.append(node("td", "", value));
        }

        let td = node("td");

        td.append(
            node(
                "span",
                "state " + m.status,
                label(m.status)
            )
        );

        tr.append(
            td,
            node("td", "", m.attempts)
        );

        td = node("td");

        td.append(
            node(
                "span",
                "state " + m.crm_status,
                label(m.crm_status)
            )
        );

        tr.append(td);
        ledger.append(tr);
    }
}

/* Automatic refresh */

async function refresh() {
    if (fetching) return;

    fetching = true;

    try {
        render(await api("/api/dashboard"));

    } catch (e) {
        $("provider").textContent = "○ Console offline";
        $("provider").style.color = "var(--warn)";

        feedback("feedback", e.message, true);

    } finally {
        fetching = false;
    }
}

/* Prevent accidental concurrent UI actions */

async function action(fn, statusId = "feedback") {
    if (busy) return;

    busy = true;

    for (const id of [
        "replay",
        "burst",
        "reset",
        "ai-fault",
        "sms-fault"
    ]) {
        $(id).disabled = true;
    }

    $("form").querySelector(".primary").disabled = true;

    try {
        await fn();

    } catch (e) {
        feedback(statusId, e.message, true);

    } finally {
        busy = false;

        for (const id of [
            "reset",
            "ai-fault",
            "sms-fault"
        ]) {
            $(id).disabled = false;
        }

        $("replay").disabled = !last;
        $("burst").disabled = !last;

        $("form").querySelector(".primary").disabled = false;

        await refresh();
    }
}

/* Send a new webhook */

$("form").addEventListener("submit", e => {
    e.preventDefault();

    action(async () => {
        const body = $("body").value.trim();

        if (!body) {
            feedback(
                "feedback",
                "Enter a message first.",
                true
            );
            return;
        }

        const payload = {
            sid: "SM-demo-" + crypto.randomUUID().slice(0, 12),
            phone: $("phone").value,
            body: body
        };

        const response = await api(
            "/api/inbound",
            payload
        );

        last = payload;

        $("payload").textContent =
            JSON.stringify(last, null, 2);

        feedback(
            "feedback",
            "Webhook " + response.result +
            ". Processing runs in the background."
        );

        feedback(
            "replay-status",
            "Ready to replay the last accepted webhook."
        );
    });
});

/* Duplicate webhook testing */

$("replay").onclick = () => action(async () => {
    const result = await api("/api/inbound", last);

    const message = "Same ID replay: " + result.result;

    feedback("feedback", message);
    feedback("replay-status", message);

}, "replay-status");

$("burst").onclick = () => action(async () => {

    const results = await Promise.all(
        Array.from(
            { length: 10 },
            () => api("/api/inbound", last)
        )
    );

    const duplicates = results.filter(
        r => r.result === "duplicate"
    ).length;

    const message = duplicates + " of 10 replays blocked.";

    feedback("feedback", message);
    feedback("replay-status", message);

}, "replay-status");

/* Contact selection and quick messages */

$("phone").onchange = () => {
    if (snapshot) render(snapshot);
};

document.querySelectorAll("[data-message]").forEach(button => {
    button.onclick = () => {
        $("body").value = button.dataset.message;
        $("body").focus();
    };
});

/* Reset sandbox */

$("reset").onclick = () => action(async () => {

    if (!confirm("Clear local sandbox messages and provider state?")) {
        return;
    }

    await api("/api/reset", {});

    last = null;

    $("payload").textContent =
        "The last webhook payload will appear here.";

    feedback("feedback", "Demo reset.");

    feedback(
        "replay-status",
        "Send a webhook before replaying it."
    );

    feedback("fault-status", "No fault armed.");
});

/* Failure injection */

$("ai-fault").onclick = () => action(async () => {

    await api("/api/fault", {
        fail_ai: 1
    });

    feedback(
        "fault-status",
        "Armed: next AI request returns 503 once."
    );

}, "fault-status");

$("sms-fault").onclick = () => action(async () => {

    await api("/api/fault", {
        ambiguous_sms: true
    });

    feedback(
        "fault-status",
        "Armed: next SMS is accepted, then provider returns 502."
    );

}, "fault-status");

/* External ZIP API */

$("lookup").onclick = async () => {

    const zip = $("zip").value.trim();

    if (!/^\d{5}$/.test(zip)) {
        $("zip-status").textContent =
            "Enter a five-digit ZIP.";
        return;
    }

    $("lookup").disabled = true;

    $("zip-status").textContent =
        "Calling external API…";

    try {
        const result = await api("/api/zip/" + zip);

        $("zip-status").textContent =
            result.places
                .map(p => p.city + ", " + p.state)
                .join(" · ") +
            " — " + result.source;

    } catch (e) {
        $("zip-status").textContent = e.message;

    } finally {
        $("lookup").disabled = false;
    }
};

/* Sidebar navigation */

const pageTitles = {
    conversations: "Conversations",
    reliability: "Reliability lab",
    history: "Message history"
};

const navigationButtons = document.querySelectorAll(
    ".nav-button[data-page]"
);

navigationButtons.forEach(button => {

    button.addEventListener("click", () => {

        document.querySelectorAll(".nav-button").forEach(item => {
            item.classList.remove("active");
            item.removeAttribute("aria-current");
        });

        document.querySelectorAll(".page").forEach(page => {
            page.classList.remove("active");
        });

        button.classList.add("active");
        button.setAttribute("aria-current", "page");

        document.getElementById(button.dataset.page)
            .classList.add("active");

        $("page-title").textContent =
            pageTitles[button.dataset.page];

        if (button.dataset.page === "conversations") {
            $("conversation").scrollTop =
                $("conversation").scrollHeight;
        }
    });
});

const activeNav = document.querySelector(".nav-button.active");

if (activeNav) {
    activeNav.setAttribute("aria-current", "page");
}

/* Start application */

refresh();
setInterval(refresh, 1000);