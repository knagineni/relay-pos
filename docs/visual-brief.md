# Relay POS visual brief

Relay POS is a synthetic wireless retail workspace for store staff. It demonstrates customer verification, device and plan sales, order approval, eSIM provisioning, and support recovery. Use fictional accounts, prices, payments, and activation results throughout the visuals.

## Screens and visual style

Use the actual workspace as the UI reference. A dark blue-green header carries the Relay wordmark, the Point of sale, Orders, Support, Knowledge, and Activity tabs, and staff identity. The workspace uses a light gray-blue background, white rounded cards, green primary actions, and purple Copilot actions. The desktop Sales view has a customer summary above a two-column workspace, with device and plan selection on the left and Order estimate on the right. Customer lookup, Copilot, and order details open in right-hand drawers.

| Visual | Content |
| --- | --- |
| Sales workspace | Show Maya Chen (`AC-1001`), Equipment upgrade, Google Pixel 9, Unlimited Extra with 50 GB hotspot, and the Order estimate. A synthetic Google Pixel 9 and Unlimited Extra upgrade starts at $80/month and $30 due today under the default price book when no trade-in or promotion is selected. |
| Sales Copilot | Show the question “Upgrade equipment with 50 GB hotspot under $90,” the proposed cart and verified totals, the **Load proposed order** action, and the run trace. Show staff review as a separate action after the cart is loaded. |
| Checkout and support | Show the saved quote revision, simulated consent, and **Submit simulated order**. For the recovery screen, show an eSIM timeout before capture, an order reference, **Retry eSIM provisioning**, and the transaction timeline. |
| Activity | Show the **Agent runs** and **Transaction log** tabs. Agent traces can show the planner, workflow engine and tool timings. |

UI references are `ui/App.tsx`, `ui/style.css`, `ui/quotes/`, `ui/copilot/`, `ui/orders/`, `ui/activity/`, and `ui/layout/`. The standalone policy search page is `ui/policies.html`. Mockups based on the source should be labeled as mockups.

## Architecture and workflows

**Split pilot architecture.** The browser reaches the Commerce API through Caddy. Commerce owns verified account access, catalog, pricing, quotes, approvals, and the PostgreSQL ledger. The separate Sales Copilot runs LangGraph and uses private read-only Commerce tools through MCP. It stores its own run history and can use local Gemma through Ollama. The Temporal worker executes approved checkout and calls a synthetic provider. The optional Kafka publisher consumes committed outbox events. Keycloak provides optional staff sign-in. MuleSoft can act as a sandbox provider adapter. The lightweight preview uses SQLite and local checkout execution.

**Sales and checkout.** A staff member selects and verifies an account, then edits a cart or loads a Copilot suggestion. Commerce estimates the cart and creates a quote for staff review. Approval with consent commits the exact quote revision. Checkout reserves stock, authorizes payment, creates the order, provisions and verifies service, captures payment, and applies the account update and receipt. A price change sends the sale back for approval. A pre-capture eSIM timeout pauses for provisioning retry, while a post-capture activation failure resumes activation only.

**External agent workflows.** Microsoft Copilot Studio and Salesforce Agentforce each connect to the optional Relay Agent Gateway. The gateway calls Commerce's read-only API with an account-scoped credential. Copilot Studio reads account context and previews a draft cart against a budget and data requirement. Agentforce retrieves order status and a recommended next step. After staff confirmation, a Salesforce action can save the note on the Salesforce case. The Salesforce note is stored in Salesforce. Relay staff handle Relay checkout and order recovery.

| Subject | Source paths |
| --- | --- |
| Project map and deployment modes | `README.md`, `docs/microservices.md`, `deploy/compose.services.yaml` |
| Checkout ordering and recovery | `docs/enterprise.md`, `relay/commerce/ledger.py`, `relay/order_execution/steps.py` |
| Built-in Copilot | `relay/copilot/workflow.py`, `relay/copilot/workflow_nodes.py`, `relay/mcp/` |
| Microsoft and Salesforce integrations | `docs/agent-gateway.md`, `relay/agent_gateway/tool_routes.py`, `deploy/compose.agent-gateway.yaml`, `deploy/salesforce/` |

## Starter prompt for ChatGPT

> Using this visual brief and the attached Relay POS source when available, create a visual walkthrough for a wireless retail demo. Produce a split-service architecture diagram, a checkout sequence diagram with consent and the pre-capture eSIM retry, and three consistent desktop mockups for Sales, Copilot and Order Support. Match the source UI's layout, colors and labels. Make the diagrams editable in Mermaid or SVG and give the mockups clear, readable interface text. Label optional integrations and keep Relay checkout separate from the read-only agent workflows and the Salesforce case-note update. Use synthetic demo data and identify the source files that informed each visual.
