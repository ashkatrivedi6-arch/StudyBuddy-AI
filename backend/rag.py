# =====================================
# STUDYBUDDY AI - RAG MODULE (FIXED)
# =====================================
# What this file does:
#   1. extract_pdf_text()          -> reads the text from every PDF page
#   2. split_into_chunks()         -> cuts the text into overlapping pieces
#   3. build_index()               -> prepares the chunks for searching
#   4. retrieve_relevant_chunks()  -> finds the pieces that answer a question
#
# Searching works in two layers:
#   - KEYWORD search (BM25)  : always works, needs nothing extra.
#   - EMBEDDING search       : smarter "meaning" search. Used automatically
#                              if you ran:  ollama pull nomic-embed-text
#     If the embedding model is missing, the app silently falls back
#     to keyword search, so nothing breaks.
# =====================================

import math
import re
from collections import Counter

import requests
from pypdf import PdfReader


# ---------- SETTINGS (you can change these) ----------
OLLAMA_EMBED_URL = "http://localhost:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"

CHUNK_SIZE = 800          # target characters per chunk
CHUNK_OVERLAP = 150       # characters shared between neighbouring chunks
TOP_K = 4                 # how many chunks to send for a normal question
MAX_CONTEXT_CHARS = 9000  # most text we ever send to Llama (about 2,300 tokens)


# =====================================
# 1. EXTRACT TEXT FROM PDF
# =====================================
def _clean_page_text(text):
    """Tidy the text of ONE page without losing any words."""

    # Windows / old-Mac line endings -> normal "\n"
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove invisible junk characters that PDFs often contain
    text = text.replace("\x00", "").replace("\u00ad", "").replace("\ufeff", "")

    # Some PDFs store bullet points as odd symbols (for example \x7f)
    text = text.replace("\x7f", "\u2022 ")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)

    # Join words that were split by a hyphen at the end of a line:
    # "learn-\ning" -> "learning"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

    # A single line break inside a sentence is not a real paragraph break.
    # Turn it into a space. Real paragraph breaks (blank lines) are kept.
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)

    # Squeeze repeated spaces / tabs
    text = re.sub(r"[ \t\u00a0]+", " ", text)

    # Squeeze 3+ blank lines into one blank line
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def extract_pdf_text(file_path):
    """
    Read every page of the PDF and return all text as one string.
    Returns "" if the PDF has no readable text (for example a scanned PDF).
    """

    reader = PdfReader(file_path)

    # Some PDFs are "encrypted" with an empty password. Try to open them.
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("This PDF is password protected.")

    pages_text = []

    for page_number, page in enumerate(reader.pages, start=1):

        try:
            page_text = page.extract_text() or ""
        except Exception as error:
            # One broken page must not destroy the whole upload
            print(f"WARNING: could not read page {page_number}: {error}")
            page_text = ""

        page_text = _clean_page_text(page_text)

        # Empty page (blank page, or an image only page) -> skip it
        if page_text:
            pages_text.append(page_text)

    print(f"PDF PAGES: {len(reader.pages)} | PAGES WITH TEXT: {len(pages_text)}")

    return "\n\n".join(pages_text)


# =====================================
# 2. SPLIT TEXT INTO CHUNKS
# =====================================
def _split_long_piece(piece, size):
    """Split a very long piece (no punctuation at all) on word boundaries."""

    words = piece.split(" ")
    parts, current = [], ""

    for word in words:
        if current and len(current) + len(word) + 1 > size:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()

    if current:
        parts.append(current)

    return parts


