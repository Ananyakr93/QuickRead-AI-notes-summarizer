from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError


MAX_FILE_MIB = 5
MAX_FILE_BYTES = MAX_FILE_MIB * 1024 * 1024
MAX_TEXT_CHARS = 60_000
MAX_PDF_PAGES = 100


@dataclass(frozen=True)
class SourceNotes:
    text: str
    pages: tuple[int, ...] = ()


class NotesError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def check_text_size(text_length):
    if text_length > MAX_TEXT_CHARS:
        raise NotesError(f"Your notes exceed {MAX_TEXT_CHARS:,} characters. Split them into smaller parts.")


def extract_pdf(data):
    if not data.startswith(b"%PDF-"):
        raise NotesError("This PDF couldn’t be read. Try another copy or paste the notes.")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise NotesError("This PDF is password-protected. Upload an unlocked copy.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise NotesError(f"This PDF exceeds {MAX_PDF_PAGES} pages. Upload a smaller section.")

        pages = []
        length = 0
        page_numbers = []
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                length += len(text) + bool(pages)
                check_text_size(length)
                pages.append(f"[PDF page {number}]\n{text}")
                page_numbers.append(number)
    except (PyPdfError, OSError, ValueError, RecursionError, OverflowError) as error:
        raise NotesError("This PDF couldn’t be read. Try another copy or paste the notes.") from error

    if not pages:
        raise NotesError("This PDF has no extractable text. If it’s scanned, paste the text or upload a text-based PDF.")
    return SourceNotes("\n\n".join(pages), tuple(page_numbers))


def file_limit_label(max_file_bytes):
    return f"{max_file_bytes // 1_000_000} MB"


def read_notes(pasted, file, max_file_bytes=MAX_FILE_BYTES):
    if file and file.filename:
        extension = PurePath(file.filename).suffix.lower()
        if extension not in {".txt", ".pdf"}:
            raise NotesError("Choose a TXT or PDF file.")
        data = file.stream.read(max_file_bytes + 1)
        if len(data) > max_file_bytes:
            raise NotesError(f"This file exceeds {file_limit_label(max_file_bytes)}. Choose a smaller file.", 413)
        if extension == ".pdf":
            return extract_pdf(data)
        try:
            text = data.decode("utf-8-sig").strip()
        except UnicodeDecodeError as error:
            raise NotesError("Save the TXT file as UTF-8 or paste its contents.") from error
        if not text:
            raise NotesError("This TXT file is empty. Choose another file or paste your notes.")
    else:
        text = pasted.strip()
        if not text:
            raise NotesError("Paste some notes or choose a file to summarize.")

    check_text_size(len(text))
    return SourceNotes(text)
