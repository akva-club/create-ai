"""Enforce verified social identities before account creation or session establishment."""

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialLogin
from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponseRedirect


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    """Keep one automatic provider signup flow without implicit account linking."""

    def pre_social_login(self, request: HttpRequest, sociallogin: SocialLogin) -> None:
        """Require verified email and reject account linking and ambiguous existing emails."""
        error = None
        if sociallogin.account.provider not in {"google", "apple"}:
            error = "unsupported_provider"
        elif sociallogin.state.get("process") != "login":
            error = "account_linking_disabled"
        elif sociallogin.is_existing and not sociallogin.user.is_active:
            error = "account_inactive"
        elif not any(address.verified for address in sociallogin.email_addresses):
            error = "verified_email_required"
        elif not sociallogin.is_existing and any(
            User.objects.filter(email__iexact=address.email).exists()
            or EmailAddress.objects.filter(email__iexact=address.email).exists()
            for address in sociallogin.email_addresses
            if address.verified
        ):
            error = "account_conflict"
        if error:
            raise ImmediateHttpResponse(
                HttpResponseRedirect(
                    f"{settings.SOCIAL_AUTH.frontend_origin}/auth/callback?error={error}"
                )
            )
