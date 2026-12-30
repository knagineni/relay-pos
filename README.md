# Relay POS

Relay POS is a **synthetic wireless sales demo**. The catalog uses familiar phone models with fictional prices, inventory, accounts, payments and activations. It has no carrier connection. Use synthetic data only.

## Choose a demo

| Demo | What it shows | Start |
| --- | --- | --- |
| Local preview | Sales, checkout, orders, support, rule-based copilot and keyword policy search | `python app.py --mode preview` |
| Local pilot | Staff roles, customer codes, PostgreSQL and Temporal recovery | `python -m relay.demo start` |
| Microservices pilot | Separate Commerce and Copilot with optional Keycloak, Kafka and MuleSoft | [Run Relay as microservices](docs/microservices.md) |
| Public web preview | Interactive preview on a free Render URL | [Deploy on Render](#deploy-a-public-preview) |

The web preview does **not** run local Gemma, semantic BGE search or the Temporal pilot. Its SQLite data resets when Render restarts it.

## Run locally

Use Python 3.12 and Node.js 22. Run these commands from the project folder in your Python environment.

```text
python -m pip install -r requirements/core.txt
npm ci
npm run build
python app.py --mode preview
```

Open [localhost:8018](http://127.0.0.1:8018). Keep the server running in its terminal and press Ctrl+C to stop.

For other policy search modes, stop the preview, install `requirements.txt`, and choose one of the following.

| Command | Search |
| --- | --- |
| `python app.py --mode lite` | BGE embeddings with local SQLite search |
| `python app.py --mode postgres` | BGE and PostgreSQL. Set `RETAIL_DATABASE_URL` to a database with pgvector enabled. |

Both modes download a model on first use. All three modes include the sales workflow and support tools.

### Demo rate plans

| Wireless rate plan | Monthly service per line | Hotspot allowance |
| --- | ---: | ---: |
| Unlimited Value | $40 | 10 GB |
| Unlimited Extra | $60 | 50 GB |
| Unlimited Premium | $80 | 100 GB |

A Pixel 9 equipment upgrade on Unlimited Extra is **$80 per month** before tax. That is $60 for service plus a $20 equipment installment over 36 months. The upgrade fee is **$30 due today**. After the installments end, monthly service is **$60**. Figures are fixed for the demo. Wireless terminology follows public plan and upgrade guides. [AT&T wireless plans](https://www.att.com/plans/wireless/) · [AT&T upgrade eligibility](https://www.att.com/support/article-modal/wireless/KM1002380/)

### Try a sale

1. Keep **Maya Chen** selected. In **Sales copilot**, choose **Upgrade equipment with 50 GB hotspot under $90**, then load the proposed Google Pixel 9 and Unlimited Extra plan.
2. In **Order estimate**, choose **Price changes**. Review the revised quote, select simulated consent and approve again to get a receipt.
3. Open **Activity** to see the trace. For a recovery example, switch to **Elias Rivera**, choose **Activation fails**, complete a sale and select **Retry activation only** in **Support**.

Only approval can trigger a synthetic charge. iPhone 13 mini is intentionally out of stock; AC-1003 is locked. Quotes expire after 15 minutes.

### Optional local Gemma 4

Start Ollama, or run `ollama serve` in a separate terminal to see its logs. Run `ollama pull gemma4:e4b-it-qat`, reload Relay, and open **Sales copilot**. Relay selects **Use Gemma 4** when it detects the model. The answer trace shows which planner handled the request. [Ollama](https://ollama.com)

The copilot can ask for a missing line or budget detail, compare carts, and verify totals before you load a proposal. [Workflow and evaluation guide](docs/enterprise.md#sales-copilot-workflow)

## Run the local enterprise pilot

```text
python -m pip install -r requirements/demo.txt
npm ci
npm run build
python -m relay.demo start
```

Open [localhost:8019](http://127.0.0.1:8019). Sign in as `manager` with the password in `.relay/demo/staff.json`. In another terminal, use the same Python environment to issue a customer code.

```text
python -m relay.demo code AC-1001
```

Enter the code under **Verify account**. The code expires after five minutes. This pilot runs PostgreSQL, Temporal, BGE policy search and a synthetic payment and provisioning provider. Follow the [pilot walkthrough](docs/enterprise.md) for a full transaction and recovery.

Relay can also connect to **Keycloak** for staff sign-in and **Kafka** for sales events. [Enterprise guide](docs/enterprise.md#identity-provider-and-kafka)

Add `--split` to launch Copilot separately. Use the [microservices guide](docs/microservices.md) for the container gateway, separate services and MuleSoft sandbox setup.

## Deploy a public preview

The root [Dockerfile](Dockerfile) and [Render blueprint](render.yaml) build the lightweight preview. No domain purchase is needed.

1. Push this folder to GitHub, GitLab or Bitbucket. Check that `.relay/`, `.env*` and local databases are excluded.
2. In Render, choose **New → Blueprint**, connect the repository and select `render.yaml`. Enter a unique `RELAY_PASSWORD` of at least 16 characters when prompted.
3. Open the assigned `onrender.com` URL. Sign in as `demo` and share the URL and password with viewers.

The free service can take about a minute to wake after idle time. Its local data resets after a restart or redeploy, and viewers share the current synthetic session. The preview cannot run the 6.1 GB Gemma 4 model on Render's free instance. [Render free plan limits](https://render.com/docs/free).

Set the Dockerfile path to `./Dockerfile` if your Render service uses a custom path.

## Other commands

| Task | Command |
| --- | --- |
| Check preview policy search | `python app.py --mode preview --check` |
| Check PostgreSQL policy search | `python app.py --mode postgres --check` |
| Run browser tests | `npx playwright install chromium`, then `npm run e2e` |
| Package source ZIP | `python scripts/package.py` |
| Run private Compose demo | `docker compose up -d --build` |

The private Compose demo needs `RELAY_HOST`, `RELAY_PASSWORD` and `PGPASSWORD` set outside source control. It uses [the enterprise Dockerfile](deploy/Dockerfile.enterprise) and a separate PostgreSQL container. For deployment details, see the [pilot guide](docs/enterprise.md).

## Project map

### Entry points

| File | Start here for |
| --- | --- |
| [app.py](app.py) | Local web and policy-search CLI. It selects the policy backend and starts the preview or runs a policy query. |
| [webapp.py](webapp.py) | Uvicorn factory used by the deployment images and pilot. It reads the runtime configuration from the environment. |
| [relay/demo.py](relay/demo.py) | Local pilot launcher. It orchestrates the services, creates demo staff credentials and provides the command for issuing customer codes. |
| [tools_server.py](tools_server.py) | Standalone MCP server over stdio. It registers a fixed set of read tools for the configured account. |
| [scripts/package.py](scripts/package.py) | Reproducible source ZIP built from an explicit set of project files and source types. |

### Domain map

| Wireless retail concept | Where to look |
| --- | --- |
| **Wireless account and line of service** | Account lookup, verification and selected-line context live in [ui/accounts](ui/accounts). The [Commerce ledger](relay/commerce/ledger.py) reads and writes the account and its lines. [relay/access](relay/access) checks staff permissions and account access. |
| **Rate plan and equipment** | The [catalog](relay/commerce/catalog.py) describes plans, equipment and offers. The [price book](relay/commerce/price_book.py) supplies rates, installment terms and credits. [LineConfiguration](ui/quotes/LineConfiguration.tsx) displays the options. |
| **Cart, estimate and quote** | A cart records proposed line changes. [Cart pricing](relay/commerce/cart_pricing.py) calculates the estimated monthly bill and due-today amount. A [saved quote](relay/commerce/quotes.py) records those terms as an expiring revision. [OrderEstimate](ui/quotes/OrderEstimate.tsx) renders the breakdown. |
| **Order, payment and activation** | [Order decisions](relay/commerce/order_decisions.py) record consent or select a recovery action. [Order execution](relay/order_execution) handles the committed inventory, payment and activation steps locally or through Temporal. [ui/orders](ui/orders) shows receipts and recovery actions. |
| **Sales Copilot and policy** | [relay/copilot](relay/copilot) routes questions, compares carts and verifies proposals through [account-scoped queries](relay/commerce/account_queries.py). [relay/policies](relay/policies) filters and ranks the [policy articles](relay/policies/articles.json). |

### Interfaces and operational code

| Boundary | Where to look |
| --- | --- |
| **Retail workspace** | [App.tsx](ui/App.tsx) coordinates account selection, the cart and the order. [workspaceTypes.ts](ui/workspaceTypes.ts) names response shapes as wireless accounts, quote revisions, orders and Copilot runs. |
| **HTTP and agent tools** | [Workspace API](relay/api/workspace_app.py) attaches the commerce, Copilot and policy routes. [MCP tool server](relay/mcp/tool_server.py) exposes account-scoped read tools. [Agent gateway](relay/agent_gateway/tool_routes.py) adapts those operations to Microsoft and Salesforce. |
| **Access and verification** | [Account access](relay/access/account_access.py) enforces staff permissions and account visibility. [Verification codes](relay/access/verification_codes.py) manage customer verification and [service credentials](relay/access/service_credentials.py) scope private API calls. |
| **Providers and audit events** | [Order operations](relay/providers/order_operations.py) bridge the worker to payment, order and eSIM providers. [Kafka publisher](relay/events/kafka_publisher.py) reads committed audit events. [Workspace activity](ui/activity/ActivityLog.tsx) displays transaction history and Copilot runs. |
| **Deployment and compatibility** | The [pilot launcher](relay/demo.py) and [Compose services](deploy/compose.services.yaml) use the domain entry points. Previously documented module commands forward to the same implementations. |

Use domain names in the source and keep wire names at the interface. For example, `/api/sales/{sid}` looks up a checkout record in the Commerce ledger. A cart draft contains proposed line changes, a quote revision records estimated terms, and approval authorizes order execution.

### Build, deployment and tests

| Path | Purpose |
| --- | --- |
| [package.json](package.json), [package-lock.json](package-lock.json), [ui/tsconfig.json](ui/tsconfig.json) | UI dependencies and npm commands, resolved npm dependency versions, and TypeScript settings. esbuild bundles the UI into the generated `ui/relay.js`. |
| [requirements/](requirements/) and [requirements.txt](requirements.txt) | Layered dependencies for the core preview, enterprise integrations, BGE search and the local pilot. |
| [Dockerfile](Dockerfile), [render.yaml](render.yaml), [compose.yaml](compose.yaml), [deploy/](deploy/) | Public preview image and Render blueprint, private Compose demo, and split-service or Kubernetes manifests. |
| [.github/workflows/](.github/workflows/) | CI checks and manual image publishing. |
| [tests/](tests/) | Python test suites by subsystem, Playwright preview specs, a separate authenticated pilot browser run, and a duplicate-submit benchmark. |
| [.gitignore](.gitignore), [.dockerignore](.dockerignore), [.idea/](.idea/), [LICENSE](LICENSE) | Source and image exclusions, JetBrains project metadata, and the MIT license. |

For setup and scenario walkthroughs, see the [enterprise guide](docs/enterprise.md) and the [microservices guide](docs/microservices.md). The [capability list](docs/capabilities.md) tracks implemented and deferred features.

The preview is for demonstration, not real payments or customer data. A production rollout needs authorized integrations, identity, security and operational review.
