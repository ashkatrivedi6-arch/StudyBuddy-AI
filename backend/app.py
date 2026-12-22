
# =====================================
# STUDYBUDDY AI - FLASK BACKEND
# WITH GEMINI + SMART AI AGENT
# =====================================

import os
import tempfile
import threading

from dotenv import load_dotenv
from google import genai
from google.genai import types

from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge

from rag import (
    extract_pdf_text,
    split_into_chunks,
    build_index,
    retrieve_relevant_chunks,
    is_broad_question
)

from agent import StudyAgent
from tools import build_tools


# =====================================
# 1. CONFIGURATION
# =====================================

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_NAME = "gemini-3.5-flash-lite"

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

app = Flask(__name__)
CORS(app)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

PDF_CONTEXT_WINDOW = 8192

print("LOADED RAG FILE:", __import__("rag").__file__)


# =====================================
# 2. SHARED PDF STATE
# =====================================

document_chunks = []
document_index = None
document_name = ""
document_text = ""

pdf_lock = threading.Lock()


# =====================================
# 3. GENERATE GEMINI RESPONSE
# =====================================

def generate_ai_response(
    prompt,
    system_prompt=None,
    options=None,
    examples=None,
    response_format=None
):

    if client is None:
        raise RuntimeError(
            "Gemini API key not found. Check your .env file."
        )

    full_prompt = ""

    if examples:

        full_prompt += (
            "Here are examples of the expected answer style:\n\n"
        )

        for example_question, example_answer in examples:

            full_prompt += (
                f"Student question:\n{example_question}\n\n"
                f"Expected answer:\n{example_answer}\n\n"
                "---\n\n"
            )

    full_prompt += prompt

    config_options = {}

    if system_prompt:
        config_options["system_instruction"] = system_prompt

    if options:

        if "temperature" in options:
            config_options["temperature"] = options["temperature"]

        if "num_predict" in options:
            config_options["max_output_tokens"] = options["num_predict"]

        if options.get("stop"):
            config_options["stop_sequences"] = options["stop"][:5]

    # Gemini structured JSON output for agent routing
    if response_format == "json":
        config_options["response_mime_type"] = "application/json"

    config = types.GenerateContentConfig(**config_options)

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=full_prompt,
        config=config
    )

    if not response.text:
        raise RuntimeError(
            "Gemini returned an empty response. Please try again."
        )

    return response.text.strip()


# =====================================
# 4. PDF QUESTION ANSWERING
# =====================================

PDF_SYSTEM_PROMPT = """You are StudyBuddy AI. You answer questions about a PDF the student uploaded.

RULES:
1. Use ONLY facts written in the PDF EXCERPTS. Never use outside knowledge.
2. Use only the sentences that directly answer the question.
3. NEVER write your own analogies, stories or examples.
4. NEVER connect two things unless the PDF connects them.
5. If the excerpts do not contain the answer, reply:
   "The uploaded PDF does not contain information about this."
6. Use simple English.
7. Say "the PDF" or "your notes". Never say "excerpt" or "context".
8. Stop as soon as the question is answered.
"""

PROMPT_VERSION = "v11-gemini-agent"

PDF_EXAMPLES = [
    (
        "PDF EXCERPTS:\nPhotosynthesis is the process plants use to make "
        "food from sunlight. It happens in the leaves.\n\n"
        "STUDENT QUESTION:\nWhat is photosynthesis?",
        "According to your notes, photosynthesis is the process plants "
        "use to make food from sunlight. It happens in the leaves."
    ),
    (
        "PDF EXCERPTS:\nPhotosynthesis is the process plants use to make "
        "food from sunlight.\n\n"
        "STUDENT QUESTION:\nWhat is gravity?",
        "The uploaded PDF does not contain information about this."
    ),
]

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

    cut_at = len(text)

    for phrase in FILLER_STARTS:

        position = text.find(phrase)

        if position != -1:
            cut_at = min(cut_at, position)

    text = text[:cut_at]

    lines = text.strip().split("\n")

    if lines and lines[0].lower().startswith("let's look at"):
        lines = lines[1:]

    text = "\n".join(lines).strip()

    return text.rstrip(": \n")


