import re
import unicodedata
from urllib.parse import urlsplit


MAX_MESSAGE_LENGTH = 500


def validate_message(message):
    if not isinstance(message, str):
        raise ValueError("Message must be text.")

    if len(message) > MAX_MESSAGE_LENGTH:
        raise ValueError(
            "Maximum message length is 500 characters."
        )

    message = unicodedata.normalize("NFKC", message)

    if any(
        unicodedata.category(character).startswith("C")
        and character not in "\t\r\n"
        for character in message
    ):
        raise ValueError(
            "Message contains unsupported characters."
        )

    message = " ".join(message.split())

    if not message:
        raise ValueError("Please enter a message.")

    if len(message) > MAX_MESSAGE_LENGTH:
        raise ValueError(
            "Maximum message length is 500 characters."
        )

    return message


PUBLIC_REQUESTS = {
    "recommend bread": "Select bakery products.",
    "recommend something soft and sweet":
        "Select products with soft and sweet characteristics.",
    "recommend something with mung bean filling":
        "Select products containing mung bean filling.",
    "show me your pastries":
        "Select pastry products.",
    "show me special ensaymada":
        "Select Special Ensaymada.",
    "show me hopia mongo":
        "Select Hopia Mongo.",
    "show me special masi":
        "Select Special Masi.",
}


PUBLIC_REQUEST_VARIANTS = (
    (r"(?:recommend|suggest) (?:a |some |any )?(?:bread|breads|bread options)(?: for me)?", "recommend bread"),
    (r"(?:recommend|suggest) (?:something|a bread|bread) (?:that is )?soft and sweet",
     "recommend something soft and sweet"),
    (r"(?:recommend|suggest) (?:something|a bread|bread) with (?:a )?mung bean filling",
     "recommend something with mung bean filling"),
    (r"show me (?:the )?hopia (?:mongo|munggo|monggo)", "show me hopia mongo"),
)


def canonical_public_prompt(message):
    normalized = validate_message(message).casefold().rstrip(" ?!.")
    normalized = re.sub(r"^(?:(?:can|could|would) you |please )", "", normalized)
    normalized = re.sub(r",? please$", "", normalized)
    if normalized in PUBLIC_REQUESTS:
        return normalized
    for pattern, canonical in PUBLIC_REQUEST_VARIANTS:
        if re.fullmatch(pattern, normalized):
            return canonical
    return None


def build_public_request(message):
    canonical = canonical_public_prompt(message)
    if canonical is not None:
        return PUBLIC_REQUESTS[canonical]
    return validate_message(message)


# Default frontend origins for local development.
LOCAL_FRONTEND_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500",
)


def configured_frontend_origins(value):
    if value is None:
        return LOCAL_FRONTEND_ORIGINS

    origins = tuple(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))
    for origin in origins:
        try:
            parsed = urlsplit(origin)
            port = parsed.port
            valid = (
                parsed.scheme in {"https", "http"}
                and bool(parsed.hostname)
                and parsed.netloc == (
                    f"{parsed.hostname}:{port}" if port is not None else parsed.hostname
                )
                and re.fullmatch(r"[a-z0-9.-]+", parsed.hostname)
                and origin == f"{parsed.scheme}://{parsed.netloc}"
                and (parsed.scheme == "https" or parsed.hostname in {"127.0.0.1", "localhost"})
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError(
                "TRUSTED_FRONTEND_ORIGINS must contain exact HTTPS origins or local HTTP origins."
            )
    return origins


def is_allowed_origin(origin, allowed_origins=LOCAL_FRONTEND_ORIGINS):
    return origin is None or origin in allowed_origins