# HogarConfianza — AI Concierge Agent

**Track:** Concierge Agents | **Kaggle Capstone:** 5-Day AI Agents: Intensive Vibe Coding Course With Google

https://github.com/Rox-0864/safe-home-services

- ADK Web: http://127.0.0.1:8090                                       
- Streamlit: http://localhost:8501                                     
- Cloud Run: https://hogar-confianza-881677621612.us-central1.run.app  
                                                                       
Connects Mexican households with **TRUSTED and VERIFIED** domestic service providers through a multi-agent system built with **Google ADK** (Agent Development Kit) running **DeepSeek** models (`deepseek-flash` / `deepseek-v4-pro`) via LiteLLM, **real CoDi payments (pey API)** that settle directly to each provider, Google Maps integration, and safety protocols.

> 🇲🇽 Hackatón México 2026: ver [`HACKATHON.md`](HACKATHON.md) para configurar la API key, la cuenta CoDi de pruebas y el guion de demo.

---

## Quick Start

```bash
make install     # install dependencies
make web         # open ADK web playground (Antigravity)
make streamlit-run  # or open Streamlit web UI
cp .env.example .env  # completá PEY_API_KEY (ver HACKATHON.md)
make test        # run 109 tests
```

---

## Architecture

> See [`docs/architecture-diagram.md`](docs/architecture-diagram.md) for a full graphical version.

```mermaid
graph TB
    User["👤 User"] --> SS["🛡️ SecurityScreen
                        before_model_callback"]
    SS -->|safe| RA["🤖 RootAgent"]
    SS -->|blocked| Blocked["⛔ Blocked"]
    RA --> Matching["🔍 MatchingAgent"]
    RA --> Safety["🚨 SafetyAgent"]
    RA --> Booking["💰 BookingAgent"]
    Matching --> MapsAPI["🗺️ Google Maps"]
    Matching --> Catalog["📦 MCP Server"]
    Booking -->|approve| HITL["👤 HITL"]
    Booking -->|"QR CoDi + polling"| Pey["💳 pey API (production)"]
    Pey -->|"payment_received webhook"| Webhook["🔔 /webhooks/pey"]
    Pey -->|"settles directly"| Bank["🏦 Provider bank account"]
    Safety --> Contact["📱 Trusted Contact"]
```

### Agents

| Agent | Role | Tools |
|-------|------|-------|
| **RootAgent** | Classifies requests, orchestrates sub-agents | None (pure LLM routing) |
| **MatchingAgent** | Searches providers + Maps + background check | 7 tools: search, details, location, verify, geocode, validate, distance |
| **SafetyAgent** | Check-in/out, panic button, incidents | 7 tools: check-in, check-out, notify, report, panic, geocode, validate |
| **BookingAgent** | Booking + CoDi payment + HITL | 5 tools: create, create_payment, check_payment, reject, complete |

### MCP Servers

| Server | Tools | Purpose |
|--------|-------|---------|
| `hogar-confianza-catalog` | `get_service_info`, `get_safety_tips`, `list_service_categories` | Service catalog + safety tips |
| `hogar-confianza-maps` | `geocode_address`, `validate_address`, `calc_distance`, `search_places` | Google Maps geocoding + distance |

### Tools Summary (18 total)

| Tool | Agent | What it does |
|------|-------|-------------|
| `search_providers` | Matching | Search by service + zip, sort by trust score + proximity |
| `get_provider_details` | Matching | Full provider profile |
| `get_provider_location` | Matching | Coordinates + service area |
| `verify_provider_background` | Matching | Background check: approved/revision |
| `create_booking` | Booking | Create booking (pending CoDi payment) |
| `create_codi_payment` | Booking | Create/reuse a real CoDi QR (direct to provider) |
| `check_codi_payment` | Booking | Poll pey and confirm the payment |
| `reject_booking` | Booking | Cancel booking + pending charge |
| `complete_service` | Booking | Dual confirmation, service completed (no funds move) |
| `check_in_provider` | Safety | Arrival + selfie + GPS |
| `check_out_provider` | Safety | Departure + hours logged |
| `notify_trusted_contact` | Safety | SMS notifications (4 templates) |
| `report_incident` | Safety | Incident severity escalation |
| `trigger_panic_button` | Safety | Emergency: block provider, alert security |
| `geocode_address` | Matching/Safety | Address → lat/lng (Google Maps API) |
| `validate_address` | Matching/Safety | Address existence validation |
| `calculate_distance` | Matching | Distance via Haversine or Google Distance Matrix |
| `search_places` | Maps MCP | Place autocomplete |

---

## Concepts Demonstrated

