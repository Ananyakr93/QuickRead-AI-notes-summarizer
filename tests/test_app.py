import io
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from google.genai import errors
from limits.errors import StorageError
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app import create_app, vercel_client_address
from notes import MAX_FILE_BYTES, MAX_PDF_PAGES, MAX_TEXT_CHARS


def pdf_file(text=None, pages=1, password=None):
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=300, height=200)
    if text:
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 20 40 Td (" + text.encode("ascii") + b") Tj ET")
        page.replace_contents(stream)
    if password:
        writer.encrypt(password)
    file = io.BytesIO()
    writer.write(file)
    file.seek(0)
    return file


class AppTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "PUBLIC_DEPLOYMENT": False,
            "GEMINI_API_KEY": "mock-key",
            "GEMINI_MODEL": "test-model",
            "RATELIMIT_STORAGE_URI": "memory://",
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        mock_client = patch("summarizer.genai.Client")
        self.model_client = mock_client.start()
        self.addCleanup(mock_client.stop)
        self.generate = self.model_client.return_value.__enter__.return_value.models.generate_content
        self.generate.return_value = SimpleNamespace(text="## Key points\n\n- **Action** to take.")

    def get_token(self, client=None, base_url=None):
        response = (client or self.client).get("/", base_url=base_url)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()

    def post(self, data):
        response = self.client.post("/", data={"csrf_token": self.get_token(), **data})
        response.request.input_stream.close()
        return response

    def test_pasted_notes_are_summarized_and_formatted(self):
        response = self.post({"text": "  First note\r\nSecond note  "})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"<h3>Key points</h3>", response.data)
        self.assertIn(b"<li><strong>Action</strong> to take.</li>", response.data)
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.generate.call_args.kwargs["contents"], "First note\nSecond note")
        self.assertEqual(self.generate.call_args.kwargs["model"], "test-model")
        self.assertEqual(self.generate.call_args.kwargs["config"].max_output_tokens, 2048)
        self.assertIsNone(self.generate.call_args.kwargs["config"].response_json_schema)
        self.assertEqual(self.model_client.call_args.kwargs["http_options"].timeout, 30_000)

    def test_uploaded_txt_takes_precedence(self):
        response = self.post({
            "file": (io.BytesIO("Study topic".encode("utf-8-sig")), "NOTES.TXT"),
            "text": "Pasted text",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.generate.call_args.kwargs["contents"], "Study topic")
        self.assertIn(b"Pasted text", response.data)

    def test_pdf_text_is_extracted(self):
        self.generate.return_value = SimpleNamespace(text="Lecture outline [p. 2]")
        response = self.post({"file": (pdf_file("PDF lecture notes", pages=2), "lecture.pdf")})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.generate.call_args.kwargs["contents"], "[PDF page 2]\nPDF lecture notes")
        self.assertIn("using exactly [p. N]", self.generate.call_args.kwargs["config"].system_instruction)
        self.assertIn(b'data-pages="2"', response.data)
        self.assertIn(b"Lecture outline [p. 2]", response.data)

    def test_length_and_format_options_reach_gemini(self):
        response = self.post({"text": "Notes", "length": "short", "style": "outline"})
        self.assertEqual(response.status_code, 200)
        config = self.generate.call_args.kwargs["config"]
        self.assertEqual(config.max_output_tokens, 768)
        self.assertIn("study outline", config.system_instruction)
        self.assertIn(b'value="short" selected', response.data)
        self.assertIn(b'value="outline" selected', response.data)

    def test_rejects_unknown_summary_options(self):
        self.assert_rejected({"text": "Notes", "style": "invalid"}, b"supported summary length and format")

    def test_diagrams_use_one_request_and_render_below_the_summary(self):
        flow = {
            "kind": "flowchart", "title": "Review workflow", "nodes": ["Draft", "Review", "Publish"],
            "links": [
                {"start": 0, "end": 1, "label": ""},
                {"start": 1, "end": 2, "label": "approved"},
                {"start": 2, "end": 8, "label": "out of bounds"},
            ],
        }
        timeline = {
            "kind": "timeline", "title": "Milestones", "nodes": ["May: draft", "June: review"], "links": [],
        }
        self.generate.return_value = SimpleNamespace(text=json.dumps({
            "summary": "## Key points\n\nThe draft goes to review.",
            "diagrams": [flow, timeline, {"kind": "unknown"}, {**flow, "title": "Over the limit"}],
        }))
        response = self.post({"text": "Notes", "diagrams": "1"})
        self.assertEqual(response.status_code, 200)
        self.generate.assert_called_once()
        config = self.generate.call_args.kwargs["config"]
        self.assertEqual(config.max_output_tokens, 3248)
        self.assertEqual(config.response_mime_type, "application/json")
        self.assertEqual(config.response_json_schema["properties"]["diagrams"]["maxItems"], 3)
        self.assertEqual(response.data.count(b'class="diagram-card"'), 2)
        self.assertIn(b"Review workflow", response.data)
        self.assertIn(b"June: review", response.data)
        self.assertIn(b"(approved)", response.data)
        self.assertNotIn(b"out of bounds", response.data)
        self.assertNotIn(b"Over the limit", response.data)

    def test_diagram_option_allows_summary_without_diagrams(self):
        self.generate.return_value = SimpleNamespace(text='{"summary":"A short recap.","diagrams":[]}')
        response = self.post({"text": "Notes", "diagrams": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"A short recap.", response.data)
        self.assertNotIn(b'class="summary-diagrams"', response.data)

    def test_incomplete_diagram_response_allows_retry_without_losing_notes(self):
        self.generate.return_value = SimpleNamespace(text='{"summary":')
        response = self.post({"text": "Keep these notes", "diagrams": "1"})
        self.assertEqual(response.status_code, 502)
        self.assertIn(b"turn diagrams off", response.data)
        self.assertIn(b"Keep these notes</textarea>", response.data)
        self.generate.assert_called_once()

    def test_empty_submission(self):
        self.assert_rejected({"text": "   "}, b"Paste some notes")

    def test_unsupported_file_preserves_pasted_notes(self):
        response = self.assert_rejected(
            {"file": (io.BytesIO(b"file"), "notes.docx"), "text": "Keep this"},
            b"Choose a TXT or PDF file",
        )
        self.assertIn(b"Keep this</textarea>", response.data)

    def test_malformed_pdf(self):
        self.assert_rejected({"file": (io.BytesIO(b"invalid"), "invalid.pdf")}, b"PDF couldn")

    def test_pdf_without_extractable_text(self):
        self.assert_rejected({"file": (pdf_file(), "scan.pdf")}, b"no extractable text")

    def test_protected_pdf(self):
        self.assert_rejected({"file": (pdf_file(password="test"), "locked.pdf")}, b"password-protected")

    def test_pdf_page_limit(self):
        self.assert_rejected(
            {"file": (pdf_file(pages=MAX_PDF_PAGES + 1), "long.pdf")},
            b"exceeds 100 pages",
        )

    def test_invalid_txt_encoding(self):
        self.assert_rejected({"file": (io.BytesIO(b"\xff"), "notes.txt")}, b"UTF-8")

    def test_file_size_limit(self):
        self.assert_rejected(
            {"file": (io.BytesIO(b"x" * (MAX_FILE_BYTES + 1)), "long.txt")},
            b"exceeds 5 MB",
            413,
        )

    def test_request_size_limit(self):
        self.assert_rejected(
            {"file": (io.BytesIO(b"x" * self.app.config["MAX_CONTENT_LENGTH"]), "long.txt")},
            b"submission is too large",
            413,
        )

    def test_text_limit_for_pasted_and_uploaded_notes(self):
        long_text = "x" * (MAX_TEXT_CHARS + 1)
        for data in ({"text": long_text}, {"file": (io.BytesIO(long_text.encode()), "long.txt")}):
            with self.subTest(fields=list(data)):
                self.assert_rejected(data, b"exceed 60,000 characters")

    def test_provider_timeout_keeps_notes_and_hides_internal_error(self):
        self.generate.side_effect = httpx.ReadTimeout("private diagnostic")
        response = self.post({"text": "Save these notes"})
        self.assertEqual(response.status_code, 504)
        self.assertIn(b"took too long", response.data)
        self.assertIn(b"Save these notes</textarea>", response.data)
        self.assertNotIn(b"private diagnostic", response.data)

    def test_provider_quota_failure(self):
        self.generate.side_effect = errors.ClientError(429, {"error": {"message": "quota hit"}})
        response = self.post({"text": "Notes"})
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"Gemini is busy", response.data)
        self.assertNotIn(b"quota hit", response.data)

    def test_provider_empty_response(self):
        self.generate.return_value = SimpleNamespace(text=None)
        response = self.post({"text": "Notes"})
        self.assertEqual(response.status_code, 502)
        self.assertIn(b"returned no summary", response.data)

    def test_escaped_raw_html_and_no_embedded_images_in_summary(self):
        self.generate.return_value = SimpleNamespace(
            text="<div>Plain content</div>\n\n![remote](https://example.test/a.png)"
        )
        response = self.post({"text": "Notes"})
        self.assertIn(b"&lt;div&gt;Plain content&lt;/div&gt;", response.data)
        self.assertNotIn(b"<img", response.data)

    def test_csrf_rejects_missing_token(self):
        response = self.client.post("/", data={"text": "Keep these notes"})
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Your form expired", response.data)
        self.assertIn(b"Keep these notes</textarea>", response.data)
        self.generate.assert_not_called()

    def test_production_post_accepts_same_origin_https(self):
        app = create_app({**self.config, "PUBLIC_DEPLOYMENT": True, "SECRET_KEY": "x" * 40})
        client = app.test_client()
        base = "https://notes.example.test"
        token = self.get_token(client, base)
        response = client.post(
            "/", base_url=base, headers={"Referer": base + "/"},
            data={"text": "Notes", "csrf_token": token},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")

    def test_rate_limit_uses_friendly_error(self):
        self.app.config["SUMMARIZE_RATE_LIMIT"] = "1 per minute"
        self.assertEqual(self.post({"text": "First"}).status_code, 200)
        response = self.post({"text": "Second"})
        self.assertEqual(response.status_code, 429)
        self.assertIn(b"request limit", response.data)
        self.assertIn(b"Second</textarea>", response.data)
        self.assertIn("Retry-After", response.headers)
        self.generate.assert_called_once()

    def test_app_can_run_with_rate_limiting_disabled(self):
        client = create_app({**self.config, "RATELIMIT_ENABLED": False}).test_client()
        token = self.get_token(client)
        self.assertEqual(client.post("/", data={"text": "Notes", "csrf_token": token}).status_code, 200)

    def test_vercel_requires_a_shared_rate_limit_store(self):
        with self.assertRaisesRegex(RuntimeError, "shared Redis URL"):
            create_app({**self.config, "SECRET_KEY": "x" * 40}, on_vercel=True)

    def test_vercel_serves_assets_and_caps_uploads(self):
        app = create_app({
            **self.config, "SECRET_KEY": "x" * 40, "RATELIMIT_ENABLED": False,
            "RATELIMIT_STORAGE_URI": "rediss://redis.example.test:6379/0",
        }, on_vercel=True)
        client = app.test_client()
        origin = "https://quickread.example.test"
        page = client.get("/", base_url=origin)
        self.assertIn(b'data-max-bytes="4000000"', page.data)
        self.assertIn(b"up to 4 MB", page.data)
        self.assertIn("Secure", page.headers["Set-Cookie"])
        for file in ("app.js", "diagrams.js", "reader.js", "style.css"):
            asset = client.get(f"/static/{file}", base_url=origin)
            self.assertEqual(asset.status_code, 200)
            asset.close()

        headers = {"Referer": origin + "/"}
        token = self.get_token(client, origin)
        for size, expected in ((4_000_000, 200), (4_000_001, 413), (4_450_000, 413)):
            with self.subTest(size=size):
                content = io.BytesIO(b"Notes" + b" " * (size - 5))
                response = client.post("/", base_url=origin, headers=headers, data={
                    "csrf_token": token, "file": (content, "notes.txt"),
                })
                response.request.input_stream.close()
                self.assertEqual(response.status_code, expected)
        self.generate.assert_called_once()

    def test_vercel_rate_limit_keys_use_the_ingress_ip(self):
        with self.app.test_request_context(
            headers={"x-vercel-forwarded-for": "2001:0db8::1", "x-forwarded-for": "198.51.100.8"},
            environ_overrides={"REMOTE_ADDR": "192.0.2.1"},
        ):
            self.assertEqual(vercel_client_address(), "2001:db8::1")
        with self.app.test_request_context(
            headers={"x-vercel-forwarded-for": "not an IP"},
            environ_overrides={"REMOTE_ADDR": "192.0.2.1"},
        ):
            self.assertEqual(vercel_client_address(), "192.0.2.1")

    def test_unavailable_vercel_redis_returns_retryable_error(self):
        app = create_app({
            **self.config, "SECRET_KEY": "x" * 40,
            "RATELIMIT_STORAGE_URI": "rediss://redis.example.test:6379/0",
        }, on_vercel=True)
        client = app.test_client()
        origin = "https://quickread.example.test"
        token = self.get_token(client, origin)
        unavailable = StorageError(ConnectionError("backend connection details"))
        with (
            patch("limits.storage.redis.RedisStorage.incr", side_effect=unavailable),
            self.assertLogs(app.logger, level="WARNING") as logs,
        ):
            response = client.post("/", base_url=origin, headers={"Referer": origin + "/"}, data={
                "csrf_token": token, "text": "Remember these notes",
            })
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"temporarily unavailable", response.data)
        self.assertIn(b"Remember these notes</textarea>", response.data)
        self.assertEqual(logs.output, ["WARNING:app:Rate-limit storage unavailable (ConnectionError)."])
        self.generate.assert_not_called()

    def assert_rejected(self, data, message, status=400):
        response = self.post(data)
        self.assertEqual(response.status_code, status)
        self.assertIn(message, response.data)
        self.generate.assert_not_called()
        return response
