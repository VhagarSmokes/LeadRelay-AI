# LeadRelay AI

[Open the live demo](https://leadrelay-ai-beta.vercel.app)

Use fictional data only. The hosted demo uses simulated AI, SMS and CRM, with temporary SQLite storage shared by visitors on each instance. Dashboard refreshes drive processing. The Vercel deployment is a separate snapshot.

A reliability-focused AI automation system for insurance
lead qualification, SMS webhook processing and CRM handoffs.

LeadRelay AI combines conversational AI with durable message
processing, duplicate prevention, failure recovery and an
interactive operations dashboard.

## Key Features

- Live Google Gemini API integration
- Context-aware insurance lead qualification
- Asynchronous webhook processing
- Database-enforced webhook deduplication
- Concurrent duplicate request protection
- Automatic retry of temporary AI failures
- Ambiguous SMS acceptance handling
- CRM handoff duplicate prevention
- SMS opt-out handling
- Persistent message history and event logs
- External ZIP code validation API
- Interactive reliability testing dashboard
- Automatically generated REST API documentation

## Technology Stack

| Component | Technology |
|-----------|------------|
| Language | Python |
| Backend | FastAPI |
| AI | Google Gemini API |
| Database | SQLite |
| HTTP Client | HTTPX |
| Frontend | HTML, CSS, JavaScript |
| Server | Uvicorn |
| Validation | Pydantic |
| Testing | Python unittest |
| CI | GitHub Actions configuration |

## System Architecture

```mermaid
flowchart TD
    A[Incoming SMS Webhook] --> B[FastAPI Validation]
    B --> C[SQLite Durable Inbox]
    C --> D[Duplicate Prevention]
    D --> E[Background Worker]
    E --> F[Google Gemini API]
    F --> G[Persist AI Response]
    G --> H[Sandbox SMS Provider]
    H --> I{Acceptance Status}
    I -->|Accepted| J[CRM Handoff]
    I -->|Uncertain| K[Manual Review]
    J --> L[Operations Dashboard]
    K --> L
```

## Installation

Clone the repository and open the project folder.

Create a virtual environment:

```powershell
python -m venv .venv
```

Install dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install google-genai
```

## Gemini Configuration

Create a `.env` file in the project root.

```env
MODE=demo
AI_PROVIDER=gemini
GEMINI_API_KEY=YOUR_API_KEY
GEMINI_MODEL=gemini-3.5-flash-lite
DATABASE_URL=sqlite:///leadrelay.sqlite3
SANDBOX_URL=http://127.0.0.1:8765
```

Use a Gemini model available to your API project.

Never commit the `.env` file or API credentials.

The deterministic demo provider can also be used instead
of Gemini with `AI_PROVIDER=demo`.

## Running the Application

```powershell
.\.venv\Scripts\python.exe run_demo.py
```

Dashboard:

http://127.0.0.1:8000

API documentation:

http://127.0.0.1:8000/docs

Provider health:

http://127.0.0.1:8765/health

On macOS or Linux, replace the Windows Python executable
path with `.venv/bin/python`.

## Reliability Engineering

### Webhook Idempotency

Each incoming message contains a unique message ID.

A database uniqueness constraint prevents repeated webhook
requests carrying the same ID from creating duplicate jobs.

The system acknowledges incoming messages after durable
persistence and processes them asynchronously.

### Failure Recovery

Temporary AI errors are retried. Generated replies are
persisted before the outbound SMS request.

If an SMS provider accepts a request but returns an ambiguous
error, the message is flagged for review rather than
automatically sending another SMS.

### CRM Duplicate Prevention

During development, repeated messages from an already
qualified contact resulted in redundant CRM requests.

The workflow was updated to check existing CRM handoff
states before initiating another handoff.

A regression test verifies that sequential qualified messages
from the same contact receive individual replies without
repeating the CRM handoff.

## Automated Testing

Run the test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Verified Results

| Test | Result |
|------|--------|
| Sequential webhook replay | Passed |
| Concurrent duplicate webhooks | Passed |
| AI retry and recovery | Passed |
| AI retry exhaustion | Passed |
| Ambiguous SMS acceptance | Passed |
| Explicit provider rejection | Passed |
| SMS opt-out suppression | Passed |
| CRM handoff | Passed |
| CRM duplicate prevention | Passed |
| Crash during outbound send | Passed |
| API validation and acknowledgement | Passed |

**11/11 automated tests passed.**

The automated tests use stub providers and temporary databases.

The local dashboard was also manually tested with live Gemini
responses, concurrent webhook replay, simulated provider
failure recovery and the external Zippopotam.us API.

## Demonstration Scope

Google Gemini and Zippopotam.us are live external API
integrations.

SMS and CRM providers are simulated through a separate
local HTTP service. No real SMS messages are sent.

Only fictional customer contacts should be used.

## Limitations

- Designed as a single-worker engineering demonstration.
- No real carrier delivery confirmation.
- No actual appointment scheduling or callback service.
- No guaranteed exactly-once delivery across external APIs.
- Gemini API usage is subject to model availability and quotas.
- Multi-worker CRM synchronization requires additional
  concurrency controls.
- Prompt instructions are not a complete security boundary.
- Production deployment requires authentication, monitoring,
  reconciliation, consent management and additional testing.

Optional live provider adapters and PostgreSQL support
are included but have not been validated against live accounts.

## Author

Moksh Garg

Developed through iterative implementation, AI-assisted
development, debugging and hands-on testing.