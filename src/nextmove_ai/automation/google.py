"""Fixed-endpoint Google OAuth and Workspace API client."""

import base64
import os
import secrets
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

_SCOPES = {
    "gmail": "https://www.googleapis.com/auth/gmail.readonly",
    "calendar": "https://www.googleapis.com/auth/calendar.app.created",
}
_APIS = {
    "gmail": ("https://gmail.googleapis.com", "/gmail/v1/users/me/"),
    "calendar": ("https://www.googleapis.com", "/calendar/v3/calendars"),
}
_TOKEN = "https://oauth2.googleapis.com/token"
_REVOKE = "https://oauth2.googleapis.com/revoke"
_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"


class ProviderError(Exception):
    def __init__(
        self, code: str, *, retryable: bool = False, retry_after: int = 0
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass(frozen=True)
class OAuthClient:
    kind: str
    client_id: str
    secret: str = field(repr=False)

    @classmethod
    def from_environment(cls, kind: str):
        if kind not in _SCOPES:
            raise ProviderError("unsupported_integration")
        prefix = f"NEXTMOVE_GOOGLE_{kind.upper()}"
        client_id = os.getenv(f"{prefix}_CLIENT_ID", "").strip()
        secret = os.getenv(f"{prefix}_CLIENT_SECRET", "").strip()
        other = "CALENDAR" if kind == "gmail" else "GMAIL"
        if not client_id or not secret:
            raise ProviderError("oauth_client_unconfigured")
        if client_id == os.getenv(f"NEXTMOVE_GOOGLE_{other}_CLIENT_ID", "").strip():
            raise ProviderError("oauth_clients_must_be_distinct")
        return cls(kind, client_id, secret)


def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        raise ProviderError("invalid_google_response") from None
    if not isinstance(data, dict):
        raise ProviderError("invalid_google_response")
    return data


class Google:
    def __init__(self, http: httpx.Client, config: OAuthClient):
        self.http = http
        self.config = config

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            return self.http.request(method, url, follow_redirects=False, **kwargs)
        except httpx.RequestError:
            raise ProviderError("google_unavailable", retryable=True) from None

    @staticmethod
    def _check(response: httpx.Response) -> None:
        if response.is_success:
            return
        if response.status_code == 401:
            raise ProviderError("credential_revoked")
        retry = response.headers.get("Retry-After", "")[:7]
        raise ProviderError(
            f"google_http_{response.status_code}",
            retryable=response.status_code in {408, 429, 500, 502, 503, 504},
            retry_after=int(retry) if retry.isdecimal() else 0,
        )

    def authorization_url(self, redirect: str, state: str, verifier: str) -> str:
        challenge = (
            base64.urlsafe_b64encode(sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": self.config.client_id,
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": f"openid {_SCOPES[self.config.kind]}",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "access_type": "offline",
                "prompt": "consent select_account",
            }
        )

    def _token(self, **grant) -> dict:
        response = self._request(
            "POST",
            _TOKEN,
            data={
                "client_id": self.config.client_id,
                "client_secret": self.config.secret,
                **grant,
            },
        )
        if (
            response.status_code == 400
            and _json(response).get("error") == "invalid_grant"
        ):
            raise ProviderError("credential_revoked")
        self._check(response)
        token = _json(response)
        access = token.get("access_token")
        if (
            not isinstance(access, str)
            or not access
            or not isinstance(token.get("token_type"), str)
            or token["token_type"].lower() != "bearer"
        ):
            raise ProviderError("invalid_google_token")
        scope = token.get("scope")
        if scope is not None and (
            not isinstance(scope, str)
            or set(scope.split()) != {"openid", _SCOPES[self.config.kind]}
        ):
            raise ProviderError("unexpected_oauth_scope")
        return token

    def exchange(self, code: str, redirect: str, verifier: str) -> dict:
        token = self._token(
            grant_type="authorization_code",
            code=code,
            redirect_uri=redirect,
            code_verifier=verifier,
        )
        if (
            not isinstance(token.get("refresh_token"), str)
            or not token["refresh_token"]
            or not token.get("scope")
        ):
            raise ProviderError("offline_consent_required")
        return token

    def refresh(self, refresh_token: str) -> dict:
        return self._token(grant_type="refresh_token", refresh_token=refresh_token)

    def revoke(self, refresh_token: str) -> None:
        response = self._request("POST", _REVOKE, data={"token": refresh_token})
        if (
            response.status_code == 400
            and _json(response).get("error") == "invalid_token"
        ):
            return
        self._check(response)

    def call(
        self, token: str, path: str, *, method: str = "GET", params=None, body=None
    ) -> dict:
        base, prefix = _APIS[self.config.kind]
        if not path.startswith(prefix) or (
            self.config.kind == "gmail" and method != "GET"
        ):
            raise ProviderError("google_operation_disallowed")
        response = self._request(
            method,
            base + path,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            json=body,
        )
        self._check(response)
        return _json(response)

    def subject(self, token: str) -> str:
        response = self._request(
            "GET", _USERINFO, headers={"Authorization": f"Bearer {token}"}
        )
        self._check(response)
        subject = _json(response).get("sub")
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ProviderError("invalid_google_identity")
        return subject


def desktop_grant(google: Google, display_url, *, timeout: int = 180) -> dict:
    """Run a one-use loopback callback without logging authorization codes."""
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    result: dict[str, str] = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            parameters = parse_qs(parts.query)
            codes = parameters.get("code", [])
            states = parameters.get("state", [])
            valid = (
                self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and parts.path == "/oauth/callback"
                and len(states) == 1
                and compare_digest(states[0].encode(), state.encode())
            )
            if valid:
                if len(codes) == 1 and "error" not in parameters:
                    result["code"] = codes[0]
                else:
                    result["error"] = "oauth_consent_denied"
            body = b"Return to NextWork in Terminal." if valid else b"Invalid callback."
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    class Loopback(HTTPServer):
        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(2)
            return connection, address

    with Loopback(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/oauth/callback"
        server.timeout = 0.5
        display_url(google.authorization_url(redirect, state, verifier))
        deadline = monotonic() + timeout
        while not result and monotonic() < deadline:
            server.handle_request()
        if not result.get("code"):
            raise ProviderError(result.get("error", "oauth_callback_timeout"))
    return google.exchange(result["code"], redirect, verifier)
