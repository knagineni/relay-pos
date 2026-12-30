"""Relay local sales workspace and policy search CLI."""

import argparse
import json

from relay.copilot.ollama import explain
from relay.policies.checks import check
from relay.policies.index import REGIONS, Index


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", choices=["postgres", "lite", "preview"], default="postgres")
    p.add_argument("--check", action="store_true")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--search")
    p.add_argument("--region", choices=REGIONS, default="EAST")
    p.add_argument("--on", help="YYYY-MM-DD")
    p.add_argument("--topic", default="")
    p.add_argument("--gemma", action="store_true")
    p.add_argument("--port", type=int, default=8018)
    args = p.parse_args()
    index = Index(args.mode)
    if args.check:
        check(index)
    if args.search:
        result = index.search(args.search, args.region, args.topic, args.on)
        if args.gemma:
            try:
                result["summary"] = explain(result)
            except (OSError, ValueError, KeyError, TypeError):
                result["notice"] = "Gemma unavailable. Review the retrieved passages."
        print(json.dumps(result, indent=2))
    if args.serve or not (args.check or args.search):
        import uvicorn

        from relay.api.workspace_app import create_app

        uvicorn.run(create_app(index), host="127.0.0.1", port=args.port, workers=1)


if __name__ == "__main__":
    main()
