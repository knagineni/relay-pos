"""Run all synthetic enterprise services on loopback without a Docker daemon."""

import argparse
import asyncio
import json
import os
import secrets
import socket
import sys
from pathlib import Path

from relay.access.service_credentials import COMMERCE_TOKEN_ENV, COPILOT_TOKEN_ENV

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / ".relay" / "demo"


def staff():
    path = HOME / "staff.json"
    if not path.exists():
        with path.open("x") as file:
            json.dump(
                {
                    role: dict(role=role, store="014", password=secrets.token_urlsafe(20))
                    for role in ("manager", "sales", "support", "viewer")
                },
                file,
                indent=2,
            )
    return path.read_text()


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def launch(pg, port, *, split=False):
    from temporalio.testing import WorkflowEnvironment

    provider_port = available_port()
    tools = ROOT / ".relay" / "test-tools"
    tools.mkdir(exist_ok=True)
    async with await WorkflowEnvironment.start_local(
        download_dest_dir=str(tools), dev_server_database_filename=str(HOME / "temporal.db")
    ) as temporal:
        dsn = pg.get_uri()
        common = {
            **os.environ,
            "RELAY_STORE_ID": "014",
            "RELAY_MODE": "postgres",
            "RETAIL_DATABASE_URL": dsn,
            "RELAY_POSTGRES_DSN": dsn,
            "RELAY_TEMPORAL_ADDRESS": temporal.client.service_client.config.target_host,
        }
        token = secrets.token_urlsafe(32)
        provider = {
            "RELAY_PROVIDER_DB": str(HOME / "provider.sqlite3"),
            "RELAY_PROVIDER_TOKEN": token,
        }
        worker = {
            "RELAY_PROVIDER_TOKEN": token,
            "RELAY_PROVIDER_URL": f"http://127.0.0.1:{provider_port}",
        }
        children = []

        async def start(module, args, env):
            children.append(
                await asyncio.create_subprocess_exec(
                    sys.executable, "-m", module, *args, cwd=ROOT, env=env
                )
            )

        async def start_api(factory, api_port, env):
            await start("uvicorn", [factory, "--factory", "--host", "127.0.0.1", "--port", str(api_port)], env)

        try:
            await start_api(
                "relay.providers.order_operations:factory", provider_port,
                {**os.environ, **provider},
            )
            await start("relay.order_execution.worker", [], {**common, **worker})
            if os.getenv("RELAY_KAFKA_BOOTSTRAP"):
                await start("relay.events.kafka_publisher", [], common)
            if split:
                copilot_port = available_port()
                credentials = {
                    name: secrets.token_urlsafe(32) for name in (COMMERCE_TOKEN_ENV, COPILOT_TOKEN_ENV)
                }
                # Give Copilot only its service settings and credentials for the Commerce read API.
                copilot_env = {
                    key: value for key, value in os.environ.items()
                    if not key.startswith(("RELAY_", "RETAIL_", "PG"))
                }
                if url := os.getenv("RELAY_OLLAMA_URL"):
                    copilot_env["RELAY_OLLAMA_URL"] = url
                await start_api(
                    "relay.copilot.service_api:factory", copilot_port,
                    {
                        **copilot_env, **credentials,
                        "RELAY_COMMERCE_URL": f"http://127.0.0.1:{port}",
                        "RELAY_COPILOT_DB": str(HOME / "copilot.sqlite3"),
                    },
                )
                common.update(credentials, RELAY_COPILOT_URL=f"http://127.0.0.1:{copilot_port}")
            uses_oidc = bool(os.getenv("RELAY_OIDC_ISSUER"))
            web_env = common if uses_oidc else {**common, "RELAY_USERS": staff()}
            await start_api("webapp:factory", port, web_env)
            print(f"Relay {'split-service' if split else 'enterprise'} demo at http://127.0.0.1:{port}", flush=True)
            if uses_oidc:
                print("Sign in with your identity provider.", flush=True)
            else:
                print("Staff passwords are in .relay/demo/staff.json.", flush=True)
            print("Issue a customer code with python -m relay.demo code AC-1001.", flush=True)
            await asyncio.wait(
                [asyncio.create_task(p.wait()) for p in children],
                return_when=asyncio.FIRST_COMPLETED,
            )
            raise RuntimeError("A demo service exited. Check its log above.")
        finally:
            for p in children:
                if p.returncode is None:
                    p.terminate()
            await asyncio.gather(*(p.wait() for p in children))


def main():
    import pgserver

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "code"), nargs="?", default="start")
    parser.add_argument("account", nargs="?", default="AC-1001")
    parser.add_argument("--port", type=int, default=8019)
    parser.add_argument("--env-file", type=Path, help="Load local settings from this dotenv file")
    parser.add_argument("--split", action="store_true", help="Run Copilot in a separate service")
    args = parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv

        if not args.env_file.is_file():
            parser.error(f"Settings file not found: {args.env_file}")
        load_dotenv(args.env_file)
    os.umask(0o077)
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    pg = pgserver.get_server(HOME / "postgres")
    try:
        if args.action == "code":
            from relay.commerce.ledger import CommerceLedger
            from relay.access.verification_codes import issue

            print(issue(CommerceLedger(dsn=pg.get_uri(), store_id="014"), args.account))
        else:
            asyncio.run(launch(pg, args.port, split=args.split))
    except KeyboardInterrupt:
        pass
    finally:
        pg.cleanup()


if __name__ == "__main__":
    main()
