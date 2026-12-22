
# =====================================
# STUDYBUDDY AI - RAG MODULE
# MULTI-FILE + IMAGE-BASED DOCUMENT SUPPORT
# =====================================
#
# What this file does:
#   1. Extracts content from multiple file formats.
#   2. Uses Gemini vision callback for images and scanned PDF pages.
#   3. Splits extracted content into overlapping chunks.
#   4. Builds a BM25 + optional Ollama embedding index.
#   5. Retrieves relevant chunks for student questions.
#
# Supported files:
#   PDF, DOCX, TXT, PPTX, XLSX, CSV, JPG, JPEG, PNG
#
# Searching:
#   - BM25 keyword search always works.
#   - Ollama embeddings are optional.
# =====================================

import csv
import io
import math
import re
from collections import Counter

import requests
from pypdf import PdfReader


# ---------- SETTINGS ----------
OLLAMA_EMBED_URL = "http://localhost:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"

CHUNK_SIZE = 800
CHUNK_OVERLAP = 150
TOP_K = 4
MAX_CONTEXT_CHARS = 9000

# Maximum number of scanned PDF pages sent for image analysis.
MAX_SCANNED_PAGES = 20


# =====================================
# 1. TEXT CLEANING
# =====================================

def _clean_page_text(text):
    """Clean extracted text without losing meaningful words."""

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    text = text.replace("\x00", "").replace("\u00ad", "").replace("\ufeff", "")
    text = text.replace("\x7f", "\u2022 ")

    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


# =====================================
# 2. IMAGE ANALYSIS CALLBACK
# =====================================

def _analyze_image(image_bytes, mime_type, image_analyzer, prompt):
    """
    Send image data to the image_analyzer callback.

    The callback will be connected to Gemini in app.py.

    Expected callback:
        image_analyzer(image_bytes, mime_type, prompt)

    Returns extracted text or description.
    """

    if image_analyzer is None:
        return ""

    try:
        result = image_analyzer(image_bytes, mime_type, prompt)

        if result:
            return _clean_page_text(str(result))

    except Exception as error:
        print(f"IMAGE ANALYSIS WARNING: {error}")

    return ""


# =====================================
# 3. PDF EXTRACTION
# =====================================

def extract_pdf_text(file_path, image_analyzer=None):
    """
    Extract selectable text from every PDF page.

    If a page contains no selectable text, render that page as an image
    and send it to the image_analyzer callback.

    Returns all extracted content as one string.
    """

    reader = PdfReader(file_path)

    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("This PDF is password protected.")

    pages_text = []
    scanned_pages = []

    for page_number, page in enumerate(reader.pages, start=1):

        try:
            page_text = page.extract_text() or ""
        except Exception as error:
            print(f"PDF PAGE WARNING {page_number}: {error}")
            page_text = ""

        page_text = _clean_page_text(page_text)

        if page_text:
            pages_text.append(
                f"[PDF Page {page_number}]\n{page_text}"
            )
        else:
            scanned_pages.append(page_number)

    print(
        f"PDF PAGES: {len(reader.pages)} | "
        f"PAGES WITH TEXT: {len(pages_text)} | "
        f"SCANNED/EMPTY PAGES: {len(scanned_pages)}"
    )

    # Analyze scanned or image-only pages using Gemini vision.
    if scanned_pages and image_analyzer is not None:

        try:
            import fitz

            pdf_document = fitz.open(file_path)

            pages_to_analyze = scanned_pages[:MAX_SCANNED_PAGES]

            for page_number in pages_to_analyze:

                try:
                    page = pdf_document[page_number - 1]

                    # Render the page as a PNG image.
                    pixmap = page.get_pixmap(
                        matrix=fitz.Matrix(2, 2),
                        alpha=False
                    )

                    image_bytes = pixmap.tobytes("png")

                    extracted = _analyze_image(
                        image_bytes,
                        "image/png",
                        image_analyzer,
                        (
                            "Read this scanned study document page carefully. "
                            "Extract all readable text, headings, bullet points, "
                            "tables, formulas and important information. "
                            "Preserve the meaning and structure. "
                            "Do not invent missing text."
                        )
                    )

                    if extracted:
                        pages_text.append(
                            f"[Scanned PDF Page {page_number}]\n{extracted}"
                        )

                except Exception as error:
                    print(
                        f"SCANNED PDF PAGE WARNING {page_number}: {error}"
                    )

            if len(scanned_pages) > MAX_SCANNED_PAGES:
                pages_text.append(
                    "[Note: Some scanned pages were not processed because "
                    "the scanned-page processing limit was reached.]"
                )

            pdf_document.close()

        except ImportError:
            print("PyMuPDF is not installed. Scanned PDF pages were skipped.")

        except Exception as error:
            print(f"SCANNED PDF PROCESSING WARNING: {error}")

    return "\n\n".join(pages_text)


