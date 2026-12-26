# Four-minute walkthrough (practice and personalize)

This implementation was prepared with coding assistance. Explain what you understand and what you personally tested or changed. Do not claim live Twilio, OpenAI, Supabase, or real customer delivery unless you have configured and verified those accounts.

## 0:00–0:30 — Overview

Hi, I'm Moksh Garg. I'm a mechanical engineering undergraduate interested in applied AI and backend automation. LeadRelay AI is an insurance intake demo that focuses on reliability across APIs. The application is a FastAPI backend with a durable database queue, a background worker and separate provider adapters.

## 0:30–1:15 — Demo

[Reset the demo, select auto inquiry, send. Then send the ZIP response.]
The dashboard sends a synthetic inbound webhook, and the API acknowledges it after storing it. A worker picks up the message, calls the provider service over HTTP and persists the reply before sending. This demo uses a separate local provider simulator so no actual SMS is sent. After the contact provides an insurance type and ZIP, the CRM adapter receives the qualified contact. The optional ZIP lookup calls a real public external API if internet is available.

## 1:15–2:00 — Architecture

[Show leadrelay/app.py, db.py and providers.py.]
The webhook handler, data layer and provider adapters are separated. This makes the provider integrations replaceable and easier to test. The demo runs on SQLite, and there is a PostgreSQL adapter that can be configured for Supabase. Twilio and OpenAI adapters require live credentials and are not active in this recording.

## 2:00–3:15 — Reproduce and explain the bug

[Run reproduce_race.py, then replay a webhook ten times in the console.]
The race reproduction demonstrates why checking whether an incoming message ID exists before separately inserting it can fail. Both requests can see an absent ID at the same time. The demo uses a unique database constraint and an atomic insert-on-conflict. Only one request queues work. The remaining requests are acknowledged as duplicates. The provider simulator records accepted outbound requests independently, so I can cross-check the count.
[Arm the ambiguous SMS fault and send a new message.]
Another failure is when an SMS provider accepts the request but returns an error. Retrying immediately may send another message. Here a durable send intent and uncertain status prevent blind replay. In production I would reconcile with the provider and operator before deciding whether a resend is appropriate.

## 3:15–4:00 — Tests and close

[Run the unittest command. Show the repository.]
The test suite checks simultaneous duplicates, transient AI failures, opt-outs, CRM handoff and interrupted sends. This is a small demonstration that still needs live-provider verification and production safeguards. I wanted to focus on the kind of integration and reliability challenges that matter when working with business systems. Thank you for reviewing my application.

## Written application answer

I would use the unique incoming message ID supplied by the SMS provider as an idempotency key. The webhook would atomically insert that ID into PostgreSQL under a UNIQUE constraint and only queue a reply when the insert succeeds, so even simultaneous webhook retries cannot trigger duplicate processing. I would persist the outbound send intent and delivery state separately, acknowledge duplicate incoming requests without sending anything, retry only operations that are safe to repeat, and flag ambiguous SMS API timeouts for reconciliation instead of blindly resending.

## Actual integration bug encountered during development

The first full demo launch failed in an environment that set a SOCKS proxy but lacked the optional SOCKS transport dependency. The localhost provider should never depend on an external proxy. The fix set `trust_env=False` for sandbox HTTP clients and local dashboard/fault/reset requests. The next isolated end-to-end run successfully exercised both local HTTP services. The race-condition demonstration above is an intentional reproduction, rather than a claim of an incident in a live deployment.
