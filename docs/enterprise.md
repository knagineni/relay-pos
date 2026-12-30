# Enterprise pilot guide

This local pilot demonstrates staff access, customer verification, PostgreSQL transactions, Temporal recovery and a synthetic provider. It has no live carrier or payment connection.

## Run an upgrade

1. Install the pilot dependencies and start it using the [README commands](../README.md#run-the-local-enterprise-pilot). Keep that terminal open. The pilot stores its data under `.relay/demo/`.
2. Open [localhost:8019](http://127.0.0.1:8019). Sign in as `manager` with the password in `.relay/demo/staff.json`.
3. In a second terminal with the same Python environment, run `python -m relay.demo code AC-1001`. Enter the result under **Verify account**. Codes last five minutes and can be used once.
4. Choose **Equipment upgrade**, Google Pixel 9, Unlimited Extra and a good trade-in. Review the eligible offer and quote, select simulated consent, then approve.
5. To see recovery, choose **eSIM timeout before capture** before approval. Open **Execution evidence**, then select **Retry eSIM provisioning**. Check the receipt and transaction history after recovery.

The copilot can propose a cart, but a staff member must review and approve it. The default pilot uses BGE policy search and rule-based planning. Set `RELAY_DISABLE_AI=1` to disable the copilot while keeping manual checkout.

### Restart or stop the full local stack

If this workspace already has `.relay/full-local/compose.yaml` and `relay.env` in that folder, start Docker and run these commands from the project root.

```text
docker compose -f .relay/full-local/compose.yaml up -d
python -m relay.demo start --split --env-file .relay/full-local/relay.env
```

Open [localhost:8019](http://127.0.0.1:8019) and sign in through Keycloak as `manager` using the password in `.relay/full-local/staff.json`. Select **Sign out** and confirm in Keycloak to switch staff accounts. Run `ollama serve` in a separate terminal to use local Gemma and see its logs.

To stop, press Control+C in the pilot and Ollama terminals, then run `docker compose -f .relay/full-local/compose.yaml stop`. This preserves the pilot data and container volumes.

## What each service does

| Service | Role |
| --- | --- |
| API and UI | Staff access, customer verification, quotes and order views |
| PostgreSQL | Customers, quotes, approvals, ledger and audit events |
| Temporal worker | Executes and retries approved orders |
| Synthetic provider | Simulates payment, order and provisioning responses |
| Copilot | Read-only account, catalog, policy and order tools |

Approvals are committed before execution. Retries keep the original provider reference, and the copilot cannot approve, retry or charge an order. A stopped worker leaves an approved order in processing until the worker returns.

### Staff access

| Role | Can do |
| --- | --- |
| viewer | Read allowed accounts and orders |
| sales | Create accounts, quote and approve |
| support | Investigate and recover orders |
| manager | Sales and support actions, plus the event feed |

The customer code is issued outside the sales API. Verification is tied to one account, staff member and store for ten minutes. The pilot masks account details until verification. Keep `.relay/demo/` private.

## Identity provider and Kafka

The local pilot keeps its simple staff login. A deployed pilot can use any HTTPS OpenID Connect provider, including Keycloak. Set these private API settings:

| Setting | Value |
| --- | --- |
| `RELAY_OIDC_ISSUER` | Exact HTTPS issuer URL |
| `RELAY_OIDC_CLIENT_ID`, `RELAY_OIDC_CLIENT_SECRET` | Confidential web client credentials |
| `RELAY_PUBLIC_URL` | Relay's HTTPS origin; register `<origin>/auth/callback` as a redirect URI |
| `RELAY_SESSION_SECRET` | Shared random secret, at least 32 characters, identical on all API replicas |

Map two claims into the **ID token**: `relay_role` (`viewer`, `sales`, `support` or `manager`) and `relay_store` (the assigned `RELAY_STORE_ID`). Relay validates the signed OIDC response, starts a 15-minute secure session and uses the IdP subject as the stable staff ID. OIDC and `RELAY_USERS`/`RELAY_PASSWORD` are mutually exclusive. Protect the IdP with MFA and manage staff access there.

To end the provider session on sign-out, set `RELAY_OIDC_PROVIDER_LOGOUT=1` and register `<origin>/auth/signed-out` as a valid post-logout redirect URI. Keycloak may ask the user to confirm sign-out.

For Kafka, create a topic (default `relay.sales.v1`) and run `python -m relay.events.kafka_publisher` beside the API and Temporal worker. Give the publisher the same `RELAY_POSTGRES_DSN` and `RELAY_STORE_ID`, plus `RELAY_KAFKA_BOOTSTRAP`. It defaults to `SASL_SSL`; set `RELAY_KAFKA_USERNAME` and `RELAY_KAFKA_PASSWORD`. Optional settings are `RELAY_KAFKA_TOPIC`, `RELAY_KAFKA_SASL_MECHANISM` and `RELAY_KAFKA_CA_FILE`. For Kubernetes, apply `deploy/kafka.yaml` after creating its `relay-outbox` Secret.

Checkout writes an outbox row in the same database transaction as its audit event. The publisher sends committed rows, waits for Kafka acknowledgement and records delivery. It retries after failures. Delivery is **at least once**: consumers must deduplicate by the stable event `id` (`store:offset`). Events contain IDs, type and time, not customer details. For local broker testing only, set `RELAY_KAFKA_SECURITY_PROTOCOL=PLAINTEXT` and `RELAY_KAFKA_ALLOW_PLAINTEXT=1`.

## Recovery examples

| Scenario | Expected result |
| --- | --- |
| Price changes | A new quote needs fresh consent. |
| Payment or order rejected | Held stock is released; authorization is voided when needed. |
| eSIM timeout before capture | Payment remains authorized. Retry provisioning, then capture once. |
| Activation fails after capture | Retry activation; keep the original receipt. |
| Uncertain order | Block another submission until reconciliation. |
| Worker stops | Restore dependencies and resume from the committed step. |

These are synthetic outcomes. The [capability inventory](capabilities.md) lists unimplemented carrier and production features.

## Sales copilot workflow

Try “Upgrade my line, add a line for my daughter, and keep the entire account under $150.” On an account with several lines, specify the line ID or choose it in the sale form. The copilot can ask which line to use or whether a budget applies to the whole account. Reply in the same copilot panel to keep the other constraints. The previous plan is available for ten minutes to the same staff member on the same account.

The graph compares up to nine carts using read-only MCP tools. It checks the selected cart again in the POS and uses that quote for monthly and upfront totals. The answer includes applicable account and offer guidance by policy ID. A substitute device needs confirmation. An option above budget stays informational. Before saving a copilot proposal, Relay checks the verified account version, pricing rules and quote again. Staff still review and approve checkout.

Graph execution has a 30-second deadline and up to 18 tool attempts. Each tool attempt has 2.5 seconds, with one retry for a timeout if the run has room. Gemma calls have eight seconds each. The copilot can continue with rules or retrieved policy text when Gemma is unavailable. Activity records outcomes, elapsed time, and tool attempts, including failed, timed-out, and cancelled runs. Enable OTLP to export run measurements as API span attributes. Local traces retain synthetic prompts, so use fictional data.

Run `python -m unittest tests.test_copilot_workflow` to check clarification, quote accuracy, account isolation, stale proposals, and failure handling. CI runs these cases in the Python suite. They check synthetic workflows and simulate model outages, so validate quality with your approved model and policies before rolling the copilot out to staff.

## Run services separately

For Commerce and Copilot as separate services behind a gateway, see the [microservices guide](microservices.md).

Install `requirements/enterprise.txt` for keyword search, or `requirements.txt` for BGE and pgvector. Build the UI with `npm ci && npm run build`. Run commands from the repository root.

| Process | Command | Key settings |
| --- | --- | --- |
| Provider | `python -m uvicorn relay.providers.order_operations:factory --factory --port 8020` | `RELAY_PROVIDER_TOKEN`, `RELAY_PROVIDER_DB` |
| Worker | `python -m relay.order_execution.worker` | PostgreSQL, Temporal, provider URL and token |
| API | `RELAY_MODE=preview python -m uvicorn webapp:factory --factory --port 8019` | PostgreSQL, Temporal, `RELAY_USERS` |
| Customer code | `python -m relay.access.verification_codes AC-1001` | Same store database and ID |
| Kafka publisher | `python -m relay.events.kafka_publisher` | Same PostgreSQL store, Kafka connection |

Set `RELAY_POSTGRES_DSN` for the store database, `RELAY_TEMPORAL_ADDRESS` for the worker and API, and `RELAY_STORE_ID` consistently across processes. `RELAY_USERS` is a private JSON staff directory; each user needs a role, store and password of at least 16 characters. Set `RETAIL_DATABASE_URL` only for PostgreSQL policy search. `RELAY_MODE=postgres` also needs pgvector and BGE. Use private connections and keep credentials out of Git.

## Deploy and verify

The private Compose demo uses `deploy/Dockerfile.enterprise`, PostgreSQL and Caddy. For the Kubernetes pilot, run `kubectl kustomize deploy`, build that same Dockerfile and supply the image as `relay:pilot`. Provision PostgreSQL and Temporal separately; connect an HTTPS IdP and Kafka when using those integrations.

The Kubernetes `relay-api` Secret requires `RELAY_POSTGRES_DSN` and `RELAY_TEMPORAL_ADDRESS`. Use the same connection settings and store ID in `relay-worker`. Applications expose `GET /health/live` for process health and `GET /health/ready` for readiness. The worker and publisher recover from their committed ledger state after restart.

Stop the local pilot and use the same Python environment for verification.

```text
python -m unittest discover -s tests -v
python -m tests.load_checkout
npm run typecheck
npm run build
npm run e2e
RELAY_TEST_SPLIT=1 python -m tests.pilot_browser
```

Set `RELAY_INTEGRATION=1` in your environment before running the Python suite to include the PostgreSQL and Temporal integration cases. These cases exercise retries, worker restart and store isolation. Before real integration, define identity, provider contracts, backups, reconciliation and monitoring.