def answer_pdf_question(question, chunks, broad, whole_document):

    context = "\n\n---\n\n".join(chunks)

    if broad:

        if whole_document:

            task = (
                "The student asked about the WHOLE document. "
                "Explain what the document is about and mention "
                "its main topics."
            )

        else:

            task = (
                "The student asked about the WHOLE document. "
                "These excerpts are selected from across the document. "
                "Explain what the document is about and its main topics."
            )

    else:

        task = (
            "Answer the student's question using ONLY the PDF excerpts. "
            "Add no analogies or outside examples. "
            "Use at most 4 sentences."
        )

    prompt = f"""{task}

PDF EXCERPTS:
{context}

STUDENT QUESTION:
{question}

REMINDER: Use only facts written in the PDF."""

    answer = generate_ai_response(
        prompt,
        system_prompt=PDF_SYSTEM_PROMPT,
        examples=PDF_EXAMPLES,
        options={
            "temperature": 0.1,
            "num_predict": 350,
            "stop": FILLER_STARTS
        }
    )

    cleaned = clean_pdf_answer(answer)

    return cleaned if cleaned else answer


# =====================================
# 5. AGENT PDF HELPER FUNCTIONS
# =====================================

def agent_pdf_loaded():

    with pdf_lock:
        return bool(document_chunks)


def agent_pdf_retrieve(question):

    with pdf_lock:
        chunks = list(document_chunks)
        index = document_index

    if not chunks:
        return []

    return retrieve_relevant_chunks(
        question,
        chunks,
        index
    )


def agent_pdf_overview():

    with pdf_lock:
        chunks = list(document_chunks)
        index = document_index

    if not chunks:
        return []

    return retrieve_relevant_chunks(
        "Give me a summary of this document.",
        chunks,
        index
    )


def agent_pdf_answer(question):

    with pdf_lock:
        chunks = list(document_chunks)
        index = document_index

    if not chunks:
        return "Please upload a PDF first."

    relevant_chunks = retrieve_relevant_chunks(
        question,
        chunks,
        index
    )

    if not relevant_chunks:

        return (
            "The uploaded PDF does not contain information about this. "
            "Try asking with different words."
        )

    broad = is_broad_question(question)
    whole_document = len(relevant_chunks) == len(chunks)

    return answer_pdf_question(
        question,
        relevant_chunks,
        broad,
        whole_document
    )


def agent_pdf_has_match(question):

    if not agent_pdf_loaded():
        return False

    if is_broad_question(question):
        return True

    return bool(agent_pdf_retrieve(question))


def agent_pdf_preview():

    with pdf_lock:
        text = document_text

    if not text:
        return "No PDF uploaded."

    return text[:1200]


# =====================================
# 6. BUILD SMART ASSISTANT AGENT
# =====================================

agent_tools = build_tools(
    llm=generate_ai_response,
    pdf_loaded=agent_pdf_loaded,
    pdf_retrieve=agent_pdf_retrieve,
    pdf_overview=agent_pdf_overview,
    pdf_answer=agent_pdf_answer
)

study_agent = StudyAgent(
    tools=agent_tools,
    llm=generate_ai_response,
    pdf_loaded=agent_pdf_loaded,
    pdf_has_match=agent_pdf_has_match,
    pdf_preview=agent_pdf_preview
)


# =====================================
# 7. HOME ROUTE
# =====================================

@app.route("/")
def home():

    return jsonify({
        "message": "Welcome to StudyBuddy AI!",
        "status": "Running",
        "model": MODEL_NAME,
        "agent": "Enabled",
        "tools": len(agent_tools),
        "version": "pdf-rag-" + PROMPT_VERSION
    })


# =====================================
# 8. NORMAL CHAT ROUTE
# =====================================

