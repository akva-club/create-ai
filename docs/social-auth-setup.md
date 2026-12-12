# Configure Google authentication

## Server configuration

Use the private `.env` file. Never commit credentials or paste them into chat.
The runtime accepts provider settings from the environment, not database SocialApp
records. Missing configuration leaves Google authentication explicitly unavailable
with HTTP 503; it never enables a password or local authentication substitute.

```dotenv
AUTH_BACKEND_ORIGIN=http://127.0.0.1:8000
AUTH_FRONTEND_ORIGIN=http://127.0.0.1:5173
AUTH_COOKIE_DOMAIN=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
```

Keep `AUTH_COOKIE_DOMAIN` empty for one hostname. For separate public HTTPS
subdomains, configure their shared, operator-owned parent domain explicitly:

```dotenv
AUTH_BACKEND_ORIGIN=https://api.example.com
AUTH_FRONTEND_ORIGIN=https://app.example.com
AUTH_COOKIE_DOMAIN=example.com
DJANGO_COOKIE_SECURE=1
DJANGO_TRUST_PROXY=1
```

All subdomains of a shared cookie domain must be trusted. Session cookies remain
HttpOnly and SameSite=Lax; only the configured frontend and backend origins are
trusted for CSRF. API calls stay under the frontend's `/api/` proxy, while provider
form navigation and callbacks use the canonical backend origin. No CORS flow is
needed. See [Django cookie settings](https://docs.djangoproject.com/en/5.2/ref/settings/#session-cookie-domain).

After editing configuration:

```bash
docker compose up -d --wait web
curl --fail-with-body http://127.0.0.1:8000/api/session/
```

The session response reports readiness in `providers`. Never infer valid credentials
or successful provider connectivity merely from readiness.

## Google

1. Create a Google Cloud OAuth application and configure its consent screen.
2. Create an OAuth client of type **Web application**. For local Google testing,
   register `http://127.0.0.1:8000/api/session/google/callback/` as an authorized
   redirect URI. For HTTPS deployments, replace the origin with
   `AUTH_BACKEND_ORIGIN` and keep `/api/session/google/callback/` unchanged.
3. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`.
4. If the Google consent application is in testing, explicitly allow the accounts
   that will perform real sign-ins. Production consent and verification requirements
   are managed in Google Cloud, not bypassed in the application.

The server uses the authorization-code flow with PKCE and session-bound state.
Google's token exchange is server-to-server over TLS. Only verified provider email
addresses are accepted. There is no browser ID-token login endpoint.

## Account and session policy

Google is the only application authentication and registration method. The first
successful provider identity creates a Django user with an unusable password and
an identity keyed by provider and provider subject. Returning identities restore
that account. Local credential authentication is disabled in the backend itself,
and no password signup, password reset, token login, or provider-linking route is
published. Existing password sessions are invalidated by the backend change.

Provider access and refresh tokens are not stored. Provider identities, verified
email addresses, and Django sessions are persisted in the existing PostgreSQL
service using django-allauth migrations. Existing user and project records remain.
A matching email never grants access to an existing account or links identities.
Accounts without a Google identity require a separately reviewed ownership
migration before they can sign in. Existing identities and their owned data are
preserved without automatically linking accounts or transferring ownership.
Gunicorn access logs include the URL path without query strings or referrers so
authorization codes and callback state are not written into request access logs.

The frontend implementation is specified in
[frontend-social-auth.md](frontend-social-auth.md). The UI uses the canonical
server origin from the session response and enables Google only when configured.

## Real verification

Run public HTTP checks with:

```bash
docker compose exec -T web python -m scripts.check_live
```

For authenticated read/logout checks, first complete a real browser OAuth login.
Export the application's cookies into a private Netscape-format cookie file,
including sessionid and csrftoken. Then use the host verification script:

```bash
CHECK_COOKIE_FILE=/private/path/account-cookies.txt uv run python -m scripts.check_live
```

The check reads projects and logs out that supplied session. It does not create
accounts or run inference. Delete the exported cookie file after use. This check
does not substitute for exercising real provider authorization and callback handling.

Provider setup reference: [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect).
