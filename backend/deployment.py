import logging
from pathlib import Path

from flask import abort, jsonify, redirect, request, send_from_directory
from flask_cors import CORS

from ai_security import configured_frontend_origins, is_allowed_origin


FRONTEND_ASSETS = {
    "USER": {".html"},
    "ADMIN": {".html"},
    "js": {".js"},
    "css": {".css"},
    "img": {".jpg", ".jpeg", ".png", ".svg", ".gif", ".webp", ".ico"},
}


class SafeExceptionLogs(logging.Filter):
    def filter(self, record):
        if record.exc_info or record.stack_info:
            record.msg = "Application operation failed."
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return True


def configure_web(app, environ, frontend_root):
    environment = environ.get("APP_ENV", "development")
    if environment not in {"development", "production"}:
        raise RuntimeError("APP_ENV must be development or production.")

    production = environment == "production"
    serve_frontend = environ.get("SERVE_FRONTEND", "true").lower() == "true"
    try:
        port = int(environ.get("APP_PORT", environ.get("PORT", "5000")))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise RuntimeError("APP_PORT or PORT must be a valid TCP port.") from None

    configured_origins = environ.get("TRUSTED_FRONTEND_ORIGINS")
    origins = configured_frontend_origins(configured_origins)
    if production and (not origins or any(not origin.startswith("https://") for origin in origins)):
        raise RuntimeError("Production requires explicit HTTPS TRUSTED_FRONTEND_ORIGINS.")
    if not production and serve_frontend and configured_origins is None:
        origins += (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    same_site = environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    if same_site not in {"Lax", "Strict", "None"} or (same_site == "None" and not production):
        raise RuntimeError("Use Lax or Strict cookies, or None with production HTTPS.")

    app.config.update(
        PRODUCTION=production,
        APP_HOST=environ.get("APP_HOST", "0.0.0.0" if production else "127.0.0.1"),
        APP_PORT=port,
        DEBUG=not production and environ.get("APP_DEBUG", "").lower() == "true",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=production,
        SESSION_COOKIE_SAMESITE=same_site,
        TRUSTED_FRONTEND_ORIGINS=origins,
    )
    if production:
        app.logger.addFilter(SafeExceptionLogs())

    CORS(
        app,
        resources={r"/api/*": {"origins": origins}},
        supports_credentials=True,
        always_send=False,
    )

    @app.before_request
    def check_write_origin():
        if request.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if (production and origin is None) or not is_allowed_origin(origin, origins):
                return jsonify(status="error", message="Request origin is not permitted."), 403

    @app.after_request
    def protect_api_response(response):
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    if serve_frontend:
        @app.get("/")
        def frontend_home():
            return redirect("/USER/index.html")

        @app.get("/<section>/<filename>")
        def frontend_asset(section, filename):
            if (
                section not in FRONTEND_ASSETS
                or filename.startswith(".")
                or Path(filename).suffix.lower() not in FRONTEND_ASSETS[section]
            ):
                abort(404)
            directory = frontend_root / section
            if (directory / filename).resolve().parent != directory:
                abort(404)
            return send_from_directory(directory, filename)
