"""Export connector contracts or issue a key through a local Relay staff account."""

import argparse
import json
from getpass import getpass
from urllib.parse import urlsplit

import httpx

from relay.access.service_credentials import AccountScope, service_token

from .connector_specs import connector_spec
from .connector_keys import Platform, issue_key


def issue_for_staff(client, secret, platform, actor, account, code):
    # Commerce supplies the authenticated role before we redeem the one-time code.
    snapshot = client.get("/api/store").raise_for_status().json()
    staff = snapshot["staff"]
    if not staff["restricted"] or staff["auth"] != "local" or platform.permission not in staff["permissions"]:
        raise ValueError(f"Sign in to Commerce with a local staff account with the {platform.permission} permission.")
    verified = client.post("/api/verify", json={"account": account, "code": code}).raise_for_status().json()
    scope = AccountScope(store=snapshot["storeId"], actor=actor, account=account, verification=verified["verification"])
    return issue_key(secret, platform, scope)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="Print the platform's OpenAPI connector definition.")
    export.add_argument("platform", type=Platform, choices=list(Platform))
    export.add_argument("--url", required=True, help="HTTPS origin of the Agent Gateway.")
    issue = commands.add_parser("issue", help="Verify an account and print a short-lived connector key.")
    issue.add_argument("platform", type=Platform, choices=list(Platform))
    issue.add_argument("--commerce-url", default="http://127.0.0.1:8026")
    issue.add_argument("--actor", required=True, help="Local Relay staff username.")
    issue.add_argument("--account", required=True, help="Synthetic Relay account ID.")
    args = parser.parse_args()

    try:
        if args.command == "export":
            print(json.dumps(connector_spec(args.platform, args.url), indent=2))
            return
        endpoint = urlsplit(args.commerce_url)
        if endpoint.scheme != "https" and not (
            endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "localhost", "::1"}
        ):
            raise ValueError("Use HTTPS or a loopback Commerce URL for staff credentials.")
        secret = service_token("RELAY_AGENT_SCOPE_SECRET")
        password = getpass("Relay staff password: ")
        code = getpass("One-time customer code: ")
        with httpx.Client(
            base_url=args.commerce_url, auth=(args.actor, password), timeout=5, trust_env=False,
        ) as client:
            print(issue_for_staff(client, secret, args.platform, args.actor, args.account, code))
    except (ValueError, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")
    except httpx.HTTPStatusError as exc:
        parser.exit(1, f"Commerce returned HTTP {exc.response.status_code}. Check staff access and the customer code.\n")
    except httpx.RequestError:
        parser.exit(1, "Commerce is unavailable. Check the Commerce URL and try again.\n")


if __name__ == "__main__":
    main()