# =====================================
# 4. WORD DOCUMENT EXTRACTION
# =====================================

def extract_docx_text(file_path):
    """Extract paragraphs and tables from a Word document."""

    from docx import Document

    document = Document(file_path)
    content = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()

        if text:
            content.append(text)

    for table_number, table in enumerate(document.tables, start=1):

        content.append(f"\n[Table {table_number}]")

        for row in table.rows:
            cells = [
                cell.text.strip().replace("\n", " ")
                for cell in row.cells
            ]

            content.append(" | ".join(cells))

    return _clean_page_text("\n".join(content))


# =====================================
# 5. TEXT FILE EXTRACTION
# =====================================

def extract_txt_text(file_path):
    """Read a plain text file using common encodings."""

    encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]

    for encoding in encodings:

        try:
            with open(file_path, "r", encoding=encoding) as file:
                return _clean_page_text(file.read())

        except UnicodeDecodeError:
            continue

    raise ValueError("Could not read this text file's encoding.")


# =====================================
# 6. POWERPOINT EXTRACTION
# =====================================

def extract_pptx_text(file_path, image_analyzer=None):
    """Extract slide text and analyze embedded slide images."""

    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    presentation = Presentation(file_path)
    content = []

    for slide_number, slide in enumerate(presentation.slides, start=1):

        content.append(f"\n[Slide {slide_number}]")

        for shape in slide.shapes:

            # Extract text from text boxes and shapes.
            if hasattr(shape, "text") and shape.text.strip():
                content.append(shape.text.strip())

            # Extract text from tables.
            if getattr(shape, "has_table", False):

                for row in shape.table.rows:
                    cells = [
                        cell.text.strip()
                        for cell in row.cells
                    ]

                    content.append(" | ".join(cells))

            # Analyze embedded pictures.
            if (
                shape.shape_type == MSO_SHAPE_TYPE.PICTURE
                and image_analyzer is not None
            ):

                try:
                    picture = shape.image

                    extracted = _analyze_image(
                        picture.blob,
                        picture.content_type,
                        image_analyzer,
                        (
                            "Extract all readable text and explain the "
                            "important educational information in this "
                            "PowerPoint slide image. Do not invent content."
                        )
                    )

                    if extracted:
                        content.append(
                            f"[Slide {slide_number} Image]\n{extracted}"
                        )

                except Exception as error:
                    print(f"POWERPOINT IMAGE WARNING: {error}")

    return _clean_page_text("\n\n".join(content))


# =====================================
# 7. EXCEL EXTRACTION
# =====================================

def extract_xlsx_text(file_path):
    """Extract worksheet names and cell values from an Excel workbook."""

    from openpyxl import load_workbook

    workbook = load_workbook(
        file_path,
        read_only=True,
        data_only=True
    )

    content = []

    try:
        for sheet in workbook.worksheets:

            content.append(f"\n[Worksheet: {sheet.title}]")

            for row in sheet.iter_rows(values_only=True):

                values = [
                    str(value).strip()
                    for value in row
                    if value is not None
                ]

                if values:
                    content.append(" | ".join(values))

    finally:
        workbook.close()

    return _clean_page_text("\n".join(content))


