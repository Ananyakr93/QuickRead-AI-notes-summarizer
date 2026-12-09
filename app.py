import os
import secrets
from ipaddress import ip_address
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, make_response, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf import CSRFProtect
from flask_wtf.csrf import CSRFError
from limits.errors import StorageError
from markdown_it import MarkdownIt
from markupsafe import Markup

from diagrams import MAX_DIAGRAMS
from notes import MAX_FILE_BYTES, MAX_PDF_PAGES, MAX_TEXT_CHARS, NotesError, file_limit_label, read_notes
from summarizer import FORMATS, LENGTHS, SummaryError, generate_summary


# Support formatting without accepting raw HTML, links, or remote images.
markdown = MarkdownIt("commonmark", {"html": False}).disable(
    ["link", "image", "autolink"]
)


def render_summary(text):
    tokens = markdown.parse(text)
    for token in tokens:
        if token.type in ("heading_open", "heading_close"):
            token.tag = f"h{max(3, int(token.tag[1]))}"
    return Markup(markdown.renderer.render(tokens, markdown.options, {}))


def vercel_client_address():
    # Vercel supplies this header at its ingress. Other hosts use REMOTE_ADDR.
    try:
        return str(ip_address(request.headers.get("x-vercel-forwarded-for", "")))
    except ValueError:
        return get_remote_address()


def create_app(test_config=None, *, on_vercel=False):
    load_dotenv(Path(__file__).with_name(".env"))
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    public = on_vercel or os.getenv("PUBLIC_DEPLOYMENT", "").lower() == "true"
    app.config.from_mapping(
        PUBLIC_DEPLOYMENT=public,
        SECRET_KEY=os.getenv("SECRET_KEY"),
        GEMINI_API_KEY=os.getenv("GEMINI_API_KEY"),
        GEMINI_MODEL=os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        GEMINI_TIMEOUT_MS=30_000,
        MAX_FILE_BYTES=4_000_000 if on_vercel else MAX_FILE_BYTES,
        MAX_CONTENT_LENGTH=4_450_000 if on_vercel else MAX_FILE_BYTES + 1_048_576,
        MAX_FORM_MEMORY_SIZE=512 * 1024,
        MAX_FORM_PARTS=8,
        RATELIMIT_STORAGE_URI=os.getenv("RATELIMIT_STORAGE_URI") or "memory://",
        RATELIMIT_HEADERS_ENABLED=True,
        SUMMARIZE_RATE_LIMIT="6 per minute; 60 per hour",
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if on_vercel:
        app.config.update(
            RATELIMIT_KEY_PREFIX=f"quickread-{os.getenv('VERCEL_ENV') or 'production'}",
            RATELIMIT_STORAGE_OPTIONS={
                "socket_connect_timeout": 2,
                "socket_timeout": 2,
                "wrap_exceptions": True,
            },
        )
    if test_config:
        app.config.update(test_config)

    if on_vercel or app.config["PUBLIC_DEPLOYMENT"]:
        if len(app.config["SECRET_KEY"] or "") < 32:
            raise RuntimeError("Set SECRET_KEY to at least 32 random characters for public use.")
        if not app.config["GEMINI_API_KEY"]:
            raise RuntimeError("Set GEMINI_API_KEY before enabling public deployment.")
        app.config.update(DEBUG=False, SESSION_COOKIE_SECURE=True)
    if on_vercel and not app.config["RATELIMIT_STORAGE_URI"].startswith(("redis://", "rediss://")):
        raise RuntimeError("Set RATELIMIT_STORAGE_URI to a shared Redis URL for the Vercel deployment.")
    app.config["SECRET_KEY"] = app.config["SECRET_KEY"] or secrets.token_hex(32)

    limiter = Limiter(vercel_client_address if on_vercel else get_remote_address, app=app)
    CSRFProtect(app)
    file_limit = app.config["MAX_FILE_BYTES"]
    upload_label = file_limit_label(file_limit)

    def page(*, original="", result=None, pages=(), length="standard", style="bullets",
             include_diagrams=False, error="", status=200):
        response = make_response(
            render_template(
                "index.html",
                original=original,
                summary=render_summary(result.text) if result else None,
                summary_markdown=result.text if result else "",
                diagrams=result.diagrams if result else (),
                summary_pages=pages,
                max_diagrams=MAX_DIAGRAMS,
                include_diagrams=include_diagrams,
                length=length,
                style=style,
                error=error,
                max_file_bytes=file_limit,
                upload_label=upload_label,
                max_text_chars=MAX_TEXT_CHARS,
                max_pdf_pages=MAX_PDF_PAGES,
            ),
            status,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.get("/")
    def index():
        return page()

    def summarize():
        original = request.form.get("text", "").replace("\r\n", "\n").replace("\r", "\n")
        length = request.form.get("length", "standard")
        style = request.form.get("style", "bullets")
        include_diagrams = request.form.get("diagrams") == "1"
        if length not in LENGTHS or style not in FORMATS:
            return page(original=original, error="Choose a supported summary length and format.", status=400)
        try:
            notes = read_notes(original, request.files.get("file"), file_limit)
            result = generate_summary(
                notes, app.config, length=length, style=style, include_diagrams=include_diagrams,
            )
        except (NotesError, SummaryError) as error:
            if isinstance(error, SummaryError):
                app.logger.warning("Summary request failed (%s)", error.reason)
            return page(
                original=original, error=str(error), length=length, style=style,
                include_diagrams=include_diagrams, status=error.status,
            )
        return page(
            original=original, result=result, pages=notes.pages, length=length, style=style,
            include_diagrams=include_diagrams,
        )

    summarize_view = summarize
    if limiter.enabled:
        summarize_view = limiter.limit(lambda: app.config["SUMMARIZE_RATE_LIMIT"])(summarize)
    app.add_url_rule("/", view_func=summarize_view, methods=["POST"])

    @app.errorhandler(413)
    def request_too_large(_error):
        return page(
            error=f"This submission is too large. Keep files within {upload_label} "
            "and shorten any pasted notes.",
            status=413,
        )

    @app.errorhandler(429)
    def rate_limit_reached(_error):
        return page(
            original=request.form.get("text", ""),
            error="You’ve reached the request limit. Wait a little and try again.",
            status=429,
        )

    @app.errorhandler(CSRFError)
    def expired_form(_error):
        return page(
            original=request.form.get("text", ""),
            error="Your form expired. Try submitting your notes again.",
            status=400,
        )

    @app.errorhandler(StorageError)
    def rate_limit_unavailable(error):
        failure = error.storage_error
        cause = failure.__cause__ or failure.__context__
        error_types = type(failure).__name__
        if cause is not None:
            error_types += f" caused by {type(cause).__name__}"
        app.logger.warning("Rate-limit storage unavailable (%s).", error_types)
        return page(
            original=request.form.get("text", ""),
            error="Summarization is temporarily unavailable. Try again in a moment.",
            status=503,
        )

    return app


if __name__ == "__main__":
    create_app().run()
