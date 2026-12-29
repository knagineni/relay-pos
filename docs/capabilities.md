# Synthetic capability inventory

This inventory describes Relay behavior verified against its own rules. Production parity, customer authentication requirements, authorized integrations and provider contracts remain unverified. A TMF number indicates a potential adapter boundary from the proposed architecture. No TM Forum conformance is claimed.

| Domain | Pilot behavior and dependencies | Failure and acceptance check | Remaining scope |
| --- | --- | --- | --- |
| Customers | Find demo customers, create empty accounts and verify by expiring code. Staff directory and ledger. | Reject reused codes, wrong account and wrong store. Mask line details before verification. | Carrier CRM, authorized-user checks, customer self-service and lifecycle management |
| Sales | Upgrade, add lines and change plans using either screen forms or reviewed proposals. | Reject locked, pending and financed upgrades. Manual checkout works with AI disabled. | Cross-selling and additional product types |
| Products | Device and plan catalog plus customer-owned devices for new lines. Potential TMF620 adapter. | A sold-out device cannot be quoted. | Accessories, bundles and authoritative catalog |
| Promotions | Date, region, trade condition and versioned rules. Potential TMF679 qualification. | No ineligible credits. A price-book change blocks stale approval. | Certified offer rules and stacking |
| Financing | Fixed 24-month installments. Account service records existing financing. | A plan-only change retains existing credits and financing. | Underwriting, payoff and installment schedule |
| Trade-in | Good or fair condition drives estimated monthly credit. | No trade-in on a new line. Preserve both credits in the combined proposal. | Inspection, logistics and credit settlement |
| Inventory | Reserve, allocate and release quantities in the store ledger. Potential TMF637 boundary. | Release on rejection. Duplicate execution cannot reserve twice. | Fulfillment and store transfers |
| Cart and quote | Up to five changes and six account lines. Saved drafts with immutable quote versions. Potential TMF663 and TMF648 adapters. | Enforce 15-minute expiry. Changed price requires fresh consent. | Taxes, standalone cart synchronization and certified pricing |
| Payments | Synthetic authorize, capture, void and reconcile operations. No payment instruments accepted. | Uncertain outcomes block another order. Exactly one capture on tested retries. | Real terminal, refunds, settlement and payment compliance review |
| Orders | Approve, decline, inspect, save for later and recover. Potential TMF622 adapter. | Reused request keys with different carts fail. Stale orders do not execute. | Post-submit amendments and cancellation |
| Provisioning | Synthetic eSIM provisioning, verification and retry. | Timeout before capture keeps the original authorization. Service loss after capture retains the receipt. | Physical SIM, number transfer and real network status |
| Post-sales | Receipt, order investigation and service recovery. | A different account cannot inspect the order. | Returns, exchanges, warranty and disputes |
| Retail operations | Named staff roles, PostgreSQL schemas and task queues per store, event feed and support reconciliation. | Another store cannot see the first store's orders. | Corporate SSO, supervisor thresholds and end-of-day reconciliation |
| Support | Correlation, agent trace, provider evidence, policy lookup and controlled retries. Potential TMF621 boundary. | Failed provisioning identifies the recovery path. Agents cannot approve, retry or charge. | Ticketing, alerting and audited escalation |
| Compliance | Synthetic verification references, role checks, explicit consent and audit records. | Sales users cannot recover a payment and support users cannot approve quotes. | Privacy review, retention, independent audit storage and formal certification |

## Migration gates

1. Obtain authorized workflow definitions and certified synthetic fixtures. Map each capability to its system of record, entitlement checks, rollback owner and expected provider responses.
2. Start with read-only catalog and quote comparisons. Compare structured price components, eligibility and policies. Never submit a shadow payment, order or provisioning request.
3. Assign one execution owner per store and operation. Drain or reconcile existing transactions before switching routing. Keep the original provider reference for retries.
4. Expand only after parity tests, recovery drills, audit review and performance measurements meet approved targets. The availability and security targets in the proposal are goals, not measured service levels.

The development stack uses built-in role checks, a synthetic HTTP provider, a PostgreSQL event outbox and optional OTLP export. Keycloak, OpenBao, APISIX, OPA, Kafka, GPU inference, Langfuse, monitoring dashboards and automated GitOps promotion remain separate infrastructure work.