# =====================================
# 8. CSV EXTRACTION
# =====================================

def extract_csv_text(file_path):
    """Read CSV rows and convert them into searchable text."""

    encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]
    csv_text = None

    for encoding in encodings:

        try:
            with open(file_path, "r", encoding=encoding, newline="") as file:
                csv_text = file.read()
            break

        except UnicodeDecodeError:
            continue

    if csv_text is None:
        raise ValueError("Could not read this CSV file.")

    sample = csv_text[:4096]

    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        dialect = csv.excel

    rows = []

    reader = csv.reader(io.StringIO(csv_text), dialect)

    for row in reader:

        values = [
            str(value).strip()
            for value in row
            if value is not None and str(value).strip()
        ]

        if values:
            rows.append(" | ".join(values))

    return _clean_page_text("\n".join(rows))


# =====================================
# 9. IMAGE FILE EXTRACTION
# =====================================

def extract_image_text(file_path, image_analyzer=None):
    """Extract readable text and educational information from an image."""

    if image_analyzer is None:
        raise ValueError(
            "Image analysis is not configured yet. "
            "Gemini vision will be connected in app.py."
        )

    from PIL import Image

    with Image.open(file_path) as image:

        image = image.convert("RGB")

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")

        image_bytes = buffer.getvalue()

    extracted = _analyze_image(
        image_bytes,
        "image/png",
        image_analyzer,
        (
            "Analyze this study image carefully. Extract all readable text, "
            "headings, diagrams, labels, tables, formulas and important "
            "educational information. Explain visual information clearly. "
            "Do not invent missing text."
        )
    )

    if not extracted:
        raise ValueError("Could not extract useful information from this image.")

    return extracted


# =====================================
# 10. UNIVERSAL FILE EXTRACTION
# =====================================

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".txt",
    ".pptx",
    ".xlsx",
    ".csv",
    ".jpg",
    ".jpeg",
    ".png",
}


def extract_file_text(file_path, filename=None, image_analyzer=None):
    """
    Extract searchable content from any supported file.

    Parameters:
        file_path:
            Temporary or permanent path to the uploaded file.

        filename:
            Original filename, used to identify the file extension.

        image_analyzer:
            Optional Gemini vision callback.

    Returns:
        Extracted text as a string.
    """

    import os

    actual_filename = filename or file_path
    extension = os.path.splitext(actual_filename)[1].lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format: {extension or 'unknown'}. "
            "Supported formats: PDF, DOCX, TXT, PPTX, XLSX, CSV, "
            "JPG, JPEG and PNG."
        )

    print(f"EXTRACTING FILE: {actual_filename}")

    if extension == ".pdf":
        extracted = extract_pdf_text(file_path, image_analyzer)

    elif extension == ".docx":
        extracted = extract_docx_text(file_path)

    elif extension == ".txt":
        extracted = extract_txt_text(file_path)

    elif extension == ".pptx":
        extracted = extract_pptx_text(file_path, image_analyzer)

    elif extension == ".xlsx":
        extracted = extract_xlsx_text(file_path)

    elif extension == ".csv":
        extracted = extract_csv_text(file_path)

    elif extension in {".jpg", ".jpeg", ".png"}:
        extracted = extract_image_text(file_path, image_analyzer)

    else:
        extracted = ""

    if not extracted.strip():
        raise ValueError(
            f"No readable content could be extracted from {actual_filename}."
        )

    print(
        f"EXTRACTION COMPLETE: {actual_filename} | "
        f"CHARACTERS: {len(extracted)}"
    )

    return extracted


# =====================================
# 11. BACKWARD-COMPATIBLE PDF FUNCTION
# =====================================

def extract_pdf_text_only(file_path):
    """Extract selectable PDF text without image analysis."""

    return extract_pdf_text(file_path)


# =====================================
# 12. SPLIT TEXT INTO CHUNKS
# =====================================

