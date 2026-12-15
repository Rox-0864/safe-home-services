# Hackatón México 2026 — HogarConfianza + CoDi (pey)

Esta guía cubre lo que pide el hackatón: **una integración real y demostrable de CoDi**
(mensaje de cobro + reacción al resultado), con el dinero liquidado **directo al proveedor**
del servicio. No hay escrow ni pagos simulados: cada reserva genera un QR real contra la
API de producción de pey y el estado de la reserva cambia cuando el pago se confirma.

---

## 1. Cómo funciona

```
 Cliente (Streamlit)
        │  pide un servicio
        ▼
  Agente ADK (BookingAgent)
        │  create_booking  → reserva en PENDIENTE_PAGO
        │  create_codi_payment
        ▼
  PaymentService ──POST /codi/qr──►  pey (api.pey.mx)
        │                                   │
        │◄──── qrString + qrImage ──────────┘
        │
        ▼
  QR en pantalla  ── el cliente paga con su app bancaria (CoDi)
        │
        │   ┌──────── webhook firmado (producción) ────────┐
        └──►│ POST /webhooks/pey  (Standard Webhooks)      │
            └──────────────────────────────────────────────┘
        │
        └── polling GET /transaction/codi/qr/{id}  (demo)
        ▼
  webhook-id idempotente + transactionId único
        ▼
  PaymentDB → PAGADO   ·   BookingDB → CONFIRMADA
        ▼
  El agente responde "pago recibido" y la reserva queda confirmada.
```

**Por qué polling en la demo y webhook en producción:** el demo corre en un único servicio
Streamlit con SQLite. El webhook necesita una URL pública y, si corre en otro servicio de
Cloud Run, una base compartida (Postgres). Ambos caminos están implementados y testeados;
la demo usa polling para no depender de infraestructura extra.

> **Evidencia E2E (14 dic 2026):** reserva `BK-20261214-DEMO01`, QR `359431f36e` con
> `bankAccountId` del proveedor, pago CoDi real de $0.01 desde la app de **Banco Azteca**.
> pey devolvió la transacción `01M9VGXYY7CG7EAKS268YE6JX4` (status `PAID`, método `CODI`);
> `PaymentService.sync_charge` dejó el pago en `PAGADO` y la reserva en `CONFIRMADA` con
> `escrow_held=False` (liquidación directa al proveedor). Un segundo pago desde Banamex
> (reserva `BK-20261214-E13161`, QR `35443cace3`, `trackingKey 085903527784334864`) también
> quedó registrado, pero **~70 minutos después** (tx `01M9VJSH24A9M1ZB704T1CMYD3`,
> `bankCode 40002`): la conciliación de pey depende del banco pagador.

---

## 2. Cumplimiento (reglas de la API)

| Regla | Cómo se cumple |
|-------|----------------|
| Prohibido agregar/retener fondos de terceros | No hay escrow. Cada cobro incluye `bankAccountId` del proveedor (o la cuenta por defecto configurada). La plataforma nunca toca el dinero. |
| Dispersión a terceros permitida | `ProviderPaymentAccountDB` guarda la cuenta pey de cada proveedor y se pasa como `bankAccountId` en `POST /codi/qr`. |
| Sin datos de tarjeta | CoDi se paga desde la app bancaria del cliente; la plataforma solo recibe el QR y el evento. |
| Secretos solo en el servidor | `PEY_API_KEY` y `PEY_WEBHOOK_SECRET` viven en variables de entorno; nunca llegan al LLM ni al navegador. |
| Webhooks auténticos | Firma HMAC-SHA256 de Standard Webhooks (`webhook-id`, `webhook-timestamp`, `webhook-signature`) con tolerancia de 300 s y comparación en tiempo constante. |
| Idempotencia | Dedupe por `webhook-id` y por `transactionId`; reintentos de pey no duplican el pago. |

> La cuenta por defecto (`PEY_DEFAULT_BANK_ACCOUNT_ID`) debe ser una cuenta de **pruebas o
> del proveedor**, nunca la cuenta de la plataforma. Si no se configura, el cobro usa la
> cuenta vinculada a la API key (pey omite `bankAccountId`); sirve para el demo, pero en
> producción cada proveedor debe registrar su propia CLABE.

---

## 3. Setup (10–20 minutos)

### 3.1 Cuenta y API key

1. Creá la cuenta en <https://portal.pey.mx>.
2. En **Developers** generá una **API key** (producción, `https://api.pey.mx`). No hay sandbox.
3. En **Finance** agregá una cuenta CoDi. Para pruebas podés usar la CLABE de test
   **`012180015826225713`**: se activa al instante, acepta **solo $0.01** y el dinero
   **no se devuelve**.
4. Copiá `.env.example` a `.env` y completá:

```bash
PEY_API_KEY=tu_api_key
# Opcional: ULID de una bank account de pey. Si lo omitís, se usa la cuenta vinculada a la API key.
# PEY_DEFAULT_BANK_ACCOUNT_ID=
PEY_WEBHOOK_SECRET=whsec_...       # solo si vas a usar webhooks
PEY_QR_EXPIRATION_SECONDS=900      # 0 = sin vencimiento (mínimo 360)
```

### 3.2 Dependencias

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
cp .env.example .env   # completá las variables
make test              # 109 tests
```

### 3.3 Registrar la cuenta del proveedor (opcional)

Con la cuenta vinculada a la API key alcanza para el demo. Para que cada proveedor cobre
en su propia cuenta:

```bash
make pey
.venv/bin/python -m hogar_confianza.payments.cli register-bank-account \
  --provider-id PROV-001 \
  --clabe 012180015826225713 \
  --name "Juan Pérez" \
  --entity PERSON
```

El comando imprime el `bank_account_id`; guardalo en `ProviderPaymentAccountDB` (lo hace
el propio comando) o usalo como `PEY_DEFAULT_BANK_ACCOUNT_ID`.

### 3.4 Levantar la app

```bash
make streamlit-run   # UI en http://localhost:8501
```

---

## 4. Demo de 3 minutos

1. **00:00** — `make streamlit-run`, abrir la UI.
2. **00:15** — "Necesito un plomero en Roma, CP 06600".
3. **00:45** — el agente muestra proveedores y el cliente elige uno.
4. **01:15** — confirmar la reserva: el agente crea el **QR real de CoDi** (queda en
   `PENDIENTE_PAGO`) y la UI lo muestra.
5. **01:45** — pagar **$0.01** escaneando el QR desde la app bancaria.
6. **02:15** — "Verificar pago" (o el polling automático cada 5 s): la reserva pasa a
   **CONFIRMADA** y el agente confirma el pago.
7. **02:40** — check-in, check-out y botón de pánico (las tools de seguridad están
   simuladas y lo declaran).
8. **03:00** — `make test`: 109 tests, incluidos los del webhook firmado y la idempotencia.

**Zip codes útiles:** `06600` (Roma), `06700` (Del Valle), `06800` (Escandón).

---

## 5. Probar la API sin la UI

```bash
# Crear un QR de $0.01 (imprime id, qrString y si hay imagen)
.venv/bin/python -m hogar_confianza.payments.cli create-qr --amount 0.01 --concept "Prueba CoDi" --num-ref 1

# Consultar el estado (PENDING | PAID)
.venv/bin/python -m hogar_confianza.payments.cli status <IDC>

# Detalle de una transacción
.venv/bin/python -m hogar_confianza.payments.cli transaction <transactionId>
```

### Webhook (opcional, producción)

1. `make webhook` (FastAPI en `:8080`).
2. Exponé el puerto con ngrok: `ngrok http 8080`.
3. En **Developers → Webhooks** del portal registrá
   `https://<tu-url>/webhooks/pey`, evento `codi.qr.payment_received`.
4. Copiá el secreto `whsec_...` a `PEY_WEBHOOK_SECRET` y reiniciá.

Verificación manual:

```bash
curl -i -X POST http://localhost:8080/webhooks/pey -H 'Content-Type: application/json' -d '{}'
# 400 sin firma válida
```

---

## 6. Qué es real y qué es demo

| Pieza | Estado |
|-------|--------|
| Cobro CoDi (`POST /codi/qr`) | **Real**, API de producción |
| Confirmación por polling / webhook firmado | **Real** |
| Liquidación al proveedor (`bankAccountId`) | **Real** (una cuenta por proveedor) |
| Proveedores y catálogo | Seed de 18 proveedores CDMX |
| Maps / geocoding | Real con API key; mock sin key |
| Safety (SMS, selfie, bloqueo, pánico) | **Simulado**, las tools lo declaran |
| Devoluciones | Fuera de alcance (CoDi no permite reembolsos automáticos) |

---

## 7. Entregables

- [x] Repo público: <https://github.com/Rox-0864/safe-home-services>
- [x] Link público del demo: <https://rox-0864-safe-home-services-app-xqhvk8.streamlit.app/>
- [ ] Video de 3 minutos con el flujo CoDi completo
- [x] Instrucciones de prueba (este archivo + README, < 1000 palabras)
- [x] Declaración de componentes previos: el repo `safe-home-services` (agentes ADK, Maps, safety, seed data) es trabajo previo; la integración de pagos CoDi/pey es nueva de este hackatón.
- [ ] Lista del equipo

