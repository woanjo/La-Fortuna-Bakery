import unicodedata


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


def build_public_request(message):
    normalized = validate_message(message).casefold()

    return PUBLIC_REQUESTS.get(normalized)

# Approved local development frontend origins.
ALLOWED_AI_ORIGINS = frozenset({
    "http://127.0.0.1:5500",
    "http://localhost:5500",
})


def is_allowed_origin(origin):
    return (
        origin is None
        or origin in ALLOWED_AI_ORIGINS
    )