def _split_long_piece(piece, size):
    """Split long text on word boundaries."""

    words = piece.split(" ")
    parts = []
    current = ""

    for word in words:

        if current and len(current) + len(word) + 1 > size:
            parts.append(current)
            current = word

        else:
            current = f"{current} {word}".strip()

    if current:
        parts.append(current)

    return parts


def split_into_chunks(
    text,
    chunk_size=CHUNK_SIZE,
    overlap=CHUNK_OVERLAP
):
    """Split text into overlapping, sentence-aware chunks."""

    if not text or not text.strip():
        return []

    pieces = []

    for paragraph in re.split(r"\n\s*\n", text):

        paragraph = re.sub(r"\s+", " ", paragraph).strip()

        if not paragraph:
            continue

        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):

            sentence = sentence.strip()

            if not sentence:
                continue

            if len(sentence) > chunk_size:
                pieces.extend(
                    _split_long_piece(sentence, chunk_size)
                )
            else:
                pieces.append(sentence)

    chunks = []
    current = []
    current_length = 0

    for piece in pieces:

        if current and current_length + len(piece) + 1 > chunk_size:

            chunks.append(" ".join(current))

            carry = []
            carry_length = 0

            for old_piece in reversed(current):

                if carry_length + len(old_piece) > overlap:
                    break

                carry.insert(0, old_piece)
                carry_length += len(old_piece) + 1

            current = carry
            current_length = carry_length

        current.append(piece)
        current_length += len(piece) + 1

    if current:

        last_chunk = " ".join(current)

        if not chunks or last_chunk not in chunks[-1]:
            chunks.append(last_chunk)

    return chunks


# =====================================
# 13. WORD CLEANING
# =====================================

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "am",
    "of", "in", "on", "at", "to", "for", "from", "by", "with", "about",
    "and", "or", "but", "if", "so", "as", "than", "then",
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "do", "does", "did", "can", "could", "will", "would", "should", "shall",
    "may", "might", "has", "have", "had",
    "i", "me", "my", "you", "your", "we", "our", "it", "its", "this", "that",
    "these", "those", "there", "here",
    "tell", "explain", "describe", "define", "give", "show", "please",
    "pdf", "document", "file", "uploaded", "notes", "text", "paper",
    "mean", "means", "meaning", "know", "need", "want",
}

ABBREVIATIONS = {
    "ai": ["artificial", "intelligence"],
    "ml": ["machine", "learning"],
    "dl": ["deep", "learning"],
    "nlp": ["natural", "language", "processing"],
    "cv": ["computer", "vision"],
    "llm": ["large", "language", "model"],
    "llms": ["large", "language", "model"],
}


def _stem(word):
    """Simple word stemmer."""

    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"

    if len(word) > 6 and word.endswith("ing"):
        return word[:-3]

    if len(word) > 5 and word.endswith("ed"):
        return word[:-2]

    if len(word) > 5 and word.endswith("es"):
        return word[:-2]

    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]

    return word


def tokenize(text, remove_stop_words=False):
    """Convert text into cleaned, stemmed search tokens."""

    raw_words = re.findall(r"[a-z0-9]+", text.lower())

    tokens = []

    for word in raw_words:

        if remove_stop_words and word in STOP_WORDS:
            continue

        tokens.append(_stem(word))

        for full_word in ABBREVIATIONS.get(word, []):
            tokens.append(_stem(full_word))

    joined = " ".join(raw_words)

    for short, full in ABBREVIATIONS.items():

        if short.endswith("s"):
            continue

        if " ".join(full) in joined:
            tokens.append(_stem(short))

    return tokens


# =====================================
# 14. BUILD THE SEARCH INDEX
# =====================================

def get_embeddings(texts):
    """Get optional embeddings from Ollama."""

    try:

        response = requests.post(
            OLLAMA_EMBED_URL,
            json={
                "model": EMBED_MODEL,
                "input": texts
            },
            timeout=120
        )

        if response.status_code != 200:
            return None

        vectors = response.json().get("embeddings")

        if not vectors or len(vectors) != len(texts):
            return None

        return vectors

    except Exception:
        return None