---

## 8. Limitaciones conocidas

- **Una sesión Streamlit por proceso**: el demo es de un solo usuario; en producción hace
  falta auth y sesiones por usuario (el review ya lo marcó).
- **SQLite**: los servicios separados (webhook y UI) no comparten base; por eso el demo
  usa polling. Para webhooks en producción, `DATABASE_URL` a Postgres.
- **Reembolsos**: no hay devolución automática; se acuerda entre las partes.
- **Datos de prueba**: la CLABE de test acepta solo $0.01 y no devuelve el dinero.
- **Demora de conciliación según el banco**: Banco Azteca registra el pago en pey
  **al instante** (verificado). Banamex lo registró **~70 minutos después** (mismo pago,
  `trackingKey` idéntico): con la expiración de 900 s el polling puede marcar `EXPIRADO`
  antes de que pey concilie. En producción el webhook cubre ese caso; para el demo se
  usa Banco Azteca o una expiración más larga.
- **`bankAccountId` obligatorio para atribución**: un QR sin `bankAccountId` usa la cuenta
  vinculada a la API key; el cobro sale, pero la atribución a la reserva depende del evento
  de pey. El servicio resuelve la cuenta del proveedor y la pasa siempre.

### Decisión de producto: cuándo se cobra (no implementado en este demo)

**Implementación actual**: el QR se genera al crear la reserva; el cliente paga antes de
que el prestador llegue (`PENDIENTE_PAGO` → `CONFIRMADA`). Es simple y compatible con
"sin escrow", pero le pasa todo el riesgo al cliente y CoDi no permite captura previa ni
liberación tipo escrow (es push, y el reembolso es manual).

| Momento del cobro | Riesgo del cliente | Riesgo del prestador | Fit con CoDi |
|---|---|---|---|
| Al reservar (actual) | alto: pagó y espera | bajo | ok |
| Al llegar (check-in) | medio: ya vio que llegó | medio | muy bueno |
| Anticipo + saldo al terminar | medio | medio | bueno, más complejo |

**Evolución recomendada**: reservar no cobra (reserva `CONFIRMADA` sin dinero); el cobro
se dispara en el check-in del prestador (el `SafetyAgent` ya tiene check-in/check-out) y
el cliente escanea el QR con el prestador delante. Para trabajos con materiales (plomería,
impermeabilización): anticipo + saldo al terminar, como ya se hace en el rubro. No cambia
la regla de oro (sin custodia: el dinero sigue yendo directo al prestador).

---

## 9. Troubleshooting

| Síntoma | Causa probable | Solución |
|---------|----------------|----------|
| `PaymentNotConfigured: Falta PEY_API_KEY` | env sin cargar | completá `.env` y reiniciá |
| `401` al crear el QR | API key inválida | regenerala en el portal |
| `400 concept` | más de 40 caracteres | acortá el concepto (el servicio ya trunca) |
| `400 numRef` | no cumple `^[0-9]{1,7}$` | usá 1–7 dígitos |
| QR `404` al consultar | IDC inexistente | revisá el `id` devuelto por `create-qr` |
| Webhook `400` | firma o timestamp inválidos | revisá `PEY_WEBHOOK_SECRET` y la hora del servidor |
| Cuenta `PENDING` | la CLABE todavía no se validó | usá la CLABE de test o esperá la validación |

---

## 10. Deploy alternativo: Cloud Run

El demo corre como **un único servicio Streamlit** (imagen del `Dockerfile`). La API key se
inyecta como variable de entorno del servicio; nunca viaja en la imagen.

### 10.1 Requisitos

```bash
gcloud auth login
gcloud config set project hogar-confianza
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com
```

> En esta máquina `gcloud` todavía no está instalado y el usuario no pertenece al grupo
> `docker`. Dos alternativas:
> - **Cloud Build** (no requiere Docker local): `gcloud builds submit --tag $IMAGE`.
> - **Docker local**: `sudo usermod -aG docker $USER` + re-login, o `sudo docker build`.

### 10.2 Build y push

```bash
# Opción A: Cloud Build
gcloud builds submit --tag us-central1-docker.pkg.dev/hogar-confianza/hogar-confianza/hogar-confianza:latest .

# Opción B: Docker local
make docker-build && make docker-push
```

### 10.3 Deploy

```bash
make deploy-with-env
```

`make deploy-with-env` lee `.env.api-key` con formato `KEY=valor,KEY2=valor`. Mínimo:

```bash
cat > .env.api-key <<'ENV'
PEY_API_KEY=tu_api_key,PEY_QR_EXPIRATION_SECONDS=900
ENV
```

