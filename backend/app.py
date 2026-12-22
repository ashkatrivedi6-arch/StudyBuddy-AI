# =====================================
# STUDYBUDDY AI - FLASK BACKEND
# WITH LOCAL LLAMA 3.2
# =====================================

import os
import tempfile
import threading
import requests

from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge

from tools import summarizer, quiz_generator

from rag import (
    extract_pdf_text,
    split_into_chunks,
    build_index,
    retrieve_relevant_chunks,
    is_broad_question
)

print("LOADED RAG FILE:", __import__("rag").__file__)

app = Flask(__name__)
CORS(app)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "llama3.2"

# Llama needs a big enough "memory window" to read the PDF text.
# Ollama's default window is small and silently cuts long prompts.
PDF_CONTEXT_WINDOW = 8192

# ---------------------------------------------------
# SHARED PDF STATE
# The upload route WRITES these, the chat route READS them.
# They stay in memory until a new PDF is uploaded or the server restarts.
# ---------------------------------------------------
document_chunks = []
document_index = None
document_name = ""
pdf_lock = threading.Lock()


# 1. GENERATE AI RESPONSE
def generate_ai_response(prompt, system_prompt=None, options=None, examples=None):

    messages = []

    if system_prompt:
        messages.append({
            "role": "system",
            "content": system_prompt
        })

    # Example conversations (small models copy these very well)
    for example_question, example_answer in (examples or []):
        messages.append({"role": "user", "content": example_question})
        messages.append({"role": "assistant", "content": example_answer})

    messages.append({
        "role": "user",
        "content": prompt
    })

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False
    }

    if options:
        payload["options"] = options

    response = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=180
    )

    response.raise_for_status()

    result = response.json()

    return result["message"]["content"].strip()


# 2. PDF QUESTION ANSWERING
PDF_SYSTEM_PROMPT = """You are StudyBuddy AI. You answer questions about a PDF the student uploaded.

RULES:
1. Use ONLY facts written in the "PDF EXCERPTS". Never use outside knowledge.
2. Use only the sentences that directly answer the question. IGNORE all other parts of the excerpts.
3. NEVER write your own analogies, stories or examples. NEVER use phrases like "Think of it like", "Imagine", "For example", "Here's a simple way", "In other words".
4. NEVER connect two things unless one single sentence in the PDF connects them. Items in a list are separate from nearby paragraphs.
5. NEVER describe the PDF's format (like "multiple-choice") unless the text says so.
6. If the excerpts do not contain the answer, reply only: "The uploaded PDF does not contain information about this." You may add one sentence about what the PDF does cover.
7. Use simple English. Stop as soon as the question is answered.
8. Say "the PDF" or "your notes". Never say "excerpt" or "context".

EXAMPLE (a different PDF, only to show the style)
Excerpts: "Photosynthesis is the process plants use to make food from sunlight. It happens in the leaves. Examples of plants: roses, ferns."
Question: What is photosynthesis?
GOOD answer: "According to your notes, photosynthesis is the process plants use to make food from sunlight. It happens in the leaves."
BAD answer: any answer that adds an analogy ("Think of it like a kitchen..."), or mentions roses and ferns when they were not asked about."""


PROMPT_VERSION = "v7-port5001"

# Two worked examples (about a DIFFERENT topic) shown to Llama as earlier chat turns.
PDF_EXAMPLES = [
    (
        "PDF EXCERPTS:\nPhotosynthesis is the process plants use to make food from "
        "sunlight. It happens in the leaves. Examples of plants: roses, ferns.\n\n"
        "STUDENT QUESTION:\nWhat is photosynthesis?",
        "According to your notes, photosynthesis is the process plants use to make "
        "food from sunlight. It happens in the leaves."
    ),
    (
        "PDF EXCERPTS:\nPhotosynthesis is the process plants use to make food from "
        "sunlight. It happens in the leaves.\n\n"
        "STUDENT QUESTION:\nWhat is gravity?",
        "The uploaded PDF does not contain information about this. "
        "It only talks about photosynthesis."
    ),
]


# Phrases that small models use to start their own analogies.
# Generation is stopped when Llama starts one of these, and any
# leftovers are trimmed from the final answer.
FILLER_STARTS = [
    "Here's a simple",
    "Here is a simple",
    "Imagine ",
    "Let's imagine",
    "Think of it",
    "Think of this",
    "That's basically",
    "In other words,",
]


