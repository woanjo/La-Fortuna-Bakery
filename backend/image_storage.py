import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4

from PIL import Image, ImageOps
from sqlalchemy import delete, select, update

from extensions import db
from models import StoredImage


MAX_IMAGE_BYTES = 5 * 1024 * 1024
PROFILE_BYTES = 100_000
PRODUCT_BYTES = 250_000
IMAGE_FORMATS = {
    "image/jpeg": "JPEG", "image/jpg": "JPEG", "image/pjpeg": "JPEG",
    "image/png": "PNG", "image/x-png": "PNG", "image/webp": "WEBP",
}
DECODERS = ["JPEG", "PNG", "WEBP"]
PROFILE_REFERENCE = re.compile(r"db-image:([0-9a-f]{32})")
PRODUCT_PATH = "/api/products/images/"
PRODUCT_REFERENCE = re.compile(re.escape(PRODUCT_PATH) + r"([0-9a-f]{32})")
UPLOAD_LIFETIME = timedelta(hours=1)


class ImageEncodingError(Exception):
    pass


def validate_image(file, *, product=False):
    content = file.stream.read(MAX_IMAGE_BYTES + 1)
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Select an image no larger than 5 MB.")
    mime = file.mimetype
    expected = IMAGE_FORMATS.get(mime)
    if not expected and mime not in {"", "application/octet-stream"}:
        raise ValueError("Select a JPG, PNG or WebP image.")
    try:
        with Image.open(BytesIO(content), formats=DECODERS) as source:
            if expected and source.format != expected:
                raise ValueError("The file contents do not match its declared image type.")
            if source.width * source.height > 12_000_000:
                raise ValueError("Select an image up to 12 megapixels.")
            if getattr(source, "n_frames", 1) != 1:
                raise ValueError("Select a still image instead of an animated image.")
            source.verify()
        with Image.open(BytesIO(content), formats=DECODERS) as source:
            source.load()
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((1200, 1200) if product else (512, 512))
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            # Copy pixels only, dropping metadata and trailing bytes.
            image = Image.new(mode, oriented.size)
            image.paste(oriented.convert(mode))
    except Image.DecompressionBombError:
        raise ValueError("Select an image up to 12 megapixels.") from None
    except (OSError, EOFError, SyntaxError):
        raise ValueError("The image could not be read. Export it as JPG, PNG or WebP and try again.") from None

    try:
        limit = PRODUCT_BYTES if product else PROFILE_BYTES
        while True:
            for quality in (82, 68, 54):
                output = BytesIO()
                image.save(output, format="WEBP", quality=quality, alpha_quality=80)
                if output.tell() < limit:
                    return output.getvalue()
            image.thumbnail(tuple(max(1, size * 3 // 4) for size in image.size))
    except (OSError, ValueError, KeyError):
        raise ImageEncodingError from None


def store_image(content, *, kind, owner_id, pending):
    now = datetime.now(timezone.utc)
    if pending:
        db.session.execute(delete(StoredImage).where(
            StoredImage.owner_id == owner_id, StoredImage.pending.is_(True),
            StoredImage.created_at <= now - UPLOAD_LIFETIME,
        ))
    image_id = uuid4().hex
    db.session.add(StoredImage(
        id=image_id, kind=kind, owner_id=owner_id, pending=pending,
        content=content, created_at=now,
    ))
    return image_id


def claim_image(image_id, *, kind, owner_id, product_id=None):
    result = db.session.execute(update(StoredImage).where(
        StoredImage.id == image_id, StoredImage.kind == kind,
        StoredImage.owner_id == owner_id, StoredImage.pending.is_(True),
        StoredImage.created_at > datetime.now(timezone.utc) - UPLOAD_LIFETIME,
    ).values(
        pending=False, owner_id=None if product_id is not None else owner_id,
        product_id=product_id,
    ))
    if result.rowcount != 1:
        raise ValueError("Image upload is unavailable or expired. Select the image again.")


def replace_profile_reference(user, reference):
    old = PROFILE_REFERENCE.fullmatch(user.profile_image_url or "")
    if old and user.profile_image_url != reference:
        db.session.execute(delete(StoredImage).where(
            StoredImage.id == old[1], StoredImage.owner_id == user.id,
            StoredImage.kind == "profile", StoredImage.pending.is_(False),
        ))
    user.profile_image_url = reference


def replace_product_reference(product, reference, owner_id):
    if product.image_url == reference:
        return
    db.session.execute(delete(StoredImage).where(StoredImage.product_id == product.id))
    if reference and (match := PRODUCT_REFERENCE.fullmatch(reference)):
        claim_image(match[1], kind="product", owner_id=owner_id, product_id=product.id)
    product.image_url = reference


def read_image(image_id, *, kind, owner_id=None):
    return db.session.scalar(select(StoredImage.content).where(
        StoredImage.id == image_id, StoredImage.kind == kind,
        StoredImage.pending.is_(False), StoredImage.owner_id == owner_id,
    ))