def build_index(chunks):
    """Build BM25 and optional embedding search index."""

    tokenized = [tokenize(chunk) for chunk in chunks]

    document_frequency = Counter()

    for tokens in tokenized:
        document_frequency.update(set(tokens))

    total_length = sum(len(tokens) for tokens in tokenized)

    index = {
        "tokens": tokenized,
        "term_counts": [
            Counter(tokens)
            for tokens in tokenized
        ],
        "doc_freq": document_frequency,
        "avg_length": (
            total_length / len(tokenized)
            if tokenized else 0
        ),
        "embeddings": None,
    }

    if chunks:

        index["embeddings"] = get_embeddings(
            ["search_document: " + chunk for chunk in chunks]
        )

    if index["embeddings"]:

        print(f"EMBEDDINGS: ready ({EMBED_MODEL})")

    else:

        print(
            "EMBEDDINGS: not available -> using keyword search only. "
            f"Optional: ollama pull {EMBED_MODEL}"
        )

    return index


# =====================================
# 15. BROAD QUESTION DETECTION
# =====================================

BROAD_PATTERNS = [
    r"\bsummar(y|ise|ize|ies|ising|izing)\b",
    r"\boverview\b",
    r"\boutline\b",
    r"\btl;?dr\b",
    r"\bmain (topics?|points?|ideas?|themes?|subjects?|concepts?)\b",
    r"\bkey (topics?|points?|ideas?|themes?|concepts?|takeaways?)\b",
    r"\btopics? (are )?(covered|discussed|included|explained)\b",
    r"\bwhat (is|are|was) (this|the|my|these) "
    r"(pdf|document|file|notes|text|paper|material|study material|content)s?\b"
    r".*\b(about|on|cover|contain)",
    r"\bwhat does (this|the|my) "
    r"(pdf|document|file|notes|text|paper|material) "
    r"(say|cover|contain|talk about|discuss)\b",
    r"\b(explain|describe|tell me about|go through|walk me through) "
    r"(this|the|my|whole|entire) "
    r"(whole |entire )?"
    r"(pdf|document|file|notes|text|paper|material|content)\b",
    r"\bwhat('s| is) in (this|the|my) (pdf|document|file|notes)\b",
    r"\bwhat('s| is| are) (it|this|that|these|those) (all )?about\b",
    r"\bwhat (does|do) (it|this|that) "
    r"(say|cover|contain|talk about|discuss)\b",
]


def is_broad_question(question):
    """Detect questions asking about the whole document."""

    q = question.lower()

    return any(
        re.search(pattern, q)
        for pattern in BROAD_PATTERNS
    )


# =====================================
# 16. BM25 SCORING
# =====================================

def _bm25_scores(question, index):
    """Calculate keyword relevance scores."""

    query_terms = set(
        tokenize(question, remove_stop_words=True)
    )

    number_of_chunks = len(index["tokens"])
    scores = [0.0] * number_of_chunks

    if not query_terms or number_of_chunks == 0:
        return scores

    k1, b = 1.5, 0.75

    for term in query_terms:

        document_frequency = index["doc_freq"].get(term, 0)

        if document_frequency == 0:
            continue

        idf = math.log(
            1 + (
                number_of_chunks - document_frequency + 0.5
            ) / (document_frequency + 0.5)
        )

        for i in range(number_of_chunks):

            frequency = index["term_counts"][i].get(term, 0)

            if frequency == 0:
                continue

            length = len(index["tokens"][i])

            average_length = index["avg_length"]

            if average_length <= 0:
                continue

            normaliser = (
                1 - b + b * (length / average_length)
            )

            scores[i] += (
                idf
                * (frequency * (k1 + 1))
                / (frequency + k1 * normaliser)
            )

    return scores


# =====================================
# 17. EMBEDDING SCORING
# =====================================

def _cosine(a, b):

    dot = sum(x * y for x, y in zip(a, b))

    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot / (norm_a * norm_b)


