"""Local synthetic staff directory and account verification. No production identities."""

import json
import os
import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.security import HTTPBasic

from relay.contracts import RuleViolation

ROLES = {
    "sales": {"sell", "assist"},
    "support": {"recover", "assist"},
    "manager": {"recover", "assist", "sell", "events"},
    "viewer": set(),
}


@dataclass(frozen=True)
class StaffIdentity:
    name: str
    role: str
    restricted: bool
    display: str = ""
    auth: str = "local"

    def require(self, permission):
        if permission not in ROLES[self.role]:
            raise HTTPException(403, "This operation requires a different staff role.")


class AccountAccess:
    def __init__(self, store):
        self.store = store
        self.oidc = None
        if any(os.getenv(key) for key in (
            "RELAY_OIDC_ISSUER", "RELAY_OIDC_CLIENT_ID", "RELAY_OIDC_CLIENT_SECRET"
        )):
            from .staff_oidc import OIDC

            self.oidc = OIDC(store.store_id)
        self.basic = HTTPBasic(auto_error=False)
        self.users = json.loads(os.getenv("RELAY_USERS") or "{}")
        if self.oidc and (self.users or os.getenv("RELAY_PASSWORD")):
            raise RuntimeError("Use OIDC or local staff credentials, not both")
        self.restricted = bool(self.users or self.oidc)
        enterprise = bool(store.dsn or os.getenv("RELAY_TEMPORAL_ADDRESS"))
        if enterprise and not (self.users or self.oidc):
            raise RuntimeError("Configure OIDC or RELAY_USERS for enterprise checkout")
        if self.users:
            for name, record in self.users.items():
                if (
                    not name
                    or record["role"] not in ROLES
                    or len(record["password"]) < 16
                    or not record.get("store")
                ):
                    raise RuntimeError("Invalid staff directory")
        elif password := os.getenv("RELAY_PASSWORD"):
            self.users = {
                "demo": {"password": password, "role": "manager", "store": store.store_id}
            }
        if os.getenv("RELAY_WEB") == "1" and not self.oidc and (
            not self.users
            or not (os.getenv("RELAY_HOST") or os.getenv("RENDER_EXTERNAL_HOSTNAME"))
            or any(len(u["password"]) < 16 for u in self.users.values())
        ):
            raise RuntimeError("Configure staff credentials and a web hostname before web access")

    async def authenticate(self, request):
        if self.oidc:
            identity = self.oidc.identity(request)
            return (
                StaffIdentity(identity["sub"], identity["role"], True, identity["display"], "oidc")
                if identity
                else None
            )
        if not self.users:
            return StaffIdentity("preview", "manager", False)
        try:
            credentials = await self.basic(request)
        except HTTPException:
            return None
        if not credentials:
            return None
        user = self.users.get(credentials.username)
        if (
            not user
            or user["store"] != self.store.store_id
            or not secrets.compare_digest(credentials.password.encode(), user["password"].encode())
        ):
            return None
        return StaffIdentity(credentials.username, user["role"], self.restricted)

    def check(self, request: Request, account, permission=None):
        actor = request.state.actor
        if permission:
            actor.require(permission)
        if not actor.restricted:
            return None
        ref = request.headers.get("X-Verification", "")
        try:
            with self.store.tx(False) as con:
                self.store.validate_verification(con, actor.name, account, ref)
        except RuleViolation as exc:
            raise HTTPException(403, "Verify this account first.") from exc
        return ref

    def visible(self, request, snapshot):
        person = request.state.actor
        snapshot["staff"] = {
            "name": person.display or person.name,
            "role": person.role,
            "permissions": sorted(ROLES[person.role]),
            "restricted": person.restricted,
            "auth": person.auth,
        }
        if not person.restricted:
            return snapshot
        with self.store.tx(False) as db:
            row = db.execute(
                "SELECT account,version,expires FROM customer_verifications WHERE id=? AND actor=?",
                (request.headers.get("X-Verification", ""), person.name),
            ).fetchone()
        import time

        account = None
        for c in snapshot["customers"]:
            if row and row[0] == c["id"] and row[1] == c["version"] and row[2] > time.time():
                account = c["id"]
                snapshot["verifiedUntil"] = row[2]
            else:
                c.update(name=c["name"][:1] + "•••", lines=[], locked=False, masked=True)
        snapshot["sales"] = [s for s in snapshot["sales"] if s["account"] == account]
        snapshot["traces"] = [
            r for r in snapshot["traces"] if r["account"] == account and r.get("actor") == person.name
        ]
        ids = {s["id"] for s in snapshot["sales"]}
        snapshot["events"] = [e for e in snapshot["events"] if e["sale"] in ids]
        return snapshot
