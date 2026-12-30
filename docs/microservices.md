# Run Relay as microservices

For a local pilot, follow the [installation steps](../README.md#run-the-local-enterprise-pilot) and start it with `python -m relay.demo start --split`. Open `http://127.0.0.1:8019`. The launcher starts Commerce, Copilot, PostgreSQL, Temporal and the synthetic provider. Pass `--env-file` with your [Keycloak and Kafka settings](enterprise.md#identity-provider-and-kafka) to include those integrations. Ollama is optional.

## Service responsibilities

| Service | Owns |
| --- | --- |
| Gateway | Public entry point for the browser. Returns 404 for private service routes. |
| Commerce | Staff sign-in, customer verification, inventory, pricing, quotes, approvals and the PostgreSQL ledger. |
| Copilot | LangGraph orchestration, optional Gemma inference and its own run history. It can call seven read-only Commerce tools. |
| Temporal worker | Runs approved checkout steps and retries provider operations using the same transaction reference. |
| Kafka publisher | Publishes committed Commerce outbox events to `relay.sales.v1`. Consumers can deduplicate by event `id`. |
| Keycloak or another OIDC provider | Staff identity and role claims. Commerce enforces the declared store and role. |
| MuleSoft | Optional sandbox endpoint for checkout provider operations. |

The optional [Agent Gateway](agent-gateway.md) gives Microsoft Copilot Studio and Salesforce Agentforce their own read-only tools for the split deployment.

The browser sends a question to Commerce after the staff member verifies the customer. Commerce passes the staff, store and account scope to Copilot. Copilot uses that scope for tools, follow-ups and run history. Loading a proposal sends the cart and run ID back to Commerce, which reprices the cart and checks it against the verified proposal. A staff approval with customer consent starts checkout. An order can still be quoted manually during a Copilot outage.

## Run the container deployment

From the project root, save these settings in an untracked `.env.services` file. Replace each placeholder with a unique secret. Use at least 32 characters for each service token and 16 for the staff password.

```dotenv
PGPASSWORD=replace-with-database-password
RELAY_COMMERCE_TO_COPILOT_TOKEN=replace-with-commerce-service-token
RELAY_COPILOT_TO_COMMERCE_TOKEN=replace-with-copilot-service-token
RELAY_USERS='{"manager":{"role":"manager","store":"014","password":"replace-with-staff-password"}}'
```

```sh
docker compose --env-file .env.services -f deploy/compose.services.yaml up -d --build
docker compose --env-file .env.services -f deploy/compose.services.yaml exec commerce python -m relay.access.verification_codes AC-1001
```

Open `http://127.0.0.1:8026`. Sign in as `manager`, enter the code under **Verify account**, then choose an action in **Sales copilot**. This configuration uses PostgreSQL for checkout, keyword policy search and the rules planner. Set `RELAY_MODE=postgres` for hybrid policy search or `RELAY_OLLAMA_URL` to an Ollama URL reachable by the containers for Gemma. Ollama must have `gemma4:e4b-it-qat` installed.

| To enable | Configure |
| --- | --- |
| OIDC | Remove `RELAY_USERS`. Set the HTTPS issuer and public URL, client credentials and session secret from the [identity guide](enterprise.md#identity-provider-and-kafka). Terminate TLS in front of the loopback gateway and register `${RELAY_PUBLIC_URL}/auth/callback`. |
| Temporal | Set `RELAY_TEMPORAL_ADDRESS` to a reachable Temporal service and add `--profile workflows` before `up`. Enable the profile together with this setting so approvals have a worker to process them. |
| Kafka | Set broker and client credentials from the [event guide](enterprise.md#identity-provider-and-kafka) and add `--profile events` before `up`. |
| MuleSoft | Configure the sandbox URL and token below. Start the Temporal profile for durable provider retries. |

The Copilot container uses a dedicated SQLite volume and one replica. A multi-replica deployment needs shared run storage. The two internal APIs use separate bearer credentials on private container networks. Keep those endpoints private and use encrypted service transport when deploying across hosts. The [Render preview](../README.md#deploy-a-public-preview) remains available as a single-service demo.

HTTP services expose `/health/live` and `/health/ready`. Readiness returns HTTP 503 when a required dependency fails its check. Commerce checks the transaction ledger and the PostgreSQL policy index when enabled. Copilot and the synthetic provider check their own storage, and the Agent Gateway checks Commerce readiness. Commerce stays ready during a Copilot or Ollama outage so staff can continue manual checkout.

## Connect a MuleSoft sandbox

Set `RELAY_MULESOFT_OPERATIONS_URL` to the full HTTPS operations endpoint and `RELAY_MULESOFT_TOKEN` to its bearer token. Configure the MuleSoft flow to accept this Relay contract.

```json
{"reference":"TX-EXAMPLE","action":"AUTHORIZE","amount":12500,"currency":"USD"}
```

- `amount` is the amount due in cents. `X-Correlation-ID` carries the transaction reference and `Idempotency-Key` is `<reference>:<action>`. Return the original result when a request with the same key is retried.
- Return `{"ref":"<stable operation reference>","status":"OK"}` on success. Authorize can also return `DECLINED` or `UNKNOWN`. Order can return `REJECTED`. Provision can return `TIMEOUT` or `REJECTED`. Reconciliation returns `CAPTURED` or `NO_CHARGE`. The remaining actions are `RETRY`, `VERIFY`, `CAPTURE` and `VOID`.
- Relay sends synthetic transaction details without customer or card data. A timeout, HTTP error or invalid response propagates to checkout for retry or recovery. The synthetic provider is used when the MuleSoft URL is unset.

The included test verifies the contract with a simulated response. A live smoke test requires your organization’s MuleSoft sandbox endpoint and credentials.