def clean_pdf_answer(text):

    # Cut the answer at the first filler phrase
    cut_at = len(text)

    for phrase in FILLER_STARTS:
        position = text.find(phrase)
        if position != -1:
            cut_at = min(cut_at, position)

    text = text[:cut_at]

    # Remove an opening line like "Let's look at the PDF notes about ..."
    lines = text.strip().split("\n")

    if lines and lines[0].lower().startswith("let's look at"):
        lines = lines[1:]

    text = "\n".join(lines).strip()

    # Remove a dangling colon left by the cut
    text = text.rstrip(": \n")

    return text


def answer_pdf_question(question, chunks, broad, whole_document):

    context = "\n\n---\n\n".join(chunks)

    if broad:

        if whole_document:
            task = (
                "The student asked a question about the WHOLE document. "
                "The excerpts below contain the full document text. "
                "Explain what the document is about, and mention its main topics."
            )
        else:
            task = (
                "The student asked a question about the WHOLE document. "
                "The excerpts below are selected parts from across the document "
                "(it is long). Explain what the document is about and its main topics."
            )

    else:
        task = (
            "Answer the student's question using ONLY the sentences in the "
            "PDF excerpts that directly answer it. Ignore all other parts. "
            "Add no analogies, examples or extra explanation. "
            "Use at most 4 sentences."
        )

    prompt = f"""{task}

PDF EXCERPTS:
{context}

STUDENT QUESTION:
{question}

REMINDER: Use only facts written in the PDF. Add nothing of your own."""

    answer = generate_ai_response(
        prompt,
        system_prompt=PDF_SYSTEM_PROMPT,
        examples=PDF_EXAMPLES,
        options={
            "num_ctx": PDF_CONTEXT_WINDOW,
            "temperature": 0.1,
            "num_predict": 350,
            "stop": FILLER_STARTS
        }
    )

    cleaned = clean_pdf_answer(answer)

    # Never return an empty answer
    return cleaned if cleaned else answer


# 3. HOME ROUTE
@app.route("/")
def home():

    return jsonify({
        "message": "Welcome to StudyBuddy AI!",
        "status": "Running",
        "model": MODEL_NAME,
        "version": "pdf-rag-fixed-" + PROMPT_VERSION
    })


