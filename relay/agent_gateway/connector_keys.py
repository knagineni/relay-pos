"""Issue short-lived connector keys tied to a verified Relay account and platform."""

from enum import StrEnum

from itsdangerous import URLSafeTimedSerializer

from relay.access.service_credentials import AccountScope

KEY_HEADER = "X-Relay-Key"
KEY_LIFETIME = 600


class Platform(StrEnum):
    MICROSOFT = "microsoft"
    SALESFORCE = "salesforce"

    @property
    def permission(self):
        return "sell" if self is Platform.MICROSOFT else "recover"


def signer(secret, platform):
    # Separate signing contexts prevent reuse of a key on the other platform's routes.
    return URLSafeTimedSerializer(secret, salt=f"relay-agent-gateway-v1:{platform}")


def issue_key(secret, platform, scope):
    return signer(secret, platform).dumps(scope.model_dump())


def verified_scope(secret, platform, key):
    data = signer(secret, platform).loads(key, max_age=KEY_LIFETIME)
    scope = AccountScope.model_validate(data)
    if not scope.verification:
        raise ValueError("Account verification is required")
    return scope
