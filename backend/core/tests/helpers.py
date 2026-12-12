import io
import wave

from django.test import Client

from backend.core.common.types import Actor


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