# 4. CHAT ROUTE
@app.route("/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    user_message = data.get("message", "").strip()
    feature = data.get("feature", "chat")

    if not user_message:

        return jsonify({
            "error": "Input cannot be empty."
        }), 400

    try:

        # AI CHAT
        if feature == "chat":

            prompt = f"""
You are StudyBuddy AI, a friendly study assistant.

Answer the student's question in simple English.
Explain difficult concepts clearly and use examples when helpful.

Student question:
{user_message}
"""

            response = generate_ai_response(prompt)

        # AI SUMMARIZER
        elif feature == "summary":

            prompt = f"""
You are StudyBuddy AI.

Create a clear and simple summary of the following study material.
Use headings and bullet points when helpful.
Keep the important information.

Study material:
{user_message}
"""

            response = generate_ai_response(prompt)

        # AI QUIZ GENERATOR
        elif feature == "quiz":

            prompt = f"""
You are StudyBuddy AI.

Create 5 multiple-choice questions about:
{user_message}

For each question:
- Give 4 options.
- Clearly mention the correct answer.
- Keep the language simple.
"""

            response = generate_ai_response(prompt)

        # PDF QUESTION ANSWERING
        elif feature == "pdf":

            # Take a snapshot of the shared state
            with pdf_lock:
                chunks = list(document_chunks)
                index = document_index

            print("---- PDF QUESTION ----")
            print("QUESTION:", user_message)
            print("TOTAL PDF CHUNKS:", len(chunks))
            print("PROMPT VERSION:", PROMPT_VERSION)

            if not chunks:

                return jsonify({
                    "error": "Please upload a PDF first."
                }), 400

            relevant_chunks = retrieve_relevant_chunks(
                user_message,
                chunks,
                index
            )

            print("RELEVANT CHUNKS:", len(relevant_chunks))

            if not relevant_chunks:

                return jsonify({
                    "feature": feature,
                    "response": (
                        "The uploaded PDF does not seem to contain "
                        "information about this. Try asking with different "
                        "words, or ask \"What is this PDF about?\" to see "
                        "what the PDF covers."
                    )
                })

            broad = is_broad_question(user_message)
            whole_document = len(relevant_chunks) == len(chunks)

            print("BROAD QUESTION:", broad)
            print("CONTEXT SENT TO LLAMA (characters):",
                  sum(len(c) for c in relevant_chunks))

            response = answer_pdf_question(
                user_message,
                relevant_chunks,
                broad,
                whole_document
            )

        else:

            return jsonify({
                "error": "Invalid feature selected."
            }), 400

        return jsonify({
            "feature": feature,
            "response": response
        })

    except requests.exceptions.ConnectionError:

        return jsonify({
            "error": "Cannot connect to Ollama. Please make sure Ollama is running."
        }), 503

    except requests.exceptions.Timeout:

        return jsonify({
            "error": "The AI is taking too long to respond. Please try again."
        }), 504

    except requests.exceptions.HTTPError as error:

        status = error.response.status_code if error.response is not None else 0

        print("OLLAMA HTTP ERROR:", error)

        if status == 404:
            message = (
                f"The model '{MODEL_NAME}' was not found in Ollama. "
                f"Run this in a terminal:  ollama pull {MODEL_NAME}"
            )
        else:
            message = "Ollama returned an error. Please check the Ollama window."

        return jsonify({"error": message}), 502

    except requests.exceptions.RequestException:

        return jsonify({
            "error": "Unable to generate an AI response."
        }), 500

    except Exception as error:

        # Any other bug: show a JSON error (not an HTML page) and log it
        print("UNEXPECTED CHAT ERROR:", repr(error))

        return jsonify({
            "error": "Something went wrong on the server. Check the Flask terminal."
        }), 500


# 5. PDF UPLOAD ROUTE
@app.route("/upload-pdf", methods=["POST"])
def upload_pdf():

    global document_chunks, document_index, document_name

    if "file" not in request.files:

        return jsonify({
            "error": "Please select a PDF file."
        }), 400

    pdf_file = request.files["file"]

    if not pdf_file.filename:

        return jsonify({
            "error": "No file selected."
        }), 400

    if not pdf_file.filename.lower().endswith(".pdf"):

        return jsonify({
            "error": "Only PDF files are allowed."
        }), 400

    safe_filename = secure_filename(pdf_file.filename) or "uploaded.pdf"

    try:

        with tempfile.TemporaryDirectory() as temp_dir:

            file_path = os.path.join(temp_dir, safe_filename)

            pdf_file.save(file_path)

            extracted_text = extract_pdf_text(file_path)

        if not extracted_text.strip():

            return jsonify({
                "error": (
                    "No readable text found in this PDF. "
                    "It may be a scanned or image-only PDF."
                )
            }), 400

        new_chunks = split_into_chunks(extracted_text)

        if not new_chunks:

            return jsonify({
                "error": "No readable text found in the PDF."
            }), 400

        new_index = build_index(new_chunks)

        # Replace the shared state in one step
        with pdf_lock:
            document_chunks = new_chunks
            document_index = new_index
            document_name = safe_filename

        print("PDF UPLOAD SUCCESSFUL")
        print("EXTRACTED TEXT LENGTH:", len(extracted_text))
        print("TOTAL PDF CHUNKS:", len(new_chunks))

        return jsonify({
            "message": "PDF uploaded and processed successfully!",
            "filename": safe_filename,
            "chunks_created": len(new_chunks)
        })

    except ValueError as error:

        # Example: password protected PDF
        print("PDF PROCESSING ERROR:", error)

        return jsonify({
            "error": str(error)
        }), 400

    except Exception as error:

        print("PDF PROCESSING ERROR:", repr(error))

        return jsonify({
            "error": "Unable to process this PDF file."
        }), 500


# 6. FILE TOO BIG -> JSON ERROR
@app.errorhandler(RequestEntityTooLarge)
def file_too_large(error):

    return jsonify({
        "error": "This PDF is too large. Please upload a file smaller than 10 MB."
    }), 413


# 7. RUN FLASK SERVER
if __name__ == "__main__":

    app.run(
        debug=True,
        port=5001,
        use_reloader=False
    )