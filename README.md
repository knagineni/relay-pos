# Relay POS

Relay POS is a **synthetic wireless sales demo**. Accounts, prices, inventory, payments and activations are fictional. It has no carrier connection. Use synthetic data only.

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

### Try a sale

1. Keep **Maya Chen** selected. In **Sales copilot**, choose **Upgrade with 30 GB under $80**, then load the proposed Aero 12 and Plus plan.
2. In **Sale summary**, choose **Price changes**. Review the revised quote, select simulated consent and approve again to get a receipt.
3. Open **Activity** to see the trace. For a recovery example, switch to **Elias Rivera**, choose **Activation fails**, complete a sale and select **Retry activation only** in **Support**.

Only approval can trigger a synthetic charge. Aero Mini is intentionally out of stock; AC-1003 is locked. Quotes expire after 15 minutes.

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

If an older Render service still builds the PostgreSQL image, deploy the latest commit. Services configured for `deploy/Dockerfile.render` can keep that path.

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

| Path | Purpose |
| --- | --- |
| [ui/](ui/) | React interface and API client |
| [relay/api/](relay/api/) | FastAPI routes and access checks |
| [relay/pos/](relay/pos/) | Catalog, pricing, quotes and transaction ledger |
| [relay/langgraph/](relay/langgraph/) and [relay/mcp/](relay/mcp/) | Read-only copilot workflow and tools |
| [relay/knowledge/](relay/knowledge/) | Policy search and embeddings |
| [relay/workflows/](relay/workflows/) | Local checkout and Temporal worker |
| [relay/integrations/](relay/integrations/) | Synthetic provider and MuleSoft sandbox adapter |
| [docs/capabilities.md](docs/capabilities.md) | Implemented and deferred capabilities |

The preview is for demonstration, not real payments or customer data. A production rollout needs authorized integrations, identity, security and operational review.
