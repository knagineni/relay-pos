# Capability inventory

Relay verifies these behaviors against **synthetic data and rules only**. It does not claim carrier integration, TM Forum conformance or production readiness.

| Area | Implemented in the pilot | Still needed for production |
| --- | --- | --- |
| Customers and access | Demo accounts, OIDC staff sign-in, roles, expiring verification codes and masked details | Carrier CRM, customer identity and lifecycle rules |
| Sales and pricing | Upgrades, new lines, plan changes, quotes, promotions, trade-in estimates and 36-month financing | Certified pricing, taxes, underwriting and offer stacking |
| Catalog and stock | Devices, plans, eligibility checks, reservation and release | Authoritative catalog, fulfillment and transfers |
| Orders and payments | Reviewed approvals, saved orders, synthetic authorize/capture/void and retry-safe ledger | Real payment terminal, settlement, refunds and cancellations |
| Provisioning and support | Synthetic eSIM, receipts, investigation, reconciliation and controlled recovery | Live network status, number transfer, returns and ticketing |
| Copilot and policy | Read-only tool calls, traces, policy search and optional local Gemma summaries | Validated knowledge sources, monitoring and model governance |
| Operations | Store separation, audit events, Kafka outbox delivery, service health probes and optional telemetry | Independent audit storage, tested backup and restore, alerting and security review |

The copilot cannot approve, retry or charge an order. A changed quote requires fresh consent; uncertain outcomes block another submission until reconciliation.

## Path to a real integration

1. Obtain authorized workflows and provider contracts. Assign a system of record and rollback owner to each operation.
2. Compare catalog, pricing and eligibility using read-only requests and certified test data.
3. Add write operations only after parity tests, recovery drills, audit review and performance checks pass.

See the [pilot guide](enterprise.md) for the local walkthrough and the [microservices guide](microservices.md) for deployment. Relay supports Keycloak, Kafka, optional Ollama inference, and a MuleSoft sandbox adapter. The separate services connect to those external systems through configuration.
