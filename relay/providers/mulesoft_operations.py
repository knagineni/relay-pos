"""Sandbox operations contract for a MuleSoft-managed provider."""

from urllib.parse import urlsplit

import httpx

from relay.access.service_credentials import service_token
from relay.telemetry import carrier

OUTCOMES = {
    "AUTHORIZE": {"OK", "DECLINED", "UNKNOWN"},
    "ORDER": {"OK", "REJECTED"},
    "PROVISION": {"OK", "TIMEOUT", "REJECTED"},
    "RECONCILE": {"CAPTURED", "NO_CHARGE"},
}


def invoke(url, op):
    target = urlsplit(url)
    if (target.scheme != "https" or not target.hostname or target.username is not None
            or target.query or target.fragment or target.path in {"", "/"}):
        raise ValueError("Configure the full HTTPS MuleSoft operations URL")
    response = httpx.post(
        url,
        json={"reference": op.reference, "action": op.action, "amount": op.amount, "currency": "USD"},
        headers={
            **carrier(),
            "Authorization": "Bearer " + service_token("RELAY_MULESOFT_TOKEN"),
            "Idempotency-Key": op.reference + ":" + op.action,
            "X-Correlation-ID": op.reference,
        },
        timeout=4,
        trust_env=False,
    )
    response.raise_for_status()
    result = response.json()
    if (not isinstance(result, dict) or not isinstance(result.get("ref"), str)
            or not 1 <= len(result["ref"]) <= 160 or not isinstance(result.get("status"), str)
            or result["status"] not in OUTCOMES.get(op.action, {"OK"})):
        raise ValueError("Invalid MuleSoft operations response")
    return {"ref": result["ref"], "status": result["status"]}
