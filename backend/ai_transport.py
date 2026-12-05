import http.client
import json
import os
import re

from ai_provider import AIProviderError, CloudflareAIProvider


DEFAULT_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
MAX_RESPONSE_BYTES = 32 * 1024


class CloudflareHTTPTransport:
    def __init__(self, account_id, api_token, model, connect_timeout, response_timeout):
        self.path = f"/client/v4/accounts/{account_id}/ai/run/{model}"
        self.api_token = api_token
        self.connect_timeout = connect_timeout
        self.response_timeout = response_timeout

    def __call__(self, payload):
        connection = http.client.HTTPSConnection(
            "api.cloudflare.com", timeout=self.connect_timeout
        )

        try:
            connection.connect()
            connection.sock.settimeout(self.response_timeout)
            connection.request(
                "POST",
                self.path,
                body=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.api_token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )

            with connection.getresponse() as response:
                if response.status in (401, 403):
                    raise AIProviderError("Provider authentication failed.")
                if response.status != 200:
                    raise AIProviderError("Provider returned an unsuccessful HTTP status.")
                if response.headers.get_content_type() != "application/json":
                    raise AIProviderError("Provider returned a non-JSON response.")

                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise AIProviderError("Provider response exceeded the size limit.")

            return json.loads(body.decode("utf-8"))
        except TimeoutError:
            raise AIProviderError("Provider request timed out.") from None
        except (OSError, http.client.HTTPException):
            raise AIProviderError("Provider connection failed.") from None
        except (ValueError, RecursionError):
            raise AIProviderError("Provider returned malformed JSON.") from None
        finally:
            connection.close()


def configure_cloudflare(environ=None):
    if environ is None:
        environ = os.environ

    enabled = environ.get("AI_EXTERNAL_ENABLED", "").strip().lower() == "true"
    account_id = environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    model = environ.get("CLOUDFLARE_AI_MODEL", DEFAULT_MODEL).strip()

    try:
        connect_timeout = float(environ.get("CLOUDFLARE_AI_CONNECT_TIMEOUT", "2"))
        response_timeout = float(environ.get("CLOUDFLARE_AI_RESPONSE_TIMEOUT", "6"))
    except ValueError:
        return enabled, False, None

    configured = bool(
        re.fullmatch(r"[0-9a-fA-F]{32}", account_id)
        and re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token)
        and re.fullmatch(
            r"@(?:cf|hf)/[a-zA-Z0-9][\w.-]*/[a-zA-Z0-9][\w.-]*", model, re.ASCII
        )
        and 0 < connect_timeout <= 3
        and 0 < response_timeout <= 8
    )
    if not enabled or not configured:
        return enabled, configured, None

    transport = CloudflareHTTPTransport(
        account_id, token, model, connect_timeout, response_timeout
    )
    return enabled, configured, CloudflareAIProvider(transport)
