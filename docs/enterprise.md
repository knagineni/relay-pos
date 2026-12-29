# Relay upgrade pilot

The pilot runs against synthetic accounts and services. All prices are integer US cents. There is no link to a live telecom network, payment terminal or production identity provider.

## Try a complete upgrade

1. In the repository run `bash enterprise.command`. It uses Python 3.12, Node, pgserver and the Temporal development server. The first launch needs internet access. Stop the parent with Control+C. Data under `.relay/demo/` survives a restart and stays separate from `.relay/data/relay.sqlite3`.
2. Visit [the local retail workspace](http://127.0.0.1:8019). Use the **manager** username and the password from its entry in `.relay/demo/staff.json`. That file is generated locally with private permissions. Keep the entire `.relay/` directory private.
3. In a second terminal in the same directory issue a synthetic customer code.

   ```bash
   .venv/bin/python -m relay.demo code AC-1001
   ```

4. Enter the code in **Verify customer**. The issuing command simulates an independent customer channel. The latest code is valid once for five minutes with five attempts. The verified context lasts ten minutes and applies to one account, staff identity and store. Reloading the page clears the in-memory reference.
5. Choose **Device upgrade**, an Aero 12, Plus and a good trade-in. Check the eligible offer. Alternatively open **Sales copilot**, choose the combined upgrade and new line prompt, then load its proposal. The default West fixture with two Aero 12 devices on Core totals $95 per month during the offer window. Both routes use the same pricing and approval APIs.
6. Select **eSIM timeout before capture**. Review the quote, select simulated consent and approve. The worker reserves stock, authorizes payment and creates an order. There is no captured payment or receipt while provisioning is pending.
7. Open **Execution evidence**, then **Retry eSIM provisioning**. Successful verification captures the original authorization and updates the account once. Check the receipt and transaction history. Search Orders using the sale ID, correlation ID, workflow ID or originating agent run. **Explain transaction** retrieves read-only evidence and a policy.
8. Use a different eligible account for a second upgrade. AC-1003 is locked. The simulator prevents another upgrade on a line with active financing.

The local launcher runs keyword policy retrieval and rule-based planning by default. Setting `RELAY_DISABLE_AI=1` before startup disables the copilot and policy summaries. Manual checkout remains available. A stopped worker leaves approved orders in processing. Restart the worker with its original store and provider configuration.

## Separation of responsibilities

| Boundary | Owner and evidence |
| --- | --- |
| Account verification | Staff HTTP authentication in `relay/security/access.py`. Customer codes are generated outside the sales API in `relay/security/issue.py`. Only an evidence reference is recorded in approvals. |
| Agent planning | `relay/langgraph/` reads a selected account, checks product, promotion and stock views and prices up to nine candidates. A final read-only preview verifies the proposed cart. Runs include a structured transaction, explicit approval requirement, price book and tool trace. |
| Policy and checkout | `relay/pos/` validates catalog selections, line state, dates, region, available stock, quote expiry, rule version and customer version. Quote revisions and approval evidence are separate records. Editing a proposed cart removes its exact proposal link. |
| Dispatch | `relay/workflows/service.py` commits consent and the first execution cursor in one transaction. The worker scans committed processing records. Duplicate starts use the same workflow ID. There is no automatic downgrade from Temporal to local execution. |
| Execution | `relay/workflows/checkout.py` schedules bounded retries of individual transitions. Generation and step checks fence stale activities. A new generation is created on explicit recovery. Business outcomes stay in PostgreSQL and Temporal has independent history. |
| Integrations | `relay/integrations/provider.py` serves synthetic order, payment and provisioning operations. One reference per transaction and operation makes redelivery repeatable. The separate provider persists responses before returning. SQLite preview invokes the same contract in process. |
| Audit and support | Sale IDs join quotes, approvals, reservations, payment records, provider responses, activity history and outbox events. A linked run ID joins agent activity and tool calls. The manager endpoint `GET /api/events?after=0` returns up to 100 events ordered by offset. Persist the last consumed offset per store. |

### Staff roles

| User | Verified account access |
| --- | --- |
| viewer | Read account and order details |
| sales | Viewer functions, onboarding, quoting, decisions and copilot |
| support | Viewer functions, investigation, recovery and copilot |
| manager | Sales and support functions plus the store event feed |

The synthetic staff directory uses HTTP Basic credentials on loopback. Switch browser profiles to test separate roles. The CLI issuer and database are trusted operator interfaces. Local preview on 8018 is an unrestricted sandbox. The older Compose demo uses its shared login. Neither is a substitute for the staff verification pilot.

### Failure and recovery checks

| Scenario | Expected evidence and allowed response |
| --- | --- |
| Price changes | Quote v2 requires a second review. An approval for v1 cannot be replayed against v2. |
| Stock lost | Reservation fails before payment. |
| Payment declined | Release held stock without capture. |
| Order rejected or eSIM rejected | Void the authorization and release stock. The original sale retains the failed step. |
| eSIM timeout before capture | Hold stock and authorization. Support retries provisioning, verifies service and captures once. |
| Activation fails | Simulated service loss after capture. Retry activation only and retain the original receipt. |
| Lost receipt | Reconcile the original capture. |
| Uncertain order | Block competing orders on that account. Reconcile before releasing inventory. A mismatch needs investigation. |
| Interrupted execution | Inspect the last step and restore dependencies. After 60 seconds without progress, support can resume from the committed cursor. The provider reference remains unchanged. |

## Separate services

Install `requirements/enterprise.txt` for keyword search, or `requirements.txt` for BGE and pgvector. Build with `npm ci && npm run build`. Run from the repository root.

| Process | Command | Configuration |
| --- | --- | --- |
| Provider | `python -m uvicorn relay.integrations.provider:factory --factory --port 8020` | Private `RELAY_PROVIDER_TOKEN` of at least 24 characters, dedicated persistent `RELAY_PROVIDER_DB` |
| Worker | `python -m relay.workflows.worker` | Store database and Temporal address, `RELAY_PROVIDER_URL` and matching token |
| API | `RELAY_MODE=preview python -m uvicorn webapp:factory --factory --port 8019` | Store database and Temporal address, `RELAY_USERS` |
| Customer console | `python -m relay.security.issue AC-1001` | Same store database and ID, trusted operators only |
| Domain MCP | `RELAY_MCP_DOMAIN=inventory python tools_server.py` | Trusted local stdio, `RELAY_ACCOUNT`, same store and policy configuration |

Set `RELAY_POSTGRES_DSN` to a dedicated PostgreSQL database with schema creation rights. Configure `RELAY_STORE_ID` consistently across API, console and workers. Each store gets a separate schema and task queue. Use a distinct store ID per deployment. Set `RELAY_TEMPORAL_ADDRESS` to a reachable private Temporal server, for example `127.0.0.1:7233`. Configure `RELAY_USERS` with a private JSON object keyed by username. Each record needs `role`, `store` and a unique password of at least 16 characters. The generated local file illustrates the shape. Use TLS for any remote connections. The application assumes private trusted connections to synthetic dependencies.

Configure the same `RELAY_PRICE_BOOK` in every process. The default `retail-v1` charges $20 per added or upgraded line and $5 monthly promotional credit. The synthetic `retail-v2` uses $25 and $6. Changes invalidate outstanding quotes. A changed quote scenario adds $5 monthly to the first row independently of the selected price book.

`RETAIL_DATABASE_URL` configures the separate knowledge database. `RELAY_MODE=postgres` requires pgvector and FastEmbed. Supported MCP domains are customer, billing, product, promotion, inventory, order, provisioning, knowledge and support. Omitting the domain preserves the original five-tool stdio interface.

Set `OTEL_EXPORTER_OTLP_ENDPOINT` on each process to enable OTLP HTTP spans. Configure distinct `OTEL_SERVICE_NAME` values. Checkout spans propagate from approval to steps and the provider. Copilot and MCP tool spans are separate. The local ledger retains synthetic prompts and answers. Do not enter personal information.

## Deployment, recovery and verification

`kubectl kustomize deploy` renders the internal pilot manifests. Build `deploy/Dockerfile.enterprise` and supply the `relay:pilot` image in the target cluster. Provision PostgreSQL and Temporal separately. Supply Secrets named `relay-api`, `relay-worker` and `relay-provider` with the settings above. The API Secret also needs `RELAY_HOST`. The worker and provider share only the provider token. Use internal TLS and restrict service access before exposing the pilot. The provider uses a single persistent volume. No cluster or public endpoint is created by the local launcher.

```bash
source .venv/bin/activate
python retail_workflow.py --test
RELAY_INTEGRATION=1 python -m unittest discover -s tests -v
python -m tests.load_checkout
npm run typecheck && npm run build
RELAY_BROWSER_CHANNEL=chrome npm run e2e
RELAY_BROWSER_CHANNEL=chrome python -m tests.pilot_browser
```

The integration suite uses a temporary PostgreSQL cluster, a Temporal development server and an HTTP provider. It tests duplicate starts, worker restart, isolation and a PostgreSQL dump restored to a new database. The local load exercise attempts each approval three times. Neither test certifies production performance or full disaster recovery. To recover a pilot, pause writes, restore matched backups of PostgreSQL, provider data and Temporal history in isolation, reconcile payment and service state by correlation ID and reopen routing only after verifying consistency. Never run a second executor against the same live sale.

The pilot serializes ledger writes per store and performs provider calls inside a transaction. Reassess lock duration, connection pooling, retention, secrets, auditing and service authentication before scaling. See [capability inventory](capabilities.md) for deferred work.
