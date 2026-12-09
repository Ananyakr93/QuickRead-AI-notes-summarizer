# QuickRead

A small Flask app that turns pasted notes, TXT files, and text-based PDFs into a formatted Gemini summary.

## Using QuickRead

- Paste notes, choose a file, or drop a file onto the upload area. Then select a summary length and format.
- Use **Cancel** to stop waiting for a result and **Try again** to resubmit the current input. A request already sent to Gemini may still finish on the server.
- Copy the summary as plain text or download it as TXT or Markdown. Use **Find in summary**, **Focus mode**, **Larger text**, or **Dark mode** for reading.
- Select **Include diagrams when helpful** to let Gemini add up to three flowcharts, timelines, or concept maps below the summary. Diagrams are generated from the notes or extracted PDF text. The browser draws them from labels and connections returned by Gemini.
- When Gemini includes a valid PDF page reference, select it to open that page in the original file. Links use the file selected in the current browser session. Gemini’s references can be checked against the source PDF.
- Draft saving is opt-in and stores pasted notes in this browser. **Start over** clears the current notes, attachment, and summary. Turning off draft saving removes the saved notes.

## Run locally

Use Python 3.10 or newer. Create a virtual environment, install the dependencies, and copy `.env.example` to `.env`.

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

Set `GEMINI_API_KEY` in `.env` with your [Google AI Studio API key](https://aistudio.google.com/apikey). Set `GEMINI_MODEL` if you want a different Gemini model. The default is `gemini-3.5-flash-lite`.

On Windows, start the app with `.\.venv\Scripts\python.exe -m flask --app app run`. On macOS or Linux, use `python -m flask --app app run` in the activated environment. Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Supported inputs

- Paste up to 60,000 characters or choose a TXT or PDF file up to 5 MB. If you supply both, the file takes precedence.
- TXT files use UTF-8. PDFs support up to 100 pages and must contain selectable text. For scanned documents, paste the transcribed text.
- The app sends the submitted text to the Gemini API. It does not send the original file or write notes and summaries to application logs.

### Diagram token budget

Diagrams are off by default. Turning them on uses the same Gemini call as the summary, adds instructions and a JSON schema, and increases that request’s maximum output budget by 1,200 tokens. The configured maximums are 1,968 for Quick, 3,248 for Standard, and 5,296 for Detailed. Actual consumption varies with the response. Drawing the diagrams in the browser uses no Gemini tokens.

## Run the tests

From the same virtual environment, run `python -m unittest discover -s tests -v`. On Windows without activation, replace `python` with `.\.venv\Scripts\python.exe`. The tests mock Gemini and need no API key.

## Serve in production

1. Set `PUBLIC_DEPLOYMENT=true`, `GEMINI_API_KEY`, and a random `SECRET_KEY` in the environment. Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Use the same secret across replicas.
2. Run Waitress from the virtual environment behind your HTTPS reverse proxy. This example trusts a reverse proxy on the same machine that sets the original client address and scheme.

   ```text
   waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto" --max-request-body-size=7340032 --call app:create_app
   ```

3. Configure the proxy to preserve the public host and overwrite incoming forwarding headers with trusted values. Adapt the listen address and trusted proxy address to your hosting environment. Allow at least 6 MiB for the request body and more than 30 seconds for upstream responses.
4. The default limiter allows six submissions per minute and 60 per hour per client IP. The in-memory store works with one Waitress process. For multiple processes or replicas, set `RATELIMIT_STORAGE_URI` to a shared Redis instance, such as `redis://redis:6379/0`.

## Deploy to Vercel

1. Import the repository containing the updated QuickRead source into Vercel. Select the Flask framework preset and use the repository root as the project root. The configuration points Vercel at `wsgi.py` and serves the browser assets from `public/static`.
2. Create or connect a Redis database that offers a Redis connection URL. Use its TLS connection URL, which starts with `rediss://`, when available. A Redis REST endpoint does not work with Flask-Limiter.
3. In the Vercel project's **Environment Variables**, configure the values below for Production. Configure Preview separately if you plan to test a preview deployment.

   | Variable | Value |
   | --- | --- |
   | `GEMINI_API_KEY` | Your new Gemini API key, saved as a secret |
   | `SECRET_KEY` | A random string of at least 32 characters, saved as a secret |
   | `RATELIMIT_STORAGE_URI` | The Redis connection URL, saved as a secret |
   | `PUBLIC_DEPLOYMENT` | `true` |

   Generate a Flask secret with `python -c "import secrets; print(secrets.token_hex(32))"` and put it in Vercel. Keep the same secret across function instances in each environment. Local `.env` files are excluded from deployment.
4. Deploy and test a PDF on the hosted URL. Check that the summary displays and the cited page links open the original PDF. The Vercel upload limit in QuickRead is 4 MB per file to allow room for the form data within the platform request limit.