@app.route("/chat", methods=["POST"])
def chat():

    data = request.get_json(silent=True) or {}

    user_message = data.get("message", "").strip()
    feature = data.get("feature", "chat")

    if not user_message and feature != "summary":

        return jsonify({
            "error": "Input cannot be empty."
        }), 400

    try:

        # NORMAL AI CHAT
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

            if user_message:

                study_material = user_message
                source = "manually entered study material"

            else:

                with pdf_lock:
                    study_material = document_text
                    pdf_filename = document_name

                if not study_material.strip():

                    return jsonify({
                        "error": (
                            "Please upload a PDF first or "
                            "enter your study material."
                        )
                    }), 400

                source = f"uploaded PDF: {pdf_filename}"

            print("---- AI SUMMARY ----")
            print("SUMMARY SOURCE:", source)
            print("MATERIAL LENGTH:", len(study_material))

            prompt = f"""
You are StudyBuddy AI, an intelligent study assistant.

Create a clear, accurate and student-friendly summary
of the following study material.

RULES:
1. Cover all important topics.
2. Use simple English.
3. Organize the summary using suitable headings.
4. Use bullet points for important information.
5. Include important definitions and examples from the material.
6. Do not add unrelated outside information.
7. Keep the summary concise but informative.

STUDY MATERIAL:
{study_material}

Create the summary now.
"""

            response = generate_ai_response(
                prompt,
                options={
                    "temperature": 0.3,
                    "num_predict": 1500
                }
            )

        # QUIZ GENERATOR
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
                        "information about this. Try asking with "
                        "different words, or ask "
                        "\"What is this PDF about?\""
                    )
                })

            broad = is_broad_question(user_message)
            whole_document = len(relevant_chunks) == len(chunks)

            print("BROAD QUESTION:", broad)

            print(
                "CONTEXT SENT TO GEMINI (characters):",
                sum(len(c) for c in relevant_chunks)
            )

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

    except RuntimeError as error:

        print("GEMINI CONFIGURATION ERROR:", str(error))

        return jsonify({
            "error": str(error)
        }), 503

    except Exception as error:

        print("GEMINI API ERROR:", repr(error))

        return jsonify({
            "error": (
                "Unable to generate an AI response. "
                "Check your Gemini API key, internet connection, "
                "and API usage limits."
            )
        }), 502


# =====================================
# 9. SMART ASSISTANT AGENT ROUTE
# =====================================

@app.route("/agent", methods=["POST"])
def run_agent():

    data = request.get_json(silent=True) or {}

    user_message = data.get("message", "").strip()

    if not user_message:

        return jsonify({
            "error": "Please enter a message for the Smart Assistant."
        }), 400

    try:

        print("---- SMART ASSISTANT ----")
        print("STUDENT MESSAGE:", user_message)

        result = study_agent.run(user_message)

        print("AGENT TOOL:", result["tool"])
        print("AGENT METHOD:", result["how"])

        return jsonify({
            "feature": "agent",
            "response": result["response"],
            "tool": result["tool"],
            "label": result["label"],
            "how": result["how"]
        })

    except RuntimeError as error:

        print("AGENT CONFIGURATION ERROR:", str(error))

        return jsonify({
            "error": str(error)
        }), 503

    except Exception as error:

        print("AGENT ERROR:", repr(error))

        return jsonify({
            "error": (
                "The Smart Assistant could not complete this request. "
                "Please try again."
            )
        }), 502


# =====================================
# 10. PDF UPLOAD ROUTE
# =====================================

@app.route("/upload-pdf", methods=["POST"])
def upload_pdf():

    global document_chunks
    global document_index
    global document_name
    global document_text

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

        with pdf_lock:

            document_chunks = new_chunks
            document_index = new_index
            document_name = safe_filename
            document_text = extracted_text

        print("PDF UPLOAD SUCCESSFUL")
        print("EXTRACTED TEXT LENGTH:", len(extracted_text))
        print("TOTAL PDF CHUNKS:", len(new_chunks))

        return jsonify({
            "message": "PDF uploaded and processed successfully!",
            "filename": safe_filename,
            "chunks_created": len(new_chunks)
        })

    except ValueError as error:

        print("PDF PROCESSING ERROR:", error)

        return jsonify({
            "error": str(error)
        }), 400

    except Exception as error:

        print("PDF PROCESSING ERROR:", repr(error))

        return jsonify({
            "error": "Unable to process this PDF file."
        }), 500


# =====================================
# 11. FILE TOO BIG -> JSON ERROR
# =====================================

@app.errorhandler(RequestEntityTooLarge)
def file_too_large(error):

    return jsonify({
        "error": (
            "This PDF is too large. "
            "Please upload a file smaller than 10 MB."
        )
    }), 413


# =====================================
# 12. RUN FLASK SERVER
# =====================================

if __name__ == "__main__":

    app.run(
        debug=True,
        port=5001,
        use_reloader=False
    )
