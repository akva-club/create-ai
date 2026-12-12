"""Check a running application with real HTTP, cookie, CSRF, and database requests."""

import argparse
import os
from http.cookiejar import MozillaCookieJar

from scripts.http_client import HttpClient


def main() -> None:
    """Check real public requests and optionally a previously established OAuth session."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    client = HttpClient(args.base_url)
    health = client.request("/api/health/")
    if health.status != 200 or health.body != {"status": "OK", "database": "CONNECTED"}:
        raise SystemExit("The running API database health check failed.")
    session = client.request("/api/session/")
    if session.status != 200 or session.body["authenticated"] is not False:
        raise SystemExit("A new HTTP client must start without an authenticated session.")
    denied = client.request(
        "/api/graphql/", method="POST", payload={"query": "{ projects { id } }"}
    )
    if denied.body.get("errors", [{}])[0].get("extensions", {}).get("code") != "AUTH_REQUIRED":
        raise SystemExit("Anonymous project access was not rejected.")
    csrf = client.request(
        "/api/graphql/", method="POST", payload={"query": "{ health }"}, csrf=False
    )
    if csrf.status != 403 or csrf.body.get("code") != "CSRF_FAILED":
        raise SystemExit("The running API did not enforce CSRF.")
    gql = client.request("/api/graphql/", method="POST", payload={"query": "{ health }"})
    if gql.body != {"data": {"health": "OK"}}:
        raise SystemExit("The live GraphQL health check failed.")
    intake = client.request("/api/intake/", method="POST", payload={"messages": []})
    if intake.status != 400 or intake.body.get("code") != "VALIDATION_ERROR":
        raise SystemExit("Guest analysis must reach input validation without requiring sign-in.")
    intake_csrf = client.request(
        "/api/intake/", method="POST", payload={"messages": []}, csrf=False
    )
    if intake_csrf.status != 403 or intake_csrf.body.get("code") != "CSRF_FAILED":
        raise SystemExit("Guest analysis must enforce CSRF.")
    print(
        "Live HTTP checks passed: database, session, CSRF, GraphQL, access control, "
        "and guest analysis validation without inference."
    )
    removed = client.request(
        "/api/session/", method="POST", payload={"username": "rejected", "password": "rejected"}
    )
    if removed.status != 405:
        raise SystemExit("The removed password login endpoint must reject requests.")
    print(f"Provider configuration: {session.body['providers']}")
    cookie_file = os.environ.get("CHECK_COOKIE_FILE")
    if not cookie_file:
        print("OAuth account checks not run: configure providers and CHECK_COOKIE_FILE.")
        return
    cookies = MozillaCookieJar(cookie_file)
    cookies.load(ignore_discard=True)
    client = HttpClient(args.base_url, cookies=cookies)
    account = client.request("/api/session/")
    if account.status != 200 or account.body.get("authenticated") is not True:
        raise SystemExit("The supplied OAuth session is not authenticated against the running API.")
    projects = client.request(
        "/api/graphql/", method="POST", payload={"query": "{ projects { id } }"}
    )
    if projects.status != 200 or "errors" in projects.body:
        raise SystemExit("The authenticated project query failed.")
    logout = client.request("/api/session/", method="DELETE")
    if logout.status != 200 or logout.body.get("authenticated") is not False:
        raise SystemExit("The live logout check failed.")
    print("Live account checks passed: existing OAuth session, project access, and logout.")


if __name__ == "__main__":
    main()
