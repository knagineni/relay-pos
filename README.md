# Relay POS

A synthetic wireless sales simulator and copilot. All accounts, inventory, offers, taxes, payment outcomes and service activations are fictional. This is an independent project with no AT&T connection. Use synthetic data only.

## Enterprise upgrade pilot

Run `bash enterprise.command` from this folder to start the PostgreSQL, Temporal and synthetic HTTP provider demo on [localhost:8019](http://127.0.0.1:8019). Keep that Terminal window open. Sign in as **manager** using the generated password in `.relay/demo/staff.json`.

In a second Terminal window, open the same project folder and run `.venv/bin/python -m relay.demo code AC-1001`. Paste the result into **Demo code** and select **Verify account**. The code expires in five minutes. Issuing another code replaces the previous one for that account. For a different customer, expand **How to get a demo code on this Mac** to see the matching command.

If the browser loses its connection, check the first Terminal window and restart `bash enterprise.command` if it stopped. If you see **Code accepted**, select **Retry loading account** to finish without submitting the code again.

The [pilot guide](docs/enterprise.md) covers the first transaction, service configuration, access controls, recovery, deployment and tests. The [capability inventory](docs/capabilities.md) records which proposed operations are implemented and which still need carrier validation.

### Hybrid policy retrieval

The enterprise demo downloads BGE-small on first use and stores 384-dimensional policy vectors in the bundled PostgreSQL database with pgvector. Search combines full-text and semantic rankings after applying region, date and topic filters. An exact policy code bypasses ranking. The lightweight preview on port 8018 still uses keyword search.

Open **Knowledge** and search for `recover an order after a timeout` to see both rankings. In **Sales copilot**, ask a policy question and expand the trace to inspect the top match. Gemma can summarize the retrieved sources when enabled. Retrieval also works with Gemma switched off.

### Local Gemma in the enterprise demo

At startup, `enterprise.command` reuses Ollama on `127.0.0.1:11434`. If the server is offline and a local installation exists at `.relay/ollama/ollama`, the launcher starts it for the demo. The source ZIP excludes that installation and the model weights. On a fresh Mac, start Ollama and run `ollama pull gemma4:e4b-it-qat`.

When the enterprise page loads, **Use Gemma 4** is selected automatically if Ollama lists the configured model. Reload after installing the model. Clear the checkbox to use rules. Ask for an upgrade and expand the trace under the reply to confirm **LangGraph · Gemma 4**. Questions about the model itself use a built-in status response. A fallback trace indicates that inference failed.

## Launch the lightweight simulator on a Mac

Unzip the project and open Terminal in the extracted folder. The Mac launcher uses Homebrew. Install it from https://brew.sh if needed. Start with the quick version.

```bash
bash mac.command preview
```

On the first run the launcher installs Python 3.12 and Node via Homebrew if missing, creates a virtual environment, installs Python and npm dependencies, bundles React locally and runs checks. Internet access is needed for installation. The browser opens at http://127.0.0.1:8018 once ready. Stop with Control+C before switching modes. To open the project in Codex, run `bash open-codex.command` or choose the extracted folder in your desktop app.

| Start command | Policy search |
| --- | --- |
| `bash mac.command preview` | Keyword and exact code search. No model downloads. |
| `bash mac.command lite` | BGE-small-en-v1.5 through FastEmbed, SQLite FTS5 and exact cosine similarity |
| `bash mac.command` | BGE, PostgreSQL full-text search and pgvector with reciprocal rank fusion |

All three include the POS, FastAPI, MCP, agent graph, transaction store and support tools. The quick version is suitable for testing the interface before downloading weights. In a minimal Python environment missing LangGraph, the same functions run sequentially and the footer explicitly indicates Python preview. Without a built UI bundle, the root URL serves the standalone policy page. Run `npm run build` and reload to open the full POS.

**Optional Gemma**. Install Ollama from https://ollama.com, start it and run `ollama pull gemma4:e4b-it-qat`. Enable **Use Gemma 4** in Sales copilot to classify intent and summarize matching policies. The model sees synthetic questions and, for summaries, up to three retrieved passages. Model calls use 4,096 tokens of context and share a single lock. If Ollama fails, the app labels the fallback and continues with rule-based routing and source text. The model has no order-writing tools.

## First transaction

1. Keep Maya Chen selected. Open **Sales copilot**. Choose **Upgrade with 30 GB under $80**. The demo should suggest Aero 12 with Plus at $70 per month. Load the proposal to edit it.
2. In the sale summary choose **Price changes** under Scenario. Review the quote, select simulated consent, then approve. The new quote should be $75 per month and require fresh consent. Confirm again to issue a receipt.
3. Inspect the receipt, print it or choose **Explain transaction**. Open **Activity** for the agent steps, elapsed time, and transaction ledger.
4. Switch to Elias Rivera, select **Activation fails**, and approve a new upgrade. Open **Support**, inspect the order and choose **Retry activation only**. The receipt stays the same.
5. Try **Find customer** with AC-1003 for a locked account. The person-plus button creates an empty account for new service. Adding a line supports a new phone or an existing device. **Add another line** saves the configured row on the current cart. Confirming a quote is the only path that can charge the synthetic ledger.

Aero Mini is intentionally sold out. Quotes expire after 15 minutes. Saved quotes are under Orders and survive process restarts. A financed line cannot be upgraded again. You can still change its plan. Credits are demo estimates. A missing order response is resolved against the mock ledger, while an uncertain outcome blocks new submissions until reconciled. The **Uncertain order** fixture deterministically simulates a ledger with no charge. No real payment or carrier API is called.

## Package the source

Run `python3 scripts/package.py` from the project root to create `dist/relay-pos.zip`. Extract the archive and open its single `relay-pos/` folder. The launchers install dependencies and build the UI on first use. The ZIP excludes credentials, databases, test results, installed packages and generated browser bundles.

## Source layout

The Python application lives under `relay/`. Its `mcp` and `langgraph` packages use the `relay.` prefix so that imports of the upstream SDKs remain unambiguous.

| Directory | Responsibility |
| --- | --- |
| [ui/](ui/) | React entry point in `main.tsx`, shared state and events in `App.tsx`, API client, types, styles and HTML |
| [ui/sales/](ui/sales/) and [ui/customers/](ui/customers/) | Cart configuration, quote breakdown, customer search and onboarding |
| [ui/orders/](ui/orders/), [ui/copilot/](ui/copilot/), [ui/activity/](ui/activity/) and [ui/layout/](ui/layout/) | Approval, receipts, support, copilot, traces and navigation |
| [relay/api/](relay/api/) | FastAPI factory, request schemas, HTTP access checks, sales, policy and UI routes |
| [relay/langgraph/](relay/langgraph/) | Graph construction in `workflow.py`, node handlers, routing, cart comparison and support investigation |
| [relay/mcp/](relay/mcp/) | In-process sessions, five default stdio tools and nine selectable read-only domains |
| [relay/tools/](relay/tools/) | Account-scoped tool implementations independent of MCP transport |
| [relay/pos/](relay/pos/) | Catalog, versioned pricing, SQLite or PostgreSQL transaction state, quotes and approvals |
| [relay/security/](relay/security/) | Staff roles, verification evidence and one-time customer codes |
| [relay/workflows/](relay/workflows/) | Temporal worker, execution steps and local runner |
| [relay/integrations/](relay/integrations/) | Independent synthetic payment, order and provisioning service |
| [relay/knowledge/](relay/knowledge/) | Policy data, keyword and hybrid retrieval, BGE embeddings and smoke checks |
| [relay/gemma.py](relay/gemma.py) | Optional Ollama routing and cited policy summaries |
| [relay/lab.py](relay/lab.py) | Standalone CLI lab with its own ledger |
| [tests/](tests/) | Python regression tests, Playwright configuration and [browser scenarios](tests/e2e/) |
| [requirements/](requirements/) | Python dependencies for the preview, enterprise services and local demo |
| [deploy/](deploy/) | Caddy and Kubernetes configuration |
| [scripts/](scripts/) | Source archive builder |
| [docs/](docs/) | Enterprise pilot guide and capability inventory |

The root scripts preserve the launch commands. `app.py` starts the local server or runs a policy query, `webapp.py` supplies the ASGI factory, `tools_server.py` starts the stdio server and `retail_workflow.py` runs the separate lab.

A copilot request goes from `relay.api.sales` to `relay.langgraph.workflow`. Graph nodes use `relay.mcp.client` to call the tools registered in `relay.mcp.server`. A cart preview returns prices without saving an order. The checkout routes use `TransactionService` to commit a verified decision before executing the checkout steps.

The assistant understands a defined set of retail tasks. For complex requests, verify the selected line, plan, phone, budget and discounts manually. It compares the eligible plans for the selected or lowest-priced available phone. Listed totals include all account lines, with 24-month device and credit assumptions. The simulation has no billing clock or actual installment collection. The decision endpoint uses a database transaction, checks the quote version, stock, expiration, eligibility and account version, and records at most one payment per sale. The order state is the durable approval checkpoint. A read-only agent run can be restarted. Its completed trace is persisted and does not authorize actions. Crash recovery for an external gateway would need its own idempotency and reconciliation contract.

## Data and local resources

The lightweight simulator uses `.relay/data/relay.sqlite3` for the transactional ledger and agent traces, independent of the policy index. To use a fresh dataset set `RELAY_DB` to a new filename before launch. The original CLI uses `.relay/data/retail_lab.sqlite3`. Existing databases in the working directory remain usable when there is no corresponding database under `.relay/data/`. Playwright writes its databases and test results under `.relay/tests/`. Do not commit local databases. The simulation is designed for one local operator. No real credentials or customer data should be entered.

Default Mac database setup installs PostgreSQL 18 and pgvector and uses an isolated cluster at `~/.retail-hybrid/pg18`, private Unix socket and port 55438. It stops the cluster on exit if it started it. Set `RETAIL_DATABASE_URL` to use your own scratch database with pgvector permissions. Model cache lives in `~/.cache/retail-hybrid`. If your Homebrew pgvector build targets another PostgreSQL version, use lite mode or set the connection string to a compatible cluster.

Use **Knowledge** for policy search. Enter ACT-502 for an exact lookup. PROMO-1025 is scoped to West and 2026–2028. Unknown and expired codes do not fall back to similar promotions. Date, topic and store filters precede ranking. The app uses a 384-dimensional normalized BGE index with the query instruction only on questions, two CPU threads and batches of eight. Each rank contributes 1 / (60 + rank) to fusion. The 0.50 semantic cutoff is an initial heuristic. Model or policy changes require a fresh generation, built on restart from the text. Never reuse MiniLM vectors. Old generations remain in the database. The included sales and policy logic is deliberately compact and English-only.

## Verification

Stop the running launcher before testing.

```bash
bash mac.command preview test
bash mac.command postgres test
source .venv/bin/activate
npx playwright install chromium
npm run e2e
```

The postgres test enables live FastEmbed and pgvector checks. The browser suite uses an isolated synthetic database. A model-independent workflow is also available with `python3 retail_workflow.py --case changed --knowledge preview`. For a standalone MCP client configure the command as the absolute path to the virtual environment's Python, with the absolute path to tools_server.py as its argument. Set RELAY_ACCOUNT, RELAY_DB and RELAY_MODE to scope the tool session. The default account is AC-1001. FastAPI docs are available at /docs.

For other systems, use Python 3.12 and Node 22. Install requirements.txt into a virtual environment, run `npm install` and `npm run build`, then `python app.py --mode lite`. The checked-in source excludes installed dependencies and weights. The included package-lock.json supports reproducible installs with `npm ci`.

## Free public demo URL

The [Render blueprint](render.yaml) runs the full interactive preview on a free `onrender.com` URL. The root [Dockerfile](Dockerfile) also defaults to this preview when creating a Render web service manually. It builds the React interface and runs one Python API worker with the synthetic SQLite data. The preview uses keyword policy search and the rule-based copilot; it does not download the BGE model or require PostgreSQL.

1. Create a Git repository from this folder and push it to GitHub, GitLab or Bitbucket. Review the files before making the repository public; `.relay/`, `.env*` and local databases are excluded by `.gitignore`.
2. In Render, choose **New → Blueprint**, connect that repository and select `render.yaml`. Choose the **Free** instance and enter a unique `RELAY_PASSWORD` of at least 16 characters when prompted. Do not put the password in the repository.
3. Open the assigned `https://...onrender.com` URL. Sign in as `demo` with that password, then share the URL and password with viewers. The hostname is supplied automatically by Render.

The free service sleeps after 15 minutes without requests and takes about a minute to wake. Its SQLite data resets when it sleeps, restarts or redeploys, which keeps each demonstration temporary. Visitors who use the same password share the current synthetic session and can change its demo orders. Use fictional names only. Render's free plan has monthly usage limits; check its current terms before sharing broadly.

If an existing Render service still uses an earlier image built from the PostgreSQL Dockerfile, deploy the latest commit to rebuild it. The legacy `deploy/Dockerfile.render` remains available for services already configured to use that path.

## Optional private web demo

GitHub publication and hosting are separate from local setup. After reviewing the synthetic code, create a private repository and push the source. The check workflow runs tests with PostgreSQL and Chromium. The image workflow publishes a multi-platform GHCR image only on manual dispatch.

To run the included Compose configuration on a private test host with a DNS name, supply RELAY_HOST (hostname only), RELAY_PASSWORD (unique random password, at least 16 ASCII characters) and PGPASSWORD (separate random value) through the environment or a private, untracked .env file. Run `docker compose up -d --build`. Caddy terminates HTTPS and forwards requests to the single app worker. Sign in with username demo. Only the gateway publishes ports. Use `docker compose down` to stop while preserving volumes. The container uses the deterministic copilot and BGE retrieval. It does not connect to your Mac's Ollama instance.

The shared demo login is for an isolated test environment only. An enterprise rollout would require per-user identity, permissions, data governance, security review, operational monitoring, high availability and authorized provider integrations. This project does not implement or claim access to AT&T's internal systems.