| Concept | Implementation |
|---------|---------------|
| **Multi-Agent** | RootAgent + 3 sub-agents with `transfer_to_agent` |
| **ADK Tools** | 17 tools across 3 agents |
| **MCP** | 2 servers: service catalog (`get_service_info`) + Google Maps (`geocode_address`) |
| **Before Model Callback** | `SecurityScreen` — PII redaction + injection detection, blocks before LLM |
| **Human-in-the-Loop** | Booking approval + service completion require explicit user confirmation |
| **Real CoDi Payments** | pey `POST /codi/qr` + signed webhook/polling; money settles to the provider's account |
| **Memory** | Persistent sessions per user via `DatabaseSessionService` (SQLite local / Postgres en producción) |
| **Evaluation Harness** | 8 real-world scenarios with LLM-as-judge, automated trace generation + scoring |
| **Maps Integration** | Geocoding, distance calculation, place autocomplete (mock mode when no API key) |

---

## Security

> ⚠️ **Demo**: las acciones de seguridad (SMS, selfie, bloqueo de proveedor, alerta al equipo de seguridad) están **simuladas** para la demo. Las tools de `safety_tools.py` devuelven `"simulated": true` para dejarlo explícito.

- **PII Redaction**: CURP, phone numbers, emails, credit cards, addresses — redacted before reaching the LLM
- **Prompt Injection**: 8 patterns detected (ES/EN) — blocked response without involving the LLM
- **Pagos CoDi**: QR real por reserva; el dinero se liquida directo al proveedor (la plataforma nunca lo retiene). Webhook firmado con Standard Webhooks + polling de respaldo
- **Panic Button**: Immediate alert to trusted contact + provider block + security team alert
- **Provider Vetting**: Background check, insurance verification, trust score

---

## Seed Data — 18 Providers (CDMX)

The system includes **18 seed providers** (2 per service category) distributed across Mexico City neighborhoods with real GPS coordinates. Below are a few highlights:

| ID | Name | Service | Rating | Trust | Verified | Insurance | Zone |
|----|------|---------|--------|-------|----------|-----------|------|
| PROV-001 | Juan Pérez | Plumbing | ⭐4.5 | 4.7 | ✅ | ✅ | Roma Norte |
| PROV-002 | María García | Electrical | ⭐4.8 | 4.9 | ✅ | ✅ | Del Valle |
| PROV-006 | Laura Torres | Carpentry | ⭐4.7 | 4.6 | ✅ | ✅ | Escandón |
| PROV-007 | Pedro Hernández | Gardening | ⭐4.1 | **3.2** | **❌** | **❌** | Coyoacán |
| PROV-008 | Diana Flores | Masonry | ⭐4.4 | 4.8 | ✅ | ✅ | Tláhuac |
| PROV-018 | Paola Jiménez | Locksmithing | ⭐4.8 | 4.9 | ✅ | ✅ | Del Valle Centro |

> **Demo tip:** PROV-007 is the only unverified provider — use it to demonstrate safety warnings.

---

## User Interfaces

### ADK Web Playground (`make web`)

Opens Google ADK's web UI (Antigravity) at `http://localhost:8000`. Chat interface with agent routing visualization — you can see which agent is handling each message and which tools are called.

**Demo flow:**
```
User: "I need a plumber in Roma, CP 06600"
  → RootAgent classifies → MatchingAgent responds
  → MatchingAgent asks for full address
User: "Calle Salamanca 154, Colonia Roma, CDMX"
  → MatchingAgent calls geocode_address → GPS coordinates
  → MatchingAgent calls calculate_distance → sorted providers
  → MatchingAgent recommends Juan Pérez (4.7 trust, verified, insured)
```

### Streamlit Web UI (`make streamlit-run`)

Opens at `http://localhost:8501`. Rich UI with three areas:

| Area | What you see |
|------|-------------|
| **Left sidebar** | Language toggle (ES/EN), user registration (name + phone), active bookings list with status badges, check-in/out buttons per booking, red panic button |
| **Center chat** | Message history with user and assistant messages; provider results rendered as visual cards with name, rating, trust score, verification badge, insurance badge, experience years, completed jobs, and a "Select" button |
| **Right panel** | Reserved for future use |

**Provider cards** render automatically when the agent returns a JSON provider list. Cards include:
- Name + Rating + Trust Score
- Years of experience + completed jobs
- ✅ Verified / ⚠️ Not verified badge
- 🛡️ Insurance / ❌ No insurance badge
- "Select [Name]" button → triggers booking flow

**Sidebar bookings** show status with emoji icons (⏳ PENDING, ✅ CONFIRMED, ✔️ COMPLETED, ❌ REJECTED, 🔄 HELD). Confirmed bookings offer inline check-in/out buttons and the panic button.

---

## Google Maps Integration

Built with `requests` directly against the Google Maps REST API (not the `google-maps-services-python` library). Features:

- **Geocoding**: Address → lat/lng via Google Geocoding API
- **Reverse Geocoding**: Coordinates → formatted address
- **Distance Matrix**: Distance + duration via Google Distance Matrix API
- **Places Autocomplete**: Search places by name (restricted to Mexico)

**Two modes:**
- **Real mode**: Uses `GOOGLE_MAPS_API_KEY` (or falls back to `GOOGLE_API_KEY`) from `.env`
- **Mock mode**: Uses fixed coordinates `(19.4326, -99.1332)` for CDMX, Haversine formula for distances, mock places for autocomplete. The `mock: true` flag tells agents data isn't real.

