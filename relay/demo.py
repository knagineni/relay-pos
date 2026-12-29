"""Run all synthetic enterprise services on loopback without a Docker daemon."""

import argparse
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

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


async def launch(pg, port):
    import socket

    from temporalio.testing import WorkflowEnvironment

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        provider_port = sock.getsockname()[1]
    tools = ROOT / ".relay" / "test-tools"
    tools.mkdir(exist_ok=True)
    async with await WorkflowEnvironment.start_local(
        download_dest_dir=str(tools), dev_server_database_filename=str(HOME / "temporal.db")
    ) as temporal:
        common = {
            **os.environ,
            "RELAY_STORE_ID": "014",
            "RELAY_MODE": "postgres",
            "RETAIL_DATABASE_URL": pg.get_uri(),
            "RELAY_POSTGRES_DSN": pg.get_uri(),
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

        try:
            await start(
                "uvicorn",
                [
                    "relay.integrations.provider:factory",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(provider_port),
                ],
                {**os.environ, **provider},
            )
            await start("relay.workflows.worker", [], {**common, **worker})
            if os.getenv("RELAY_KAFKA_BOOTSTRAP"):
                await start("relay.events.publisher", [], common)
            await start(
                "uvicorn",
                ["webapp:factory", "--factory", "--host", "127.0.0.1", "--port", str(port)],
                {**common, **({} if os.getenv("RELAY_OIDC_ISSUER") else {"RELAY_USERS": staff()})},
            )
            print(f"Relay enterprise demo at http://127.0.0.1:{port}", flush=True)
            if os.getenv("RELAY_OIDC_ISSUER"):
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
            from relay.pos.store import Store
            from relay.security.issue import issue

            print(issue(Store(dsn=pg.get_uri(), store_id="014"), args.account))
        else:
            asyncio.run(launch(pg, args.port))
    except KeyboardInterrupt:
        pass
    finally:
        pg.cleanup()


if __name__ == "__main__":
    main()