def split_into_chunks(text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """
    Cut the text into chunks of about `chunk_size` characters.
      - Chunks end at sentence boundaries, so sentences are not cut in half.
      - Neighbouring chunks overlap, so context between sentences is kept.
      - Every piece of the text ends up in at least one chunk.
    """

    if not text or not text.strip():
        return []

    # Step A: break the text into sentence-sized pieces.
    # Paragraph breaks (blank lines) are also treated as boundaries,
    # which helps with headings and bullet points that have no full stop.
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
                pieces.extend(_split_long_piece(sentence, chunk_size))
            else:
                pieces.append(sentence)

    # Step B: glue pieces together until the chunk is "full"
    chunks = []
    current = []
    current_length = 0

    for piece in pieces:

        if current and current_length + len(piece) + 1 > chunk_size:

            chunks.append(" ".join(current))

            # Start the next chunk with the last few sentences of this one
            # (the overlap), so related sentences stay together.
            carry, carry_length = [], 0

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

        # Do not add a last chunk that only repeats the previous overlap
        if not chunks or last_chunk not in chunks[-1]:
            chunks.append(last_chunk)

    return chunks


# =====================================
# 3. WORD CLEANING (for keyword search)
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

# Short forms -> full words (both directions are searched)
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
    """Very small stemmer: learning/learns/learned -> learn."""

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
    """Turn text into a list of cleaned, stemmed words."""

    raw_words = re.findall(r"[a-z0-9]+", text.lower())

    tokens = []

    for word in raw_words:

        if remove_stop_words and word in STOP_WORDS:
            continue

        tokens.append(_stem(word))

        # "AI" also searches "artificial intelligence"
        for full_word in ABBREVIATIONS.get(word, []):
            tokens.append(_stem(full_word))

    # Full phrase "artificial intelligence" also searches "ai"
    joined = " ".join(raw_words)

    for short, full in ABBREVIATIONS.items():
        if short.endswith("s"):
            continue
        if " ".join(full) in joined:
            tokens.append(_stem(short))

    return tokens


# =====================================
# 4. BUILD THE SEARCH INDEX
# =====================================
def get_embeddings(texts):
    """
    Ask Ollama for embeddings (number-lists that capture meaning).
    Returns a list of vectors, or None if the embedding model is not available.
    """

    try:
        response = requests.post(
            OLLAMA_EMBED_URL,
            json={"model": EMBED_MODEL, "input": texts},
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
    """
    Prepare chunks for searching. Call this ONCE after upload.
    The returned dictionary is stored by app.py and reused for every question.
    """

    tokenized = [tokenize(chunk) for chunk in chunks]

    document_frequency = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))

    total_length = sum(len(tokens) for tokens in tokenized)

    index = {
        "tokens": tokenized,
        "term_counts": [Counter(tokens) for tokens in tokenized],
        "doc_freq": document_frequency,
        "avg_length": (total_length / len(tokenized)) if tokenized else 0,
        "embeddings": None,
    }

    # Try the smarter embedding search (optional)
    # nomic-embed-text works best when documents are labelled like this
    index["embeddings"] = get_embeddings(["search_document: " + c for c in chunks])

    if index["embeddings"]:
        print(f"EMBEDDINGS: ready ({EMBED_MODEL})")
    else:
        print(f"EMBEDDINGS: not available -> using keyword search only "
              f"(optional: run 'ollama pull {EMBED_MODEL}')")

    return index


# =====================================
# 5. QUESTION TYPE: BROAD OR SPECIFIC?
# =====================================
BROAD_PATTERNS = [
    r"\bsummar(y|ise|ize|ies|ising|izing)\b",
    r"\boverview\b",
    r"\boutline\b",
    r"\btl;?dr\b",
    r"\bmain (topics?|points?|ideas?|themes?|subjects?|concepts?)\b",
    r"\bkey (topics?|points?|ideas?|themes?|concepts?|takeaways?)\b",
    r"\btopics? (are )?(covered|discussed|included|explained)\b",
    r"\bwhat (is|are|was) (this|the|my|these) (pdf|document|file|notes|text|paper|material|study material|content)s?\b.*\b(about|on|cover|contain)",
    r"\bwhat does (this|the|my) (pdf|document|file|notes|text|paper|material) (say|cover|contain|talk about|discuss)\b",
    r"\b(explain|describe|tell me about|go through|walk me through) (this|the|my|whole|entire) (whole |entire )?(pdf|document|file|notes|text|paper|material|content)\b",
    r"\bwhat('s| is) in (this|the|my) (pdf|document|file|notes)\b",
    r"\bwhat('s| is| are) (it|this|that|these|those) (all )?about\b",
    r"\bwhat (does|do) (it|this|that) (say|cover|contain|talk about|discuss)\b",
]


def is_broad_question(question):
    """True for questions about the WHOLE document (summary, topics, ...)."""

    q = question.lower()

    return any(re.search(pattern, q) for pattern in BROAD_PATTERNS)


