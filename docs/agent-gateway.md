# Microsoft Copilot Studio and Salesforce Agentforce

The optional Agent Gateway runs alongside the [split Relay deployment](microservices.md). Copilot Studio can compare devices and price a draft cart. Agentforce can investigate an order and save a reviewed note on a Salesforce case. Commerce still owns pricing, quotes, consent and checkout. The gateway uses the existing private Commerce read API and has no database credentials.

## Run the gateway

Use a split demo configured with a local `RELAY_USERS` staff directory. Add a distinct random `RELAY_AGENT_SCOPE_SECRET` of at least 32 characters to the split deployment's environment file and export the same value in the terminal used for issuing connector keys.

```sh
docker compose --env-file .env.services \
  -f deploy/compose.services.yaml -f deploy/compose.agent-gateway.yaml \
  up -d --build
curl --fail http://127.0.0.1:8027/health
```

Point a dedicated HTTPS endpoint reachable by your Microsoft and Salesforce environments at the gateway's loopback port. Route `/v1/microsoft/*` and `/v1/salesforce/*` to this service. The Commerce and Copilot private routes stay on their container network.

### Generate the connector definitions

Replace the example hostname with the gateway's HTTPS origin.

```sh
python -m relay.agent_gateway export microsoft --url https://agents.example.com > relay-microsoft.json
python -m relay.agent_gateway export salesforce --url https://agents.example.com > relay-salesforce.json
```

### Issue an account-scoped connector key

Generate a new customer code using the existing operator console.

```sh
docker compose --env-file .env.services -f deploy/compose.services.yaml \
  exec commerce python -m relay.access.verification_codes AC-1001
python -m relay.agent_gateway issue microsoft --actor manager --account AC-1001
```

The second command prompts for the staff password and one-time customer code. It authenticates that staff member to Commerce, checks their role and redeems the code. Save the key as the platform connection's `X-Relay-Key` credential. For Salesforce, issue a fresh customer code and run the command with `salesforce` in place of `microsoft`.

Each key is valid for up to ten minutes and is bound to one platform, store, staff member and account. Commerce checks the verification on every call. The Microsoft connector requires the Relay `sell` permission, and the Salesforce connector requires `recover`. Renew the connection credential with a fresh key when switching accounts or when verification expires. Use a dedicated sandbox connection for each staff member. The issuer is designed for the synthetic Basic-auth demo.

## Microsoft Copilot Studio sales workflow

1. Import `relay-microsoft.json` as a [Power Platform custom connector](https://learn.microsoft.com/en-us/connectors/custom-connectors/define-openapi-definition). Create a connection with the Microsoft key under API key authentication. Add **GetRelaySalesContext** and **PreviewRelayCart** as tools to a staff-facing agent. [Copilot Studio connector tools](https://learn.microsoft.com/microsoft-copilot-studio/copilot-ai-plugins)
2. Add these instructions to the agent or to a sales topic.

   > Gather the requested action, account-wide monthly budget and minimum data allowance. Use GetRelaySalesContext for the verified account. For upgrades and plan changes, ask the staff member to select the existing line if the target is ambiguous. Use the catalog's device SKUs and plan IDs, and choose available devices. For each candidate you present, call PreviewRelayCart with the proposed items, maximum monthly budget in cents and minimum data allowance in GB. Use the returned account monthly total, due-today amount, and after-financing total. Recommend a cart only if it passes both returned checks. Present any other result as outside the requested constraints. Show the draft line selections so the staff member can continue in Relay.

3. Test with `AC-1001` and “Upgrade my line with 50 GB of hotspot under $90 per month.” The Google Pixel 9 with Unlimited Extra is a candidate at $80/month and $30 due today under the default price book. The staff member can enter the proposed selections in the regular Relay cart, review a saved quote and obtain consent there.

## Salesforce Agentforce support workflow

1. Create a Salesforce External Credential with **Custom** authentication and store the Salesforce connector key in its principal. Map the value to the `X-Relay-Key` custom header. Create a Named Credential with the gateway's HTTPS origin, disable the generated Authorization header, and grant the sandbox staff permission set access to the principal. [Salesforce Named Credential custom headers](https://help.salesforce.com/s/articleView?id=sf.nc_custom_headers_and_api_keys.htm&language=en_US&type=5)
2. Register `relay-salesforce.json` in **External Services** using that Named Credential. Create an Agentforce action from the **InvestigateRelayOrder** operation and add it to a support subagent in an Employee Agent. [Agentforce External Services actions](https://help.salesforce.com/s/articleView?id=platform.external_services_custom_agent_actions.htm&language=en_US&type=5)
3. Deploy the case note field, Apex action and permission set to your authorized Salesforce sandbox. Assign **Relay Support Note** to the sandbox support staff using the action. Salesforce case sharing determines which cases those staff can edit. Add the field to the case page if staff will review the saved note there.

   ```sh
   cd deploy/salesforce
   sf project deploy start --source-dir force-app --target-org YOUR_SANDBOX \
     --test-level RunSpecifiedTests --tests SaveRelayCaseNoteTest
   ```

4. Add **Save Relay Case Note** as an Apex Agent Action. Turn on **Require user confirmation**. Map the case ID from the open case record and the note from the investigation result. The action updates the dedicated field with the latest reviewed investigation, so repeating the same note does not create duplicate case comments. [Configure Agentforce action confirmation](https://help.salesforce.com/s/articleView?id=ai.agent_actions_custom.htm&language=en_US&type=5)
5. Add these instructions to the support subagent.

   > Use the Salesforce case in context and the Relay order reference provided for that case. Confirm the case and order association with the staff member if it is unclear. Call InvestigateRelayOrder for that reference. Report the returned order state and next step. Show the returned case note for review. Offer to save it only on the case in context and use Save Relay Case Note after staff confirmation. If Relay reports an unavailable verification or order, ask staff to check the reference and renew the connection for the correct verified account. Direct recovery, refunds and checkout decisions to the existing Relay staff workflow.

6. Test with an order in **eSIM timeout before capture** and a synthetic Salesforce case. The investigation should report `PROVISION_PENDING` and direct the staff member to the existing order in Relay Support. Confirm the note action, then check the dedicated field on the case.

The repo supplies the gateway, connector exports, Salesforce action source and local tests. Importing the connectors, configuring the agents and deploying Salesforce metadata are tenant operations.
