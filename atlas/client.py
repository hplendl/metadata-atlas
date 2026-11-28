"""HTTP client for Portal, ArcGIS Online, and ArcGIS Server. Read-only by default."""

from __future__ import annotations

import os
import time
from getpass import getpass
from typing import Any
from urllib.parse import urljoin

import requests

from atlas.util import strip_secrets


class AtlasClient:
    def __init__(
        self,
        timeout: int = 30,
        verify_ssl: bool = True,
        token: str | None = None,
        api_key: str | None = None,
        user_agent: str = "metadata-atlas/0.1",
    ) -> None:
        self.timeout = timeout
        self.verify_ssl = verify_ssl
        self.token = token
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent

    def close(self) -> None:
        self.session.close()

    def _params(self, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"f": "json"}
        if self.token:
            params["token"] = self.token
        if self.api_key:
            params["token"] = self.api_key
        if extra:
            params.update(extra)
        return params

    def get(self, url: str, params: dict[str, Any] | None = None, *, raw: bool = False) -> Any:
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.session.get(
                    url,
                    params=self._params(params),
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
                if raw:
                    return resp
                if resp.status_code >= 400:
                    return {
                        "_error": True,
                        "status": resp.status_code,
                        "url": strip_secrets(resp.url),
                        "text": (resp.text or "")[:500],
                    }
                ctype = resp.headers.get("content-type", "")
                if "json" in ctype or resp.text.lstrip().startswith(("{", "[")):
                    try:
                        data = resp.json()
                    except ValueError:
                        return {"_error": True, "status": resp.status_code, "url": strip_secrets(resp.url), "text": resp.text[:500]}
                else:
                    return {"_raw": resp.text, "status": resp.status_code, "url": strip_secrets(resp.url)}
                if isinstance(data, dict) and data.get("error"):
                    err = data["error"]
                    return {
                        "_error": True,
                        "status": err.get("code") or resp.status_code,
                        "message": err.get("message") or str(err),
                        "url": strip_secrets(resp.url),
                    }
                return data
            except requests.RequestException as exc:
                last_err = exc
                time.sleep(0.4 * (attempt + 1))
        return {"_error": True, "message": str(last_err), "url": strip_secrets(url)}

    def post(self, url: str, data: dict[str, Any] | None = None, files: dict | None = None) -> Any:
        payload = self._params(data)
        try:
            resp = self.session.post(
                url, data=payload, files=files, timeout=self.timeout, verify=self.verify_ssl
            )
        except requests.RequestException as exc:
            return {"_error": True, "message": str(exc), "url": strip_secrets(url)}
        try:
            body = resp.json()
        except ValueError:
            return {"_error": True, "status": resp.status_code, "text": resp.text[:500], "url": strip_secrets(resp.url)}
        if resp.status_code >= 400 or (isinstance(body, dict) and body.get("error")):
            err = body.get("error") if isinstance(body, dict) else None
            return {
                "_error": True,
                "status": (err or {}).get("code") if err else resp.status_code,
                "message": (err or {}).get("message") if err else body,
                "url": strip_secrets(resp.url),
            }
        return body

    def generate_token(
        self,
        portal_or_server: str,
        username: str,
        password: str,
        referer: str = "http://localhost",
        expiration: int = 60,
    ) -> str:
        """Request a short-lived token. Password is never stored on this object beyond the request."""
        bases = [
            portal_or_server.rstrip("/") + "/sharing/rest/generateToken",
            portal_or_server.rstrip("/") + "/tokens/generateToken",
            portal_or_server.rstrip("/") + "/admin/generateToken",
        ]
        last = None
        for url in bases:
            # generateToken does not use the stored token
            try:
                resp = self.session.post(
                    url,
                    data={
                        "username": username,
                        "password": password,
                        "client": "referer",
                        "referer": referer,
                        "expiration": expiration,
                        "f": "json",
                    },
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
                data = resp.json()
            except (requests.RequestException, ValueError) as exc:
                last = exc
                continue
            if isinstance(data, dict) and data.get("token"):
                self.token = data["token"]
                return self.token
            last = data
        raise RuntimeError(f"Unable to generate token from {portal_or_server}: {last}")


def credentials_from_env(prompt: bool = False) -> dict[str, str | None]:
    creds = {
        "username": os.environ.get("ATLAS_USERNAME"),
        "password": os.environ.get("ATLAS_PASSWORD"),
        "token": os.environ.get("ATLAS_TOKEN"),
        "api_key": os.environ.get("ATLAS_API_KEY"),
    }
    if prompt and not creds["token"] and not creds["api_key"] and not creds["username"]:
        try:
            entered = input("Portal / Server username (blank for anonymous): ").strip()
        except EOFError:
            entered = ""
        if entered:
            creds["username"] = entered
            creds["password"] = getpass("Password: ")
    return creds


def client_for_env(env: dict[str, Any], prompt: bool = False) -> AtlasClient:
    defaults = env.get("defaults") or {}
    creds = credentials_from_env(prompt=prompt and env.get("auth") != "anonymous")
    cli = AtlasClient(
        timeout=int(defaults.get("timeout_seconds") or 30),
        verify_ssl=bool(defaults.get("verify_ssl", True)),
        token=creds["token"],
        api_key=creds["api_key"],
    )
    if env.get("auth") == "anonymous":
        return cli
    if not cli.token and not cli.api_key and creds["username"] and creds["password"]:
        portal = env.get("portal") or (env.get("servers") or [None])[0]
        if portal:
            cli.generate_token(portal, creds["username"], creds["password"])
    return cli


def portal_rest(portal: str) -> str:
    portal = portal.rstrip("/")
    if portal.endswith("/sharing/rest"):
        return portal
    return portal + "/sharing/rest"


def join(base: str, *parts: str) -> str:
    url = base.rstrip("/") + "/"
    for p in parts:
        url = urljoin(url, p.lstrip("/") + ("/" if not p.endswith("/") and not p else ""))
    return url.rstrip("/")
