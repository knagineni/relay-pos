"""OIDC browser sign-in for an externally managed identity provider."""

import os
import time
from urllib.parse import urlencode, urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse


class OIDC:
    def __init__(self, store_id):
        from authlib.integrations.starlette_client import OAuth

        self.issuer = os.getenv("RELAY_OIDC_ISSUER", "").rstrip("/")
        self.client_id = os.environ.get("RELAY_OIDC_CLIENT_ID", "")
        self.client_secret = os.environ.get("RELAY_OIDC_CLIENT_SECRET", "")
        self.public_url = os.environ.get("RELAY_PUBLIC_URL", "").rstrip("/")
        self.session_secret = os.environ.get("RELAY_SESSION_SECRET", "")
        self.provider_logout = os.getenv("RELAY_OIDC_PROVIDER_LOGOUT") == "1"
        self.store_id = store_id
        host = urlsplit(self.public_url)
        issuer = urlsplit(self.issuer)
        self.local = (
            os.getenv("RELAY_OIDC_LOCAL") == "1"
            and os.getenv("RELAY_WEB") != "1"
            and not os.getenv("RENDER_EXTERNAL_HOSTNAME")
            and issuer.scheme == host.scheme == "http"
            and issuer.hostname == host.hostname == "127.0.0.1"
        )
        if (
            (not self.local and (issuer.scheme != "https" or host.scheme != "https"))
            or not issuer.hostname
            or not host.hostname
            or issuer.username is not None
            or host.username is not None
            or host.path
            or host.query
            or host.fragment
            or not self.client_id
            or len(self.client_secret) < 16
            or len(self.session_secret) < 32
        ):
            raise RuntimeError("Configure HTTPS OIDC issuer, public URL, client and session secrets")
        oauth = OAuth()
        self.client = oauth.register(
            name="relay",
            client_id=self.client_id,
            client_secret=self.client_secret,
            issuer=self.issuer,
            server_metadata_url=self.issuer + "/.well-known/openid-configuration",
            client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256"},
        )

    def identity(self, request):
        identity = request.session.get("relay_identity")
        if not isinstance(identity, dict) or identity.get("expires", 0) <= time.time():
            return None
        if identity.get("store") != self.store_id:
            return None
        return identity

    def attach(self, api):
        @api.get("/auth/login")
        async def login(request: Request):
            reauthenticate = request.session.get("relay_signed_out", False)
            request.session.clear()
            return await self.client.authorize_redirect(
                request,
                self.public_url + "/auth/callback",
                **({"prompt": "login"} if reauthenticate else {}),
            )

        @api.get("/auth/callback")
        async def callback(request: Request):
            try:
                token = await self.client.authorize_access_token(request)
                claims = token["userinfo"]
            except Exception as exc:
                request.session.clear()
                raise HTTPException(401, "Sign-in could not be verified.") from exc
            audience = claims.get("aud", [])
            if isinstance(audience, str):
                audience = [audience]
            role = claims.get("relay_role")
            store = claims.get("relay_store")
            subject = claims.get("sub")
            expires = claims.get("exp")
            if (
                claims.get("iss") != self.issuer
                or self.client_id not in audience
                or not isinstance(subject, str)
                or not subject
                or not isinstance(role, str)
                or role not in {"viewer", "sales", "support", "manager"}
                or store != self.store_id
                or not isinstance(expires, (int, float))
                or expires <= time.time()
            ):
                request.session.clear()
                raise HTTPException(403, "This account is not assigned to this store.")
            request.session.clear()
            request.session["relay_identity"] = {
                "sub": subject,
                "display": str(claims.get("preferred_username") or subject)[:80],
                "role": role,
                "store": store,
                "expires": min(expires, time.time() + 900),
            }
            return RedirectResponse("/", status_code=303)

        @api.get("/auth/logout")
        async def logout(request: Request):
            request.session.clear()
            request.session["relay_signed_out"] = True
            if self.provider_logout:
                import httpx
                from authlib.integrations.base_client import OAuthError

                try:
                    metadata = await self.client.load_server_metadata()
                except (httpx.HTTPError, OAuthError):
                    metadata = {}
                endpoint = metadata.get("end_session_endpoint")
                if endpoint:
                    query = urlencode({
                        "client_id": self.client_id,
                        "post_logout_redirect_uri": self.public_url + "/auth/signed-out",
                    })
                    separator = "&" if urlsplit(endpoint).query else "?"
                    return RedirectResponse(endpoint + separator + query, status_code=303)
            return RedirectResponse("/auth/signed-out", status_code=303)

        @api.get("/auth/signed-out")
        async def signed_out():
            return HTMLResponse(
                '<!doctype html><title>Signed out of Relay</title>'
                '<main style="font:16px system-ui;max-width:32rem;margin:15vh auto">'
                '<h1>Signed out of Relay</h1><a href="/auth/login">Sign in again</a></main>',
                headers={"Cache-Control": "no-store"},
            )
