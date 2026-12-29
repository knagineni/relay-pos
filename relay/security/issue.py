"""Issue one synthetic customer code from a separate operator console."""

import hashlib
import secrets
import sys
import time

from relay.pos.models import Invalid
from relay.pos.store import Store


def digest(account, code):
    return hashlib.sha256((account + ":" + code).encode()).hexdigest()


def issue(store, account):
    code = secrets.token_hex(5)
    with store.tx() as db:
        store.customer(db, account)
        db.execute("DELETE FROM verification_codes WHERE account=?", (account,))
        db.execute(
            "INSERT INTO verification_codes VALUES(?,?,?,?)",
            (account, digest(account, code), time.time() + 300, 5),
        )
    return code


def redeem(store, actor, account, code):
    with store.tx() as db:
        row = db.execute(
            "SELECT value,expires,remaining FROM verification_codes WHERE account=?", (account,)
        ).fetchone()
        if row and row[1] > time.time() and row[2] > 0:
            if secrets.compare_digest(row[0], digest(account, code)):
                db.execute("DELETE FROM verification_codes WHERE account=?", (account,))
                return store.verify(db, actor, account)
            db.execute(
                "UPDATE verification_codes SET remaining=remaining-1 WHERE account=?", (account,)
            )
        store.log(db, account, "VERIFY_DENIED", f"{actor} verification rejected")
    raise Invalid("Invalid or expired demo code. Request a fresh code.")


if __name__ == "__main__":
    print(issue(Store(), sys.argv[1]))
