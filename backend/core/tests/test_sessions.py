"""Regression checks for social-only session policy and provider redirect boundaries."""

from dataclasses import replace
from time import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.models import SocialAccount, SocialLogin, SocialToken
from allauth.socialaccount.providers.oauth2.client import OAuth2Client
from django.contrib.auth import authenticate, get_user_model
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings

from backend.core.projects.models import Project
from backend.core.sessions.adapter import SocialAccountAdapter
from backend.core.sessions.configuration import SocialAuthConfiguration
from backend.core.tests.helpers import csrf_client, csrf_headers
from backend.core.uploads.models import Upload

AUTH_CONFIGURATION = SocialAuthConfiguration.from_environment(
    {"GOOGLE_CLIENT_ID": "test-client", "GOOGLE_CLIENT_SECRET": "test-secret"}
)


@override_settings(
    SOCIAL_AUTH=AUTH_CONFIGURATION,
    SOCIALACCOUNT_PROVIDERS=AUTH_CONFIGURATION.provider_settings(),
)
class SessionTests(TestCase):
    def setUp(self) -> None:
        """Use isolated accounts and CSRF-enforcing clients without provider impersonation."""
        self.user = get_user_model().objects.create_user("account", email="owner@example.com")
        self.client = csrf_client()
        self.client.defaults["HTTP_HOST"] = "127.0.0.1:8000"

    def test_anonymous_get_has_public_contract_and_creates_no_records(self) -> None:
        """Expose provider readiness and a CSRF cookie without manufacturing accounts."""
        response = self.client.get("/api/session/")
        self.assertEqual(
            response.json(),
            {
                "authenticated": False,
                "user": None,
                "providers": {"google": True, "apple": False},
                "authOrigin": AUTH_CONFIGURATION.backend_origin,
            },
        )
        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(response["Cache-Control"], "private,no-store")
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(Upload.objects.count(), 0)

    def test_password_authentication_is_disabled_at_endpoint_and_backend(self) -> None:
        """Reject even a valid existing password without restoring the removed flow."""
        self.user.set_password("old-account-password")
        self.user.save(update_fields=["password"])
        self.assertIsNone(authenticate(username="account", password="old-account-password"))
        response = self.client.post(
            "/api/session/",
            {"username": "account", "password": "old-account-password"},
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET, DELETE")
        for path in ("/accounts/login/", "/accounts/signup/", "/_allauth/browser/v1/auth/signup"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(Session.objects.count(), 0)

    def test_https_subdomain_login_shares_cookies_and_rejects_untrusted_origins(self) -> None:
        """Preserve CSRF and cookie protections when provider forms cross trusted subdomains."""
        configuration = replace(
            AUTH_CONFIGURATION,
            backend_origin="https://api.example.com",
            frontend_origin="https://app.example.com",
            cookie_domain="example.com",
        )
        with override_settings(
            SOCIAL_AUTH=configuration,
            ALLOWED_HOSTS=["api.example.com", "app.example.com"],
            CSRF_TRUSTED_ORIGINS=[configuration.backend_origin, configuration.frontend_origin],
            SESSION_COOKIE_DOMAIN=configuration.cookie_domain,
            CSRF_COOKIE_DOMAIN=configuration.cookie_domain,
            SESSION_COOKIE_SECURE=True,
            CSRF_COOKIE_SECURE=True,
        ):
            browser = Client(enforce_csrf_checks=True)
            response = browser.get("/api/session/", HTTP_HOST="app.example.com", secure=True)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.cookies["csrftoken"]["domain"], "example.com")
            self.assertTrue(response.cookies["csrftoken"]["secure"])
            headers = {
                "HTTP_HOST": "api.example.com",
                "HTTP_X_CSRFTOKEN": browser.cookies["csrftoken"].value,
            }
            response = browser.post(
                "/api/session/google/",
                secure=True,
                HTTP_ORIGIN="https://untrusted.example.com",
                **headers,
            )
            self.assertEqual(response.status_code, 403)
            response = browser.post(
                "/api/session/google/",
                secure=True,
                HTTP_ORIGIN=configuration.frontend_origin,
                **headers,
            )
            self.assertEqual(response.status_code, 302)
            query = parse_qs(urlsplit(response["Location"]).query)
            self.assertEqual(
                query["redirect_uri"], ["https://api.example.com/api/session/google/callback/"]
            )
            cookie = response.cookies["sessionid"]
            self.assertEqual(cookie["domain"], "example.com")
            self.assertTrue(cookie["secure"])
            self.assertTrue(cookie["httponly"])
            self.assertEqual(cookie["samesite"], "Lax")

    def test_provider_redirect_uses_code_pkce_state_and_fixed_callback(self) -> None:
        """Validate the real library redirect without making an upstream provider request."""
        response = self.client.post("/api/session/google/", **csrf_headers(self.client))
        self.assertEqual(response.status_code, 302)
        target = urlsplit(response["Location"])
        self.assertEqual(target.netloc, "accounts.google.com")
        query = parse_qs(target.query)
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(
            query["redirect_uri"], ["http://127.0.0.1:8000/api/session/google/callback/"]
        )
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertIn("state", query)
        self.assertNotIn("client_secret", query)
        stored = self.client.session["socialaccount_states"][query["state"][0]][0]
        self.assertEqual(stored["next"], "http://127.0.0.1:5173/auth/callback")
        self.assertTrue(stored["headless"])
        self.assertIn("pkce_code_verifier", stored)

    def test_provider_start_rejects_injected_destinations_and_wrong_origin(self) -> None:
        """Do not let browser input select callbacks, OAuth scopes, or account linking."""
        for data in ({"next": "https://untrusted.example"}, {"process": "connect"}):
            response = self.client.post("/api/session/google/", data, **csrf_headers(self.client))
            self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.client.post(
                "/api/session/google/?scope=other", **csrf_headers(self.client)
            ).status_code,
            400,
        )
        configuration = replace(AUTH_CONFIGURATION, backend_origin="http://localhost:8000")
        with override_settings(SOCIAL_AUTH=configuration):
            response = self.client.post("/api/session/google/", **csrf_headers(self.client))
        self.assertEqual(response.json()["code"], "AUTH_ORIGIN_MISMATCH")
        self.assertEqual(Session.objects.count(), 0)

    def test_providers_require_configuration_csrf_and_explicit_post(self) -> None:
        """Report missing credentials and preserve CSRF on OAuth initiation."""
        self.assertEqual(self.client.get("/api/session/google/").status_code, 405)
        self.assertEqual(self.client.post("/api/session/google/").status_code, 403)
        response = self.client.post(
            "/api/session/google/",
            HTTP_ORIGIN="https://untrusted.example",
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post("/api/session/apple/", **csrf_headers(self.client))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "AUTH_NOT_CONFIGURED")
        self.assertEqual(
            self.client.post("/api/session/password/", **csrf_headers(self.client)).status_code, 404
        )

    def test_forged_and_expired_callbacks_never_create_accounts(self) -> None:
        """Reject missing, foreign, and expired state before exchanging any provider code."""
        response = self.client.get("/api/session/google/callback/?state=forged&code=forged")
        self.assertEqual(response.status_code, 302)
        self.assertIn("error=", response["Location"])
        response = self.client.post("/api/session/google/", **csrf_headers(self.client))
        state = parse_qs(urlsplit(response["Location"]).query)["state"][0]
        session = self.client.session
        session["socialaccount_states"][state][1] = 0
        session.save()
        response = self.client.get(f"/api/session/google/callback/?state={state}&code=forged")
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(state, self.client.session["socialaccount_states"])
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertFalse(self.client.get("/api/session/").json()["authenticated"])

    def test_isolated_provider_exchange_creates_one_passwordless_account_and_rejects_replay(
        self,
    ) -> None:
        """Regress the signup pipeline with a substituted exchange, not a live Google login."""
        claims = {
            "iss": "https://accounts.google.com",
            "aud": "test-client",
            "sub": "stable-google-subject",
            "email": "new-identity@example.com",
            "email_verified": True,
            "given_name": "Identity",
            "exp": int(time()) + 300,
        }
        token = jwt.encode(claims, "isolated-regression-signing-key-only", algorithm="HS256")
        response = self.client.post("/api/session/google/", **csrf_headers(self.client))
        state = parse_qs(urlsplit(response["Location"]).query)["state"][0]
        old_csrf = self.client.cookies["csrftoken"].value
        with patch.object(
            OAuth2Client,
            "get_access_token",
            return_value={"access_token": "isolated-provider-token", "id_token": token},
        ) as exchange:
            response = self.client.get(f"/api/session/google/callback/?state={state}&code=isolated")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response["Location"], "http://127.0.0.1:5173/auth/callback")
            exchange.assert_called_once()
            account = SocialAccount.objects.get(provider="google", uid="stable-google-subject")
            self.assertFalse(account.user.has_usable_password())
            self.assertEqual(SocialToken.objects.count(), 0)
            self.assertNotEqual(self.client.cookies["csrftoken"].value, old_csrf)
            self.assertTrue(self.client.get("/api/session/").json()["authenticated"])
            self.client.get(f"/api/session/google/callback/?state={state}&code=isolated")
            exchange.assert_called_once()
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_cancelled_provider_authorization_creates_no_account(self) -> None:
        """Treat user cancellation as a completed failed handshake without an account write."""
        response = self.client.post("/api/session/google/", **csrf_headers(self.client))
        state = parse_qs(urlsplit(response["Location"]).query)["state"][0]
        response = self.client.get(
            f"/api/session/google/callback/?state={state}&error=access_denied"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("error=cancelled", response["Location"])
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_session_contract_logout_and_inactive_accounts(self) -> None:
        """Restore isolated session fixtures, expose stable IDs, and enforce logout CSRF."""
        self.client.force_login(self.user)
        response = self.client.get("/api/session/")
        self.assertEqual(response.json()["user"]["id"], str(self.user.pk))
        self.assertNotIn("username", response.json())
        self.assertEqual(self.client.delete("/api/session/").status_code, 403)
        response = self.client.delete("/api/session/", **csrf_headers(self.client))
        self.assertFalse(response.json()["authenticated"])
        self.assertEqual(Session.objects.count(), 0)
        self.client.force_login(self.user)
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertFalse(self.client.get("/api/session/").json()["authenticated"])


class SocialIdentityPolicyTests(TestCase):
    def setUp(self) -> None:
        """Construct an isolated provider identity at the already-verified library boundary."""
        self.request = RequestFactory().get("/api/session/google/callback/")
        self.adapter = SocialAccountAdapter()
        self.identity = SocialLogin(
            user=get_user_model()(email="identity@example.com"),
            account=SocialAccount(provider="google", uid="provider-subject"),
            email_addresses=[
                EmailAddress(email="identity@example.com", verified=True, primary=True)
            ],
        )
        self.identity.state = {"process": "login"}

    def test_verified_identity_can_proceed_without_changing_persistence(self) -> None:
        """Allow the upstream-verified identity while leaving saving to the OAuth pipeline."""
        self.adapter.pre_social_login(self.request, self.identity)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_unverified_email_and_provider_linking_are_rejected(self) -> None:
        """Prevent account creation without a verified provider email or through linking."""
        self.identity.email_addresses[0].verified = False
        with self.assertRaises(ImmediateHttpResponse) as raised:
            self.adapter.pre_social_login(self.request, self.identity)
        self.assertIn("verified_email_required", raised.exception.response["Location"])
        self.identity.email_addresses[0].verified = True
        self.identity.state["process"] = "connect"
        with self.assertRaises(ImmediateHttpResponse) as raised:
            self.adapter.pre_social_login(self.request, self.identity)
        self.assertIn("account_linking_disabled", raised.exception.response["Location"])

    def test_matching_email_never_links_to_an_existing_account(self) -> None:
        """Preserve existing ownership when a new provider reports an already-used email."""
        owner = get_user_model().objects.create_user("existing", email="IDENTITY@example.com")
        with self.assertRaises(ImmediateHttpResponse) as raised:
            self.adapter.pre_social_login(self.request, self.identity)
        self.assertIn("account_conflict", raised.exception.response["Location"])
        self.assertFalse(SocialAccount.objects.filter(user=owner).exists())

    def test_existing_provider_subject_retains_original_ownership(self) -> None:
        """Use the provider subject rather than email to identify an existing account."""
        owner = get_user_model().objects.create_user("original", email="original@example.com")
        account = SocialAccount.objects.create(
            user=owner, provider="google", uid="provider-subject"
        )
        self.identity.account = account
        self.identity.user = owner
        self.adapter.pre_social_login(self.request, self.identity)
        self.assertEqual(self.identity.user.pk, owner.pk)


class AppleCallbackTests(TestCase):
    def test_cross_site_post_preserves_main_session_until_state_checked(self) -> None:
        """Regress Apple's POST bridge with cancellation, without claiming a live Apple login."""
        configuration = replace(
            AUTH_CONFIGURATION,
            backend_origin="https://signin.example.com",
            frontend_origin="https://signin.example.com",
            apple_client_id="test.apple.service",
            apple_team_id="test-team",
            apple_key_id="test-key",
            apple_private_key="isolated-key-not-used-for-cancelled-exchange",
        )
        with override_settings(
            SOCIAL_AUTH=configuration,
            SOCIALACCOUNT_PROVIDERS=configuration.provider_settings(),
            ALLOWED_HOSTS=["signin.example.com"],
            CSRF_TRUSTED_ORIGINS=["https://signin.example.com"],
            SESSION_COOKIE_SECURE=True,
            CSRF_COOKIE_SECURE=True,
        ):
            browser = Client(
                enforce_csrf_checks=True,
                HTTP_HOST="signin.example.com",
                HTTP_ORIGIN="https://signin.example.com",
            )
            browser.get("/api/session/", secure=True)
            response = browser.post("/api/session/apple/", secure=True, **csrf_headers(browser))
            self.assertEqual(response.status_code, 302)
            target = urlsplit(response["Location"])
            self.assertEqual(target.hostname, "appleid.apple.com")
            query = parse_qs(target.query)
            self.assertEqual(query["response_mode"], ["form_post"])
            self.assertEqual(
                query["redirect_uri"], ["https://signin.example.com/api/session/apple/callback/"]
            )
            state = query["state"][0]
            cross_site = type(browser)(enforce_csrf_checks=True, HTTP_HOST="signin.example.com")
            response = cross_site.post(
                "/api/session/apple/callback/",
                {"state": state, "error": "access_denied"},
                secure=True,
            )
            self.assertEqual(response.status_code, 302)
            self.assertNotIn("sessionid", response.cookies)
            browser.cookies.update(response.cookies)
            response = browser.get(response["Location"], secure=True)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/auth/callback?error=", response["Location"])
            self.assertEqual(get_user_model().objects.count(), 0)


class SocialAuthConfigurationTests(SimpleTestCase):
    def test_https_subdomains_require_an_explicit_shared_cookie_domain(self) -> None:
        """Share cookies only across explicitly configured HTTPS hosts within one domain."""
        environment = {
            "AUTH_BACKEND_ORIGIN": "https://api.example.com",
            "AUTH_FRONTEND_ORIGIN": "https://app.example.com",
            "AUTH_COOKIE_DOMAIN": "example.com",
        }
        configuration = SocialAuthConfiguration.from_environment(environment)
        self.assertEqual(configuration.cookie_domain, "example.com")
        for overrides in (
            {"AUTH_COOKIE_DOMAIN": ""},
            {"AUTH_COOKIE_DOMAIN": "com"},
            {"AUTH_COOKIE_DOMAIN": ".example.com"},
            {"AUTH_COOKIE_DOMAIN": "other.example.com"},
            {"AUTH_COOKIE_DOMAIN": "example.com; Secure"},
            {"AUTH_FRONTEND_ORIGIN": "https://notexample.com"},
            {"AUTH_FRONTEND_ORIGIN": "http://127.0.0.1:5173"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ImproperlyConfigured):
                SocialAuthConfiguration.from_environment(environment | overrides)
        self.assertIsNone(SocialAuthConfiguration.from_environment({}).cookie_domain)

    def test_origin_and_provider_configuration_are_explicit(self) -> None:
        """Reject unsafe deployment origins and keep partial providers unavailable."""
        for environment in (
            {"AUTH_BACKEND_ORIGIN": "http://public.example.com"},
            {"AUTH_BACKEND_ORIGIN": "https://public.example.com/path"},
            {"AUTH_FRONTEND_ORIGIN": "http://localhost:5173"},
        ):
            with self.subTest(environment=environment), self.assertRaises(ImproperlyConfigured):
                SocialAuthConfiguration.from_environment(environment)
        partial = SocialAuthConfiguration.from_environment({"GOOGLE_CLIENT_ID": "partial"})
        self.assertEqual(partial.configured_providers(), {"google": False, "apple": False})
        self.assertFalse(AUTH_CONFIGURATION.configured_providers()["apple"])