# =====================================
# 6. SCORING
# =====================================
def _bm25_scores(question, index):
    """Keyword relevance of every chunk (higher = better)."""

    query_terms = set(tokenize(question, remove_stop_words=True))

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
            1 + (number_of_chunks - document_frequency + 0.5)
            / (document_frequency + 0.5)
        )

        for i in range(number_of_chunks):

            frequency = index["term_counts"][i].get(term, 0)

            if frequency == 0:
                continue

            length = len(index["tokens"][i])

            normaliser = 1 - b + b * (length / index["avg_length"])

            scores[i] += idf * (frequency * (k1 + 1)) / (frequency + k1 * normaliser)

    return scores


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot / (norm_a * norm_b)


def _embedding_scores(question, index):
    """Meaning-based relevance of every chunk, or None if unavailable."""

    if not index.get("embeddings"):
        return None

    question_vector = get_embeddings(["search_query: " + question])

    if not question_vector:
        return None

    return [_cosine(question_vector[0], v) for v in index["embeddings"]]


def _rank(scores):
    """Chunk numbers sorted from best to worst."""
    return sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)


# =====================================
# 7. OVERVIEW CONTEXT (for broad questions)
# =====================================
def _overview_chunks(chunks, max_chars=MAX_CONTEXT_CHARS):
    """
    For "summary" style questions the WHOLE document is relevant.
      - Short document  -> return every chunk, in order.
      - Long document   -> return chunks spread evenly from start to end
                           (always including the first and last).
    """

    total = sum(len(c) for c in chunks)

    if total <= max_chars:
        return list(chunks)

    how_many = max(2, max_chars // max(1, (total // len(chunks))))
    how_many = min(how_many, len(chunks))

    if how_many >= len(chunks):
        return list(chunks)

    step = (len(chunks) - 1) / (how_many - 1)
    positions = sorted({round(i * step) for i in range(how_many)})

    return [chunks[p] for p in positions]


# =====================================
# 8. RETRIEVE RELEVANT CHUNKS
# =====================================
def retrieve_relevant_chunks(question, chunks, index=None,
                             top_k=TOP_K, max_chars=MAX_CONTEXT_CHARS):
    """
    Return the chunks that help answer `question`, in the order they appear
    in the PDF.

    Returns [] ONLY when nothing in the PDF relates to the question.
    """

    if not chunks:
        return []

    # Broad questions: the whole document is the answer
    if is_broad_question(question):
        return _overview_chunks(chunks, max_chars)

    if index is None:
        index = build_index(chunks)

    # A question with no real search words (for example "what is this?")
    # is really asking about the whole document.
    if not set(tokenize(question, remove_stop_words=True)):
        return _overview_chunks(chunks, max_chars)

    keyword_scores = _bm25_scores(question, index)
    embedding_scores = _embedding_scores(question, index)

    candidates = {}

    # Chunks that share real words with the question
    keyword_ranking = [i for i in _rank(keyword_scores) if keyword_scores[i] > 0]

    if embedding_scores is None:

        # Keyword search only
        selected = keyword_ranking[:top_k]

    else:

        # Combine keyword rank + meaning rank (Reciprocal Rank Fusion)
        embedding_ranking = _rank(embedding_scores)

        for position, i in enumerate(keyword_ranking):
            candidates[i] = candidates.get(i, 0) + 1 / (60 + position)

        for position, i in enumerate(embedding_ranking[:top_k * 2]):
            # Ignore chunks with almost no similarity to the question
            if embedding_scores[i] >= 0.35:
                candidates[i] = candidates.get(i, 0) + 1 / (60 + position)

        selected = sorted(candidates, key=candidates.get, reverse=True)[:top_k]

    # Keep the PDF's original order, and respect the size limit
    selected = sorted(selected)

    result, used = [], 0

    for i in selected:
        if used + len(chunks[i]) > max_chars and result:
            break
        result.append(chunks[i])
        used += len(chunks[i])

    return result


# =====================================
# 9. TEST RAG  (run:  python rag.py)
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

    for q in ["What is Artificial Intelligence?",
              "What is Machine Learning?",
              "Give me a summary.",
              "What is photosynthesis?"]:

        results = retrieve_relevant_chunks(q, chunks, index)

        print("\nQuestion:", q)
        print("Chunks returned:", len(results))

        for r in results:
            print("  -", r[:100])