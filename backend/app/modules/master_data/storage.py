"""Transactional database images by default; optional local filesystem adapter."""

from io import BytesIO
from uuid import uuid4
import warnings
from PIL import Image, UnidentifiedImageError
from sqlalchemy import event
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.shared.errors import BusinessError

Image.MAX_IMAGE_PIXELS = 16_000_000


def validate_image(raw):
    if not raw or len(raw) > get_settings().image_max_bytes:
        raise BusinessError(
            "invalid_image_size", "Image must be between 1 byte and 5 MB", 422
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("format")
                source.verify()
            with Image.open(BytesIO(raw)) as source:
                source.load()
                clean = Image.new(
                    "RGBA" if source.mode == "RGBA" else "RGB", source.size
                )
                clean.paste(source)
                out = BytesIO()
                clean.save(out, format="PNG")
                data = out.getvalue()
                if len(data) > get_settings().image_max_bytes:
                    raise ValueError("size")
                return data, "image/png"
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise BusinessError(
            "invalid_image",
            "Upload a valid PNG, JPEG or WebP image up to 16 megapixels and 5 MB",
            422,
        ) from None


class DatabaseStorage:
    name = "database"

    def put(self, db, data):
        return uuid4().hex, data

    def read(self, row):
        return row.content

    def remove(self, db, row):
        pass  # Bytes remain with the archived image for transaction-safe retention.


class FileStorage:
    name = "filesystem"

    def path(self, key):
        if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
            raise BusinessError("invalid_storage_key", "Invalid image identifier", 422)
        return get_settings().image_storage_path.resolve() / key

    def put(self, db, data):
        key = uuid4().hex
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        db.info.setdefault("new_image_files", []).append(path)
        return key, None

    def read(self, row):
        try:
            return self.path(row.storage_key).read_bytes()
        except FileNotFoundError:
            raise BusinessError(
                "image_missing", "Image content is unavailable", 404
            ) from None

    def remove(self, db, row):
        db.info.setdefault("removed_image_files", []).append(self.path(row.storage_key))


STORES = {store.name: store for store in (DatabaseStorage(), FileStorage())}


@event.listens_for(Session, "after_commit")
def commit_files(session):
    session.info.pop("new_image_files", None)
    for path in session.info.pop("removed_image_files", []):
        path.unlink(missing_ok=True)


@event.listens_for(Session, "after_rollback")
def rollback_files(session):
    for path in session.info.pop("new_image_files", []):
        path.unlink(missing_ok=True)
    session.info.pop("removed_image_files", None)
