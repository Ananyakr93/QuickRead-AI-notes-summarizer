import os
import re
from flask import Flask, render_template, request, redirect, url_for, flash
import google.generativeai as genai
from dotenv import load_dotenv
from PyPDF2 import PdfReader

ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(dotenv_path=ENV_PATH)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
print("🔍 Loaded GEMINI_API_KEY =", bool(GEMINI_API_KEY))

if not GEMINI_API_KEY:
    raise RuntimeError("❗ ERROR: GEMINI_API_KEY not found in .env")

genai.configure(api_key=GEMINI_API_KEY)

model = genai.GenerativeModel("gemini-2.5-flash")  

app = Flask(__name__)
app.secret_key = "summarizer_secret_key"


def clean_text(text: str) -> str:
    text = text.replace("•", "- ")
    text = text.replace("●", "- ")
    text = text.replace("\t", " ")
    return text.strip()

def format_markdown_to_html(text: str) -> str:
    """
    Convert Markdown-style **bold** and *italic* into HTML tags.
    We use re.DOTALL so multi-line matches also work.
    """
    
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", text, flags=re.DOTALL)
    return text

def summarize_text(text: str) -> str:
    try:
        cleaned = clean_text(text)
        prompt = (
            "Summarize the following text clearly into paragraphs and bullet points. "
            "Use plain language, and mark important headings with double asterisks **like this**.\n\n"
            f"TEXT:\n\n{cleaned}\n\n"
            "Produce a neat summary. Use short paragraphs and bullets where helpful."
        )
        response = model.generate_content(prompt)
        # response.text should be a string
        return response.text.strip()
    except Exception as e:
        return f"❗ Gemini Error: {e}"

def extract_pdf(file):
    try:
        reader = PdfReader(file)
        text = ""
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text += t + "\n"
        return clean_text(text)
    except Exception as e:
        return f"PDF Extraction Error: {e}"

@app.route("/", methods=["GET", "POST"])
def index():
    summary = ""
    original = ""

    if request.method == "POST":
        pasted = request.form.get("text", "").strip()
        file = request.files.get("file")

        if file and file.filename.lower().endswith(".pdf"):
            original = extract_pdf(file)
        elif file and file.filename.lower().endswith(".txt"):
            original = file.read().decode("utf-8", errors="ignore")
        else:
            original = pasted

        if not original.strip():
            flash("Please enter text or upload a valid file.")
            return redirect(url_for("index"))

        raw_summary = summarize_text(original)

        print("\n----- RAW SUMMARY START -----\n")
        print(raw_summary[:1000])  # print first 1000 chars
        print("\n----- RAW SUMMARY END -----\n")

        summary_html = format_markdown_to_html(raw_summary)
        summary = summary_html

    return render_template("index.html", summary=summary, original=original)

if __name__ == "__main__":
    app.run(debug=True)
