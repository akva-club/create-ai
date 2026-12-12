import io
import wave

from django.test import Client

from backend.core.common.types import Actor
from backend.core.creators.contracts import BudgetEdit


def wav_bytes(frames: int = 800, *, sample_width: int = 2) -> bytes:
    """Wav bytes."""
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(sample_width)
        audio.setframerate(8000)
        audio.writeframes(b"\0" * (frames * sample_width))
    return stream.getvalue()


def csrf_client(user: Actor = None) -> Client:
    """Csrf client."""
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    if user is not None:
        client.force_login(user)
    client.get("/api/session/")
    return client


def csrf_headers(client: Client) -> dict[str, str]:
    """Csrf headers."""
    return {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}


def budget_proposal(version: str) -> BudgetEdit:
    """Create an exact split of the fixture's nine spendable euros."""
    return BudgetEdit.model_validate(
        {
            "version": version,
            "budgetMinor": 1001,
            "reserveBps": 1000,
            "plan": {
                "creators": 50,
                "production": 20,
                "ads": 20,
                "promo": 10,
                "soundBps": None,
                "streamBps": 50,
                "adCpmMinor": 400,
                "expenses": [
                    {
                        "title": "Editing",
                        "day": 3,
                        "amountMinor": 125,
                        "category": "production",
                        "status": "Paid",
                    },
                ],
            },
            "packages": [],
        }
    )