Variables opcionales: `PEY_DEFAULT_BANK_ACCOUNT_ID`, `PEY_WEBHOOK_SECRET`, `GOOGLE_API_KEY`,
`GOOGLE_MAPS_API_KEY`, `DATABASE_URL`, `ADK_MODEL`.

### 10.4 Verificación

```bash
gcloud run services describe hogar-confianza --region us-central1 --format='value(status.url)'
curl -s -o /dev/null -w '%{http_code}\n' "$(gcloud run services describe hogar-confianza --region us-central1 --format='value(status.url)')/_stcore/health"
```

Debe responder `200` y la UI abrir el chat. Si el QR falla con `401`, la API key no está
llegando al servicio: revisá `--set-env-vars` con `gcloud run services describe ... --format=yaml`.

### 10.5 Limitación del demo

Cloud Run usa filesystem efímero: SQLite se reinicia con la instancia. Para el video alcanza
(SQLite se recrea y siembra al arrancar). Para un demo con estado persistente, montá un
volumen de Cloud Run o usá Postgres en `DATABASE_URL`.

---

## 11. Deploy sin gcloud: Streamlit Community Cloud (recomendado para el video)

No necesitás Docker ni `gcloud`. Streamlit Cloud corre el repo tal cual, con el
`Dockerfile` ignorado. **No usa `.env`**: las credenciales se cargan como *Secrets*
(`st.secrets`) y `hogar_confianza/platform_secrets.py` las exporta a `os.environ`
antes de importar el agente y los pagos.

### 11.1 Requisitos

- Repo **público** en GitHub con `app.py` en la raíz (ya está).
- `requirements.txt` en la raíz (ya está; tiene prioridad sobre `pyproject.toml`).
- Cuenta en <https://share.streamlit.io> vinculada a GitHub.

### 11.2 Pasos

1. <https://share.streamlit.io> → **Create app** → *Deploy a public app from GitHub*.
2. Repo `Rox-0864/safe-home-services`, branch `main`, *Main file path* `app.py`.
3. **Advanced settings**:
   - *Python version*: **3.12**.
   - *Secrets*: pegá el contenido de `.streamlit/secrets.toml.example` con valores reales:

```toml
PEY_API_KEY = "tu_api_key_de_pey"
PEY_BASE_URL = "https://api.pey.mx"
PEY_TIMEOUT_SECONDS = "15"
PEY_QR_EXPIRATION_SECONDS = "900"
PEY_DEFAULT_BANK_ACCOUNT_ID = "01M9VFYVJWMHKYTTQKN8PCHYKZ"
DEEPSEEK_API_KEY = "tu_api_key_de_deepseek"
ADK_MODEL = "deepseek/deepseek-flash"
ADK_FALLBACK_MODEL = "deepseek/deepseek-flash"
```

> El proyecto ya no depende de una API key de Google: `ADK_MODEL` con prefijo
> `deepseek/` se resuelve vía LiteLLM (ADK elige `LiteLlm`). DeepSeek V4 razona por
> defecto; la integración manda `thinking: disabled` para que el ciclo de tools sea
> directo. Si preferís Gemini, poné `GOOGLE_API_KEY` y `ADK_MODEL=gemini-3.1-flash-lite`.

4. **Deploy**. El primer build instala `google-adk`, `litellm`, `streamlit` (2–5 min).
5. Verificá `https://<app>.streamlit.app/_stcore/health` → `ok` y generá un QR de $0.01.

> `ADK_FALLBACK_MODEL` importa: el default del repo es `ollama_chat/qwen2.5:3b` y en
> Cloud no hay Ollama. Con `deepseek/deepseek-flash` como fallback evitás un fallo silencioso.

### 11.3 Actualizar

Cada `git push` a `main` redeploya automático. Si cambiás secrets: *Manage app* →
*Settings* → *Secrets* → **Save**, y **Reboot** la app.

### 11.4 Limitaciones en Cloud

- **Sin webhook**: Streamlit Cloud expone solo la app; el demo usa polling (ya implementado).
- **SQLite efímero**: al dormir/reiniciar la instancia la base se recrea y se siembra sola.
  Las reservas y pagos del video no persisten entre reinicios.
- **~1 GB de RAM**: `litellm` + `google-adk` son pesados. Si ves *OOM*, el demo sigue
  funcionando con el modelo Gemini; no cargues el fallback Ollama.
- **App pública sin auth**: cualquiera con el link puede crear cobros de $0.01 contra la
  cuenta de test. Aceptable para el hackatón; no pongas una key de producción con límites
  altos hasta agregar autenticación.