def _embedding_scores(question, index):
    """Calculate meaning-based relevance scores."""

    if not index.get("embeddings"):
        return None

    question_vector = get_embeddings(
        ["search_query: " + question]
    )

    if not question_vector:
        return None

    return [
        _cosine(question_vector[0], vector)
        for vector in index["embeddings"]
    ]


def _rank(scores):
    """Return chunk positions from highest score to lowest."""

    return sorted(
        range(len(scores)),
        key=lambda i: scores[i],
        reverse=True
    )


# =====================================
# 18. OVERVIEW CONTEXT
# =====================================

def _overview_chunks(chunks, max_chars=MAX_CONTEXT_CHARS):
    """Select chunks across the entire document for summaries."""

    if not chunks:
        return []

    total = sum(len(chunk) for chunk in chunks)

    if total <= max_chars:
        return list(chunks)

    how_many = max(
        2,
        max_chars // max(1, (total // len(chunks)))
    )

    how_many = min(how_many, len(chunks))

    if how_many >= len(chunks):
        return list(chunks)

    step = (len(chunks) - 1) / (how_many - 1)

    positions = sorted({
        round(i * step)
        for i in range(how_many)
    })

    result = []
    used = 0

    for position in positions:

        chunk = chunks[position]

        if used + len(chunk) > max_chars and result:
            break

        result.append(chunk)
        used += len(chunk)

    return result


# =====================================
# 19. RETRIEVE RELEVANT CHUNKS
# =====================================

def retrieve_relevant_chunks(
    question,
    chunks,
    index=None,
    top_k=TOP_K,
    max_chars=MAX_CONTEXT_CHARS
):
    """
    Retrieve relevant chunks in their original document order.

    Works with both BM25 and optional Ollama embeddings.
    """

    if not chunks:
        return []

    if is_broad_question(question):
        return _overview_chunks(chunks, max_chars)

    if index is None:
        index = build_index(chunks)

    if not set(tokenize(question, remove_stop_words=True)):
        return _overview_chunks(chunks, max_chars)

    keyword_scores = _bm25_scores(question, index)

    embedding_scores = _embedding_scores(question, index)

    candidates = {}

    keyword_ranking = [
        i
        for i in _rank(keyword_scores)
        if keyword_scores[i] > 0
    ]

    if embedding_scores is None:

        selected = keyword_ranking[:top_k]

    else:

        embedding_ranking = _rank(embedding_scores)

        # Reciprocal Rank Fusion.
        for position, i in enumerate(keyword_ranking):

            candidates[i] = (
                candidates.get(i, 0)
                + 1 / (60 + position)
            )

        for position, i in enumerate(embedding_ranking[:top_k * 2]):

            if embedding_scores[i] >= 0.35:

                candidates[i] = (
                    candidates.get(i, 0)
                    + 1 / (60 + position)
                )

        selected = sorted(
            candidates,
            key=candidates.get,
            reverse=True
        )[:top_k]

    # Restore original document order.
    selected = sorted(selected)

    result = []
    used = 0

    for i in selected:

        chunk = chunks[i]

        if used + len(chunk) > max_chars and result:
            break

        result.append(chunk)
        used += len(chunk)

    return result


# =====================================
# 20. TEST RAG
# Run: python rag.py
# =====================================

if __name__ == "__main__":

    sample_text = """
    Artificial Intelligence is a branch of computer science.
    It enables machines to perform tasks that normally require human intelligence.
    AI is used in healthcare, education, banking and transportation.

    Machine Learning is a subfield of Artificial Intelligence.
    It lets computers learn patterns from data.
    """

    chunks = split_into_chunks(sample_text)

    index = build_index(chunks)

    print("CHUNKS:", len(chunks))

    questions = [
        "What is Artificial Intelligence?",
        "What is Machine Learning?",
        "Give me a summary.",
        "What is photosynthesis?"
    ]

    for question in questions:

        results = retrieve_relevant_chunks(
            question,
            chunks,
            index
        )

        print("\nQuestion:", question)
        print("Chunks returned:", len(results))

        for result in results:
            print("  -", result[:100])
