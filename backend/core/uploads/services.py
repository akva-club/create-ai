"""Bounded local audio storage. Client extensions, MIME and declared sizes are not proof."""

import math
import os
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn
from uuid import uuid4

from django.core.files.uploadedfile import UploadedFile
from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.db import DatabaseError
from django.http import HttpRequest
from mutagen import MutagenError
from mutagen.mp3 import MP3
from mutagen.wave import WAVE

from backend.core.common.types import Actor, Identifier
from backend.core.common.validation import identifier
from backend.core.errors import DomainError
from backend.core.sessions.services import authenticated
from backend.core.uploads.contracts import AudioInput
from backend.core.uploads.models import Upload

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
CONTENT_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg"}


class AudioSizeLimitHandler(FileUploadHandler):
    """Stop multipart parsing once actual bytes exceed the limit, including disk uploads."""

    def __init__(self, request: HttpRequest) -> None:
        """Initialize the object with explicit dependencies and validated state."""
        super().__init__(request)
        self.received = 0
        self.file_count = 0

    def new_file(self, *args: object, **kwargs: object) -> None:
        """Reject unexpected multipart file fields before accepting their content."""
        super().new_file(*args, **kwargs)
        self.file_count += 1
        if self.field_name != "file" or self.file_count > 1:
            self.request.audio_upload_error = "Expected exactly one file field."
            raise StopUpload(connection_reset=False)

    def receive_data_chunk(self, raw_data: bytes, start: int) -> bytes:
        """Count actual upload bytes and reject content above the configured limit."""
        self.received += len(raw_data)
        if self.received > MAX_UPLOAD_BYTES:
            self.request.audio_upload_error = "The maximum audio file size is 20 MiB."
            raise StopUpload(connection_reset=False)
        return raw_data

    def file_complete(self, file_size: int) -> UploadedFile | None:
        """Leave file materialization to the next Django upload handler."""
        return None


def invalid(message: str = "A valid WAV or MP3 with a positive duration is required.") -> NoReturn:
    """Invalid."""
    raise DomainError("VALIDATION_ERROR", message)


def original_filename(value: str) -> str:
    """Normalize the submitted basename while rejecting invalid names."""
    if not isinstance(value, str):
        invalid("Invalid filename.")
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(
        character for character in name if ord(character) >= 32 and ord(character) != 127
    )
    if not name or name in {".", ".."} or len(name) > 255:
        invalid("Invalid filename.")
    return name


def _wav_info(path: Path, size: int) -> dict[str, str]:
    """Reject truncated RIFF/data chunks instead of trusting a positive header duration."""
    metadata = {}
    with path.open("rb") as stream:
        header = stream.read(12)
        if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE":
            invalid()
        end = int.from_bytes(header[4:8], "little") + 8
        if not 12 <= end <= size:
            invalid()
        offset, audio_bytes, block_align = 12, 0, 0
        while offset + 8 <= end:
            stream.seek(offset)
            kind, length = struct.unpack("<4sI", stream.read(8))
            body_start, body_end = offset + 8, offset + 8 + length
            if body_end > end:
                invalid("The audio file is truncated or corrupted.")
            if kind == b"fmt ":
                if length < 16:
                    invalid()
                data = stream.read(16)
                block_align = int.from_bytes(data[12:14], "little")
            elif kind == b"data":
                audio_bytes += length
            elif kind == b"LIST" and length >= 4 and stream.read(4) == b"INFO":
                position = body_start + 4
                names = {b"INAM": "title", b"IART": "artist", b"IGNR": "genre"}
                while position + 8 <= body_end:
                    stream.seek(position)
                    tag, tag_size = struct.unpack("<4sI", stream.read(8))
                    if position + 8 + tag_size > body_end:
                        invalid("Corrupted WAV metadata.")
                    if tag in names:
                        value = stream.read(tag_size).rstrip(b"\0").decode("utf-8").strip()
                        if value:
                            metadata[names[tag]] = value
                    position += 8 + tag_size + (tag_size & 1)
            offset = body_end + (length & 1)
        if not block_align or not audio_bytes or audio_bytes % block_align:
            invalid()
    return metadata


@dataclass(frozen=True)
class AudioMetadata:
    extension: str
    duration: float
    tags: dict[str, str]


def inspect_audio(path: Path, size: int) -> AudioMetadata:
    """Inspect actual WAV or MP3 content and reject invalid duration or corruption."""
    try:
        with path.open("rb") as stream:
            header = stream.read(12)
        if header[:4] == b"RIFF" and header[8:12] == b"WAVE":
            tags = _wav_info(path, size)
            audio, extension = WAVE(path), ".wav"
        else:
            tags = {}
            audio, extension = MP3(path), ".mp3"
            if audio.info.layer != 3:
                invalid()
        duration = float(audio.info.length)
        if not math.isfinite(duration) or duration <= 0:
            invalid()
        if audio.tags:
            for frame_name, name in [("TIT2", "title"), ("TPE1", "artist"), ("TCON", "genre")]:
                frames = audio.tags.getall(frame_name)
                values = [str(value).strip() for frame in frames for value in frame.text]
                value = "; ".join(value for value in values if value)
                if value:
                    tags[name] = value
        return AudioMetadata(extension, duration, tags)
    except (MutagenError, ValueError, EOFError, struct.error):
        invalid()


class AudioStorage:
    """Store and retrieve bounded audio files within an explicitly configured root."""

    def __init__(self, root: Path) -> None:
        """Resolve the storage root without creating directories or opening files."""
        self.root = root.resolve()

    def store(self, user: Actor, uploaded_file: AudioInput) -> Upload:
        """Validate owned audio and persist it, removing partial files after a storage failure."""
        authenticated(user)
        filename = original_filename(uploaded_file.name)
        if uploaded_file.size is not None and uploaded_file.size > MAX_UPLOAD_BYTES:
            invalid("The maximum audio file size is 20 MiB.")
        root = self.root
        tracks = root / "tracks"
        temporary_path = None
        final_path = None
        try:
            tracks.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=tracks, prefix=".pending-", suffix=".tmp", delete=False
            ) as stream:
                temporary_path = Path(stream.name)
                size = 0
                for chunk in uploaded_file.chunks(chunk_size=64 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        invalid("The maximum audio file size is 20 MiB.")
                    stream.write(chunk)
            if not size:
                invalid()
            metadata = inspect_audio(temporary_path, size)
            upload_id = uuid4()
            relative = Path("tracks") / f"{upload_id}{metadata.extension}"
            final_path = root / relative
            os.replace(temporary_path, final_path)
            temporary_path = None
            result = Upload.objects.create(
                id=upload_id,
                owner=user,
                file_path=relative.as_posix(),
                filename=filename,
                duration=metadata.duration,
                tags=metadata.tags,
            )
            final_path = None
            return result
        except (DatabaseError, OSError) as error:
            raise DomainError("STORAGE_ERROR", "The audio file could not be stored.") from error
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            if final_path is not None:
                final_path.unlink(missing_ok=True)

    def resource(self, user: Actor, upload_id: Identifier) -> tuple[Upload, Path, str]:
        """Resolve an owned audio record to an existing path contained within this storage root."""
        authenticated(user)
        upload = Upload.objects.filter(pk=identifier(upload_id), owner=user).first()
        if upload is None:
            raise DomainError("NOT_FOUND", "The audio file is unavailable.")
        root = self.root
        path = (root / upload.file_path).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.suffix not in CONTENT_TYPES:
            raise DomainError("NOT_FOUND", "The audio file is unavailable.")
        return upload, path, CONTENT_TYPES[path.suffix]