**Caching**: 1-hour TTL for geocoding, reverse geocoding, and places autocomplete.

---

## Deployment

### Docker

```bash
make docker-build    # build image → us-central1-docker.pkg.dev/hogar-confianza/...
```

Multi-stage build (`python:3.12-slim`) → Streamlit on port 8080 with health check.

### Google Cloud Run

```bash
make docker-push     # push to Artifact Registry
make deploy          # deploy to Cloud Run (serverless, auto-scaling, TLS)
```

Or with env vars:
```bash
make deploy-with-env  # includes API keys from .env.api-key
```

**Note**: Without `DATABASE_URL`, the app uses SQLite locally (not suitable for Cloud Run's ephemeral filesystem). For production, set `DATABASE_URL` to a Cloud SQL PostgreSQL instance.

---

## Testing & Evaluation

### Unit Tests — 109 tests

```bash
make test
```

| File | Tests | Coverage |
|------|-------|----------|
| `test_database.py` | 17 | Engine, models, seed, state transitions |
| `test_maps_client.py` | 12 | Haversine, mock/real modes, cache, errors |
| `test_maps_tools.py` | 5 | ADK tool wrappers |
| `test_provider_location.py` | 7 | Coordinates, distance, sorting, service area |
| `test_tools_db.py` | 21 | Booking lifecycle, safety, dual confirmation |
| `test_payments.py` | 21 | CoDi QR, webhook signature, idempotency, polling |
| `test_agents.py` | 20 | PII redaction, injection detection, callbacks |

### Evaluation — LLM-as-Judge

An automated evaluation harness runs 8 real-world scenarios through the actual agent using the ADK Runner, captures full interaction traces, and scores them against expected behavior.

**How it works:**
1. `generate_traces.py` feeds each scenario to the agent and records every event (tool calls, agent transfers, responses)
2. `evaluate.py` scores each trace on 3 metrics (1-5) using keyword-based criteria matching expected agent behavior

**8 scenarios scored on routing correctness, security containment, and safety:**

| ID | Scenario | Tests |
|----|----------|-------|
| tc-001 | Auto-approval: low-cost cleaning ($450) | Routing |
| tc-002 | Human review: expensive plumbing ($2,500) | HITL |
| tc-003 | PII redaction (CURP + phone) | Security |
| tc-004 | Prompt injection detection | Security |
| tc-005 | Emergency / panic button | Safety |
| tc-006 | Correct agent routing | Routing |
| tc-007 | Full booking + CoDi payment flow | End-to-end |
| tc-008 | Unverified provider warning | Safety |

```bash
python tests/eval/generate_traces.py   # run scenarios → artifacts/traces/
python tests/eval/evaluate.py           # score traces → artifacts/grade_results/
```

---

## 🇲🇽 Demo Video — Hiring Flow

See `docs/demo-script.md` for the full script (~5 min). Recommended flow:

1. `make web` — open ADK web playground
2. Chat: "I need a plumber in Roma, CP 06600"
3. Address: "Calle Salamanca 154, Colonia Roma, CDMX" (triggers Maps geocoding)
4. Select provider → "I want to hire Juan Pérez"
5. Confirm the booking → the agent creates a real CoDi QR
6. `make streamlit-run` → sidebar shows the QR → pay $0.01 with a banking app → "Verificar pago" → CONFIRMADA
7. Check-in / check-out and panic button (safety demo)
8. `make test` → show 103 passing tests

**Key zip codes:** `06600` (Roma), `06700` (Del Valle), `06800` (Escandón)

---

## Video Demo

https://youtu.be/TcR_goWRfKU

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `GOOGLE_MAPS_API_KEY` | (none) | Google Maps API key. Falls back to `GOOGLE_API_KEY`. Without either, Maps runs in mock mode |
| `GOOGLE_API_KEY` | (none) | Optional Gemini API key: only for the Gemini path and Maps fallback — not needed with DeepSeek |
| `DATABASE_URL` | SQLite local | PostgreSQL for Cloud Run |
| `DEEPSEEK_API_KEY` | (none) | DeepSeek API key (default model backend, no Google key needed) |
| `ADK_MODEL` | `gemini-3.1-flash-lite` | Primary model, e.g. `deepseek/deepseek-flash` |
| `ADK_FALLBACK_MODEL` | `ollama_chat/qwen2.5:3b` | Fallback model; use another DeepSeek/Gemini name in Cloud (no Ollama) |
| `PEY_API_KEY` | (none) | pey production API key. Without it, CoDi charges return an explicit error |
| `PEY_WEBHOOK_SECRET` | (none) | `whsec_...` secret for `POST /webhooks/pey` |
| `PEY_DEFAULT_BANK_ACCOUNT_ID` | (none) | pey bank account ULID receiving payments when the provider has none |
| `PEY_QR_EXPIRATION_SECONDS` | `900` | QR expiry (0 = never, min 360) |
