# QuickRead

QuickRead turns pasted notes, TXT files, and text-based PDFs into summaries you can review, search, and share. Use it to pull key points from lecture notes, meeting notes, or a longer document.

https://quickread-ochre.vercel.app/

[Run locally](#run-locally) · [Deploy to Vercel](#deploy-to-vercel)

![QuickRead showing sample notes beside a formatted summary, with controls for length, format, and diagrams](docs/quickread.png)

*Local QuickRead preview with sample notes.*

## Features

- Paste notes or drag in a TXT or PDF file. Choose a quick, standard, or detailed summary in bullet points, paragraphs, or a study outline.
- Enable **Include diagrams when helpful** to get up to three flowcharts, timelines, or concept maps. For PDFs, valid page references open the original document at the cited page.
- Copy the summary as plain text or download it as TXT or Markdown.
- Search the summary and switch on focus mode, larger text, or dark mode.
- Save pasted drafts in the current browser by opting in. Use **Start over** to clear the notes, attachment, and result, or turn off draft saving to remove the stored draft.
- Cancel to stop waiting or retry with your current input. A request already sent to Gemini may still finish on the server.

## How it works

Flask validates each submission and extracts PDF text with pypdf. It sends the pasted or extracted text to Gemini, then renders the summary as Markdown with raw HTML disabled. The browser draws diagrams from labels and connections returned by Gemini and opens PDF references from the selected file. Redis shares rate limits across Vercel function instances.

| Input | Limit |
| --- | --- |
| Pasted notes | 60,000 characters |
| UTF-8 TXT or text-based PDF | 5 MB locally or 4 MB on Vercel |
| PDF length | 100 pages |

An uploaded file takes precedence when both a file and pasted text are present. For scanned PDFs, use OCR first and paste the extracted text. QuickRead sends only the submitted text to Gemini and keeps the original upload and summary out of its application logs.

Diagrams are off by default. Enabling them adds up to 1,200 tokens to the configured output budget of the same Gemini request. The resulting limits for Quick, Standard, and Detailed are 1,968, 3,248, and 5,296 tokens. Actual usage varies, and drawing diagrams in the browser uses no Gemini tokens.

## Run locally

Use Python 3.10 or newer and a [Gemini API key from Google AI Studio](https://aistudio.google.com/apikey).

```text
git clone https://github.com/Ananyakr93/QuickRead-AI-notes-summarizer.git
cd QuickRead-AI-notes-summarizer
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS or Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and set `GEMINI_API_KEY`. The default model is `gemini-3.5-flash-lite`. Set `GEMINI_MODEL` to choose another supported model. Keep real values in `.env` for local development or in your host’s secret settings.

Start QuickRead with `.\.venv\Scripts\python.exe -m flask --app app run` on Windows or `python -m flask --app app run` on macOS or Linux. Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Run the tests

```sh
python -m unittest discover -s tests -v
```

On Windows without activating the virtual environment, use `.\.venv\Scripts\python.exe` in place of `python`. The tests mock Gemini and cover note and file submissions, diagrams, limits, and deployment behavior. They run without an API key.

## Deploy to Vercel

1. Import this repository into Vercel. Select **Flask**, use the repository root, and leave the build and install settings at their defaults.
2. Create a Redis database, such as Upstash Redis, and copy its read/write TLS connection URL from **Connect → TCP**. Use the full URL beginning with `rediss://`.
3. Add the variables below under **Environment Variables** for Production. Configure Preview separately if you will use preview deployments.

   | Variable | Value |
   | --- | --- |
   | `GEMINI_API_KEY` | Your Gemini API key, saved as a secret |
   | `SECRET_KEY` | A random string of at least 32 characters, saved as a secret |
   | `RATELIMIT_STORAGE_URI` | The full Redis connection URL, saved as a secret |
   | `PUBLIC_DEPLOYMENT` | `true` |

   To generate the Flask secret, run `python -c "import secrets; print(secrets.token_hex(32))"`. Keep the same secret across replicas in an environment.

4. Deploy, then upload a PDF under 4 MB on the hosted URL. Verify that the summary loads and any cited pages open the source PDF.

<details>
<summary>Run on another Python host</summary>

Set the production variables above and run Waitress behind an HTTPS reverse proxy. For a proxy on the same machine:

```text
waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto" --max-request-body-size=7340032 --call app:create_app
```

Configure the proxy to preserve the public host and overwrite forwarding headers with trusted values. Allow at least 6 MiB for the request body and more than 30 seconds for the upstream response. The default limits are six submissions per minute and 60 per hour per client IP. The in-memory store works for one Waitress process. Use a shared Redis connection via `RATELIMIT_STORAGE_URI` for multiple processes or replicas.

</details>

## Troubleshooting

| What you see | What to check |
| --- | --- |
| QuickRead asks for a Gemini key | Set `GEMINI_API_KEY` in your local `.env` or Vercel’s Production environment. Restart the local app or redeploy. |
| Vercel shows `FUNCTION_INVOCATION_FAILED` | Open the deployment’s runtime logs for the startup exception. If a Python module is missing, check the build logs and the dependencies in `pyproject.toml`, which Vercel uses for installation. |
| The homepage opens, but summarizing returns 503 | Check **Runtime Logs**. If Redis reports `AuthenticationError`, replace `RATELIMIT_STORAGE_URI` with the full read/write TCP URL from Upstash, then redeploy. Use the TCP connection details for this app. |
| A file is rejected as too large | Shorten the document or split it into smaller sections within the input limits above. |

## Repository layout

| Path | Purpose |
| --- | --- |
| `app.py` and `wsgi.py` | Flask routes and the Vercel entry point |
| `notes.py` | File validation and text extraction |
| `summarizer.py` and `diagrams.py` | Gemini requests and diagram validation |
| `templates/` and `public/static/` | Interface, styles, and browser controls |
| `tests/` | Automated application tests |
| `requirements.txt` and `pyproject.toml` | Local and Vercel dependencies. Update both when changing a dependency. |

Use [GitHub Issues](https://github.com/Ananyakr93/QuickRead-AI-notes-summarizer/issues) to report a problem. Include steps to reproduce it and redact any keys, connection URLs, or document contents from the log excerpt.
