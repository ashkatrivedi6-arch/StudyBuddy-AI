
# =====================================
# STUDYBUDDY AI - FLASK BACKEND
# GEMINI + SMART AI AGENT + MULTI-FILE RAG
# SINGLE REQUEST: FILES + MESSAGE
# =====================================

import os
import tempfile
import threading
import logging

from dotenv import load_dotenv
from google import genai
from google.genai import types

from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge

from rag import (
    extract_file_text,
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

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("StudyBuddy")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_NAME = "gemini-3.5-flash-lite"

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

app = Flask(__name__)
CORS(app)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

PDF_CONTEXT_WINDOW = 8192
MAX_FILES_PER_UPLOAD = 10

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".txt",
    ".pptx",
    ".xlsx",
    ".csv",
    ".jpg",
    ".jpeg",
    ".png"
}

print("LOADED RAG FILE:", __import__("rag").__file__)


# =====================================
# 2. SHARED DOCUMENT STATE
# =====================================

document_chunks = []
document_index = None
document_name = ""
document_text = ""
document_names = []

pdf_lock = threading.Lock()


# =====================================
# 3. REQUEST DATA HELPER
# =====================================

def get_request_data():

    """
    Supports both JSON requests and multipart form requests.
    """

    data = request.get_json(silent=True)

    if data is not None:
        return data

    return request.form


# =====================================
# 4. GEMINI RESPONSE GENERATION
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
            "Gemini API key not found. Check your environment variables."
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
# 5. GEMINI IMAGE ANALYSIS
# =====================================

def analyze_image_with_gemini(image_bytes, mime_type, prompt):

    if client is None:
        raise RuntimeError(
            "Gemini API key not found. Image analysis is unavailable."
        )

    image_part = types.Part.from_bytes(
        data=image_bytes,
        mime_type=mime_type
    )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=[
            prompt,
            image_part
        ],
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=2500
        )
    )

    if not response.text:
        raise RuntimeError(
            "Gemini could not extract information from this image."
        )

    return response.text.strip()


# =====================================
# 6. DOCUMENT QUESTION ANSWERING
# =====================================

PDF_SYSTEM_PROMPT = """You are StudyBuddy AI, a helpful study assistant.

You answer questions using the uploaded study materials.

RULES:
1. Use ONLY information found in the supplied study material.
2. Never invent facts or pretend information is present.
3. Answer in simple English.
4. Give clear and direct explanations.
5. Use examples only when they appear in the uploaded material.
6. If the answer is not present, say:
   "Your uploaded study materials do not contain information about this."
7. You may combine information from different uploaded files.
8. When useful, mention the source filename.
9. Never say "context" or "excerpts" to the student.
10. Stop when the question is answered.
"""

PROMPT_VERSION = "v14-single-request-files-message"

PDF_EXAMPLES = [
    (
        "STUDY MATERIAL:\nPhotosynthesis is the process plants use to make "
        "food from sunlight. It happens in the leaves.\n\n"
        "STUDENT QUESTION:\nWhat is photosynthesis?",
        "According to your notes, photosynthesis is the process plants "
        "use to make food from sunlight. It happens in the leaves."
    ),
    (
        "STUDY MATERIAL:\nPhotosynthesis is the process plants use to make "
        "food from sunlight.\n\n"
        "STUDENT QUESTION:\nWhat is gravity?",
        "Your uploaded study materials do not contain information about this."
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


def answer_pdf_question(
    question,
    chunks,
    broad,
    whole_document
):

    context = "\n\n---\n\n".join(chunks)

    if broad:

        if whole_document:

            task = (
                "The student asked about all uploaded study materials. "
                "Explain what the materials are about and mention their "
                "main topics. Organize the answer clearly."
            )

        else:

            task = (
                "The student asked about all uploaded study materials. "
                "The supplied content represents selected sections. "
                "Explain the main topics covered."
            )

    else:

        task = (
            "Answer the student's question using ONLY the supplied "
            "study material. Add no outside examples. Use at most "
            "5 sentences unless more explanation is necessary."
        )

    prompt = f"""{task}

UPLOADED STUDY MATERIAL:
{context}

STUDENT QUESTION:
{question}

REMINDER: Use only information found in the uploaded materials."""

    answer = generate_ai_response(
        prompt,
        system_prompt=PDF_SYSTEM_PROMPT,
        examples=PDF_EXAMPLES,
        options={
            "temperature": 0.1,
            "num_predict": 500,
            "stop": FILLER_STARTS
        }
    )

    cleaned = clean_pdf_answer(answer)

    return cleaned if cleaned else answer


# =====================================
# 7. DOCUMENT HELPER FUNCTIONS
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
        "Give me a summary of all uploaded study materials.",
        chunks,
        index
    )


def agent_pdf_answer(question):

    with pdf_lock:
        chunks = list(document_chunks)
        index = document_index

    if not chunks:
        return "Please upload your study materials first."

    relevant_chunks = retrieve_relevant_chunks(
        question,
        chunks,
        index
    )

    if not relevant_chunks:

        return (
            "Your uploaded study materials do not contain information "
            "about this. Try asking with different words."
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
        return "No study materials uploaded."

    return text[:1200]


# =====================================
# 8. BUILD SMART ASSISTANT AGENT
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
# 9. HOME ROUTE
# =====================================

@app.route("/")
def home():

    with pdf_lock:
        uploaded_files = list(document_names)
        total_chunks = len(document_chunks)

    return jsonify({
        "message": "Welcome to StudyBuddy AI!",
        "status": "Running",
        "model": MODEL_NAME,
        "agent": "Enabled",
        "tools": len(agent_tools),
        "version": PROMPT_VERSION,
        "supported_formats": sorted(ALLOWED_EXTENSIONS),
        "uploaded_files": uploaded_files,
        "total_chunks": total_chunks
    })


# =====================================
# 10. NORMAL CHAT ROUTE
# =====================================

@app.route("/chat", methods=["POST"])
def chat():

    data = get_request_data()

    user_message = str(data.get("message", "")).strip()
    feature = data.get("feature", "chat")

    if not user_message and feature not in ("summary", "quiz", "explain", "notes"):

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
                    chunks = list(document_chunks)
                    index = document_index
                    filenames = list(document_names)

                if not chunks:

                    return jsonify({
                        "error": (
                            "Please upload study materials first or "
                            "enter your study material."
                        )
                    }), 400

                summary_chunks = retrieve_relevant_chunks(
                    "Give me a summary of all uploaded study materials.",
                    chunks,
                    index
                )

                study_material = "\n\n".join(summary_chunks)
                source = ", ".join(filenames)

            if not study_material.strip():

                return jsonify({
                    "error": "No readable study material was found."
                }), 400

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
7. Make the summary concise but informative.
8. If multiple files are included, combine related information.
9. Do not ignore important topics from any supplied source.

SOURCE FILES:
{source}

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

            with pdf_lock:
                chunks = list(document_chunks)
                index = document_index

            if chunks:

                if user_message:

                    quiz_chunks = retrieve_relevant_chunks(
                        user_message,
                        chunks,
                        index
                    )

                else:

                    quiz_chunks = retrieve_relevant_chunks(
                        "Give me a summary of all uploaded study materials.",
                        chunks,
                        index
                    )

                study_material = "\n\n".join(quiz_chunks)

                if not study_material.strip():

                    return jsonify({
                        "error": "Could not find relevant study material."
                    }), 400

                prompt = f"""
You are StudyBuddy AI.

Create 5 multiple-choice questions using ONLY
the supplied uploaded study materials.

Student's requested topic:
{user_message or "All uploaded study materials"}

RULES:
1. Create exactly 5 questions.
2. Give 4 options for every question.
3. Clearly identify the correct answer.
4. Keep the language simple.
5. Do not add facts outside the supplied material.
6. Cover different important topics.
7. Avoid repeating the same question.

UPLOADED STUDY MATERIAL:
{study_material}

Generate the quiz now.
"""

            else:

                if not user_message:

                    return jsonify({
                        "error": (
                            "Please upload study materials or enter "
                            "a topic for your quiz."
                        )
                    }), 400

                prompt = f"""
You are StudyBuddy AI.

Create 5 multiple-choice questions about:
{user_message}

For each question:
- Give 4 options.
- Clearly mention the correct answer.
- Keep the language simple.
"""

            response = generate_ai_response(
                prompt,
                options={
                    "temperature": 0.3,
                    "num_predict": 1500
                }
            )

        # EXPLAIN TOPICS

        elif feature == "explain":

            with pdf_lock:
                chunks = list(document_chunks)
                index = document_index
                filenames = list(document_names)

            if not chunks:

                return jsonify({
                    "error": (
                        "Please upload your study materials first "
                        "to explain topics from your documents."
                    )
                }), 400

            topic = user_message or (
                "Explain the main topics in my uploaded study materials."
            )

            if user_message:

                relevant_chunks = retrieve_relevant_chunks(
                    user_message,
                    chunks,
                    index
                )

            else:

                relevant_chunks = retrieve_relevant_chunks(
                    "Explain the main topics in all uploaded study materials.",
                    chunks,
                    index
                )

            if not relevant_chunks:

                return jsonify({
                    "feature": feature,
                    "response": (
                        "I couldn't find relevant information about "
                        "that topic in your uploaded study materials. "
                        "Try asking with different words."
                    )
                })

            study_material = "\n\n".join(relevant_chunks)

            prompt = f"""
You are StudyBuddy AI, a friendly and patient tutor.

Explain the requested topic using the uploaded study material.

Student's request:
{topic}

Source files:
{", ".join(filenames)}

Study material:
{study_material}

INSTRUCTIONS:
1. Start with a clear and simple definition.
2. Explain the concept step by step.
3. Use easy English.
4. Include examples wherever helpful, using only the supplied material.
5. Explain important terms.
6. Use headings and bullet points.
7. Make the explanation useful for exam preparation.
8. Do not invent facts that are not supported by the material.
"""

            response = generate_ai_response(
                prompt,
                options={
                    "temperature": 0.2,
                    "num_predict": 1500
                }
            )

        # MAKE NOTES

        elif feature == "notes":

            with pdf_lock:
                chunks = list(document_chunks)
                index = document_index
                filenames = list(document_names)

            if not chunks:

                return jsonify({
                    "error": (
                        "Please upload your study materials first "
                        "to create notes."
                    )
                }), 400

            topic = user_message or (
                "Create notes from all uploaded study materials."
            )

            if user_message:

                notes_chunks = retrieve_relevant_chunks(
                    user_message,
                    chunks,
                    index
                )

            else:

                notes_chunks = retrieve_relevant_chunks(
                    "Create organized notes from all uploaded study materials.",
                    chunks,
                    index
                )

            if not notes_chunks:

                notes_chunks = retrieve_relevant_chunks(
                    "Give me an overview of all uploaded study materials.",
                    chunks,
                    index
                )

            study_material = "\n\n".join(notes_chunks)

            if not study_material.strip():

                return jsonify({
                    "error": "Could not find enough material to create notes."
                }), 400

            prompt = f"""
You are StudyBuddy AI, an expert study-notes creator.

Create clear, organized, exam-friendly notes from the study material.

Student's request:
{topic}

Source files:
{", ".join(filenames)}

Study material:
{study_material}

INSTRUCTIONS:
1. Use meaningful headings and subheadings.
2. Explain important concepts in simple English.
3. Use bullet points and numbered lists.
4. Highlight important definitions.
5. Include key terms and examples from the material.
6. Include important facts and revision points.
7. Keep the notes well organized and easy to understand.
8. Do not add unsupported information.
9. Make the notes useful for exam preparation.
"""

            response = generate_ai_response(
                prompt,
                options={
                    "temperature": 0.2,
                    "num_predict": 1800
                }
            )

        # DOCUMENT QUESTION ANSWERING

        elif feature == "pdf":

            with pdf_lock:
                chunks = list(document_chunks)
                index = document_index

            if not chunks:

                return jsonify({
                    "error": "Please upload study materials first."
                }), 400

            relevant_chunks = retrieve_relevant_chunks(
                user_message,
                chunks,
                index
            )

            if not relevant_chunks:

                return jsonify({
                    "feature": feature,
                    "response": (
                        "Your uploaded study materials do not seem to "
                        "contain information about this. Try asking "
                        "with different words, or ask "
                        "\"What are my study materials about?\""
                    )
                })

            broad = is_broad_question(user_message)
            whole_document = len(relevant_chunks) == len(chunks)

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

        logger.exception("AI CONFIGURATION OR RUNTIME ERROR")

        return jsonify({
            "error": str(error)
        }), 503

    except Exception as error:

        logger.exception("GEMINI API ERROR")

        return jsonify({
            "error": (
                "Unable to generate an AI response. "
                "Please check the backend logs for the exact Gemini error."
            ),
            "details": str(error)
        }), 502


# =====================================
# 11. SMART ASSISTANT AGENT ROUTE
# =====================================

@app.route("/agent", methods=["POST"])
def run_agent():

    data = get_request_data()

    user_message = str(data.get("message", "")).strip()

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

        logger.exception("AGENT CONFIGURATION ERROR")

        return jsonify({
            "error": str(error)
        }), 503

    except Exception as error:

        logger.exception("AGENT ERROR")

        return jsonify({
            "error": (
                "The Smart Assistant could not complete this request. "
                "Please check the backend logs for details."
            ),
            "details": str(error)
        }), 502


# =====================================
# 12. MULTI-FILE UPLOAD ROUTE
# =====================================

@app.route("/upload-files", methods=["POST"])
@app.route("/upload-pdf", methods=["POST"])
def upload_files():

    global document_chunks
    global document_index
    global document_name
    global document_text
    global document_names

    uploaded_files = request.files.getlist("files")

    if not uploaded_files:
        uploaded_files = request.files.getlist("file")

    uploaded_files = [
        uploaded_file
        for uploaded_file in uploaded_files
        if uploaded_file and uploaded_file.filename
    ]

    if not uploaded_files:

        return jsonify({
            "error": "Please select at least one file."
        }), 400

    if len(uploaded_files) > MAX_FILES_PER_UPLOAD:

        return jsonify({
            "error": (
                f"You can upload a maximum of "
                f"{MAX_FILES_PER_UPLOAD} files at once."
            )
        }), 400

    new_document_parts = []
    new_file_names = []

    try:

        with tempfile.TemporaryDirectory() as temp_dir:

            for file_number, uploaded_file in enumerate(
                uploaded_files,
                start=1
            ):

                original_filename = uploaded_file.filename
                safe_filename = secure_filename(original_filename)

                if not safe_filename:

                    return jsonify({
                        "error": "One of the selected filenames is invalid."
                    }), 400

                extension = os.path.splitext(safe_filename)[1].lower()

                if extension not in ALLOWED_EXTENSIONS:

                    return jsonify({
                        "error": (
                            f"{original_filename} has an unsupported format. "
                            "Supported formats: PDF, DOCX, TXT, PPTX, "
                            "XLSX, CSV, JPG, JPEG and PNG."
                        )
                    }), 400

                temporary_name = f"{file_number}_{safe_filename}"

                file_path = os.path.join(
                    temp_dir,
                    temporary_name
                )

                uploaded_file.save(file_path)

                extracted_text = extract_file_text(
                    file_path,
                    filename=safe_filename,
                    image_analyzer=analyze_image_with_gemini
                )

                if not extracted_text or not extracted_text.strip():

                    return jsonify({
                        "error": (
                            f"No readable content found in "
                            f"{original_filename}."
                        )
                    }), 400

                document_section = (
                    f"\n\n"
                    f"========== SOURCE FILE: {safe_filename} ==========\n\n"
                    f"{extracted_text}"
                )

                new_document_parts.append(document_section)
                new_file_names.append(safe_filename)

        combined_text = "\n\n".join(new_document_parts)

        new_chunks = split_into_chunks(combined_text)

        if not new_chunks:

            return jsonify({
                "error": "No searchable content was found in the files."
            }), 400

        new_index = build_index(new_chunks)

        # Replace previous documents only after successful processing.

        with pdf_lock:

            document_chunks = new_chunks
            document_index = new_index
            document_names = new_file_names
            document_name = ", ".join(new_file_names)
            document_text = combined_text

        print("MULTI-FILE UPLOAD SUCCESSFUL")
        print("UPLOADED FILES:", new_file_names)
        print("EXTRACTED TEXT LENGTH:", len(combined_text))
        print("TOTAL DOCUMENT CHUNKS:", len(new_chunks))

        return jsonify({
            "message": "Files uploaded and processed successfully!",
            "files": new_file_names,
            "file_count": len(new_file_names),
            "chunks_created": len(new_chunks),
            "characters_extracted": len(combined_text)
        })

    except ValueError as error:

        logger.exception("FILE PROCESSING ERROR")

        return jsonify({
            "error": str(error)
        }), 400

    except RuntimeError as error:

        logger.exception("FILE ANALYSIS ERROR")

        return jsonify({
            "error": str(error)
        }), 503

    except Exception as error:

        logger.exception("FILE PROCESSING ERROR")

        return jsonify({
            "error": (
                "Unable to process the selected files. "
                "Please check the file and try again."
            ),
            "details": str(error)
        }), 500


# =====================================
# 13. SINGLE REQUEST PROCESS ROUTE
# =====================================

@app.route("/process", methods=["POST"])
def process_request():

    """
    Receives files + message + feature in ONE multipart request.

    Frontend sends:
        files   -> one or more uploaded files
        message -> student's question
        feature -> agent, pdf, summary, quiz, explain, notes, chat

    Files are processed first, then the question is handled
    using the newly processed document state, all within
    this same HTTP request.
    """

    data = request.form

    user_message = str(data.get("message", "")).strip()
    feature = str(data.get("feature", "agent")).strip()

    uploaded_files = request.files.getlist("files")

    uploaded_files = [
        file for file in uploaded_files
        if file and file.filename
    ]

    upload_metadata = None

    print("---- SINGLE REQUEST PROCESS ----")
    print("FEATURE:", feature)
    print("MESSAGE:", user_message)
    print("FILES RECEIVED:", len(uploaded_files))

    # ---------------------------------
    # PROCESS ATTACHED FILES
    # ---------------------------------

    if uploaded_files:

        # upload_files() processes and indexes the files.
        # It is called internally, not through another HTTP request.

        upload_result = upload_files()

        if isinstance(upload_result, tuple):

            upload_response = upload_result[0]
            upload_status = upload_result[1]

        else:

            upload_response = upload_result
            upload_status = upload_response.status_code

        upload_metadata = upload_response.get_json(silent=True) or {}

        if upload_status >= 400:

            return jsonify(upload_metadata), upload_status

        print("FILES PROCESSED IN THE SAME REQUEST")

    # ---------------------------------
    # FILES ONLY: NO QUESTION YET
    # ---------------------------------

    if not user_message:

        if upload_metadata:

            return jsonify({
                "message": "Files uploaded and processed successfully!",
                "files": upload_metadata.get("files", []),
                "file_count": upload_metadata.get("file_count", 0),
                "chunks_created": upload_metadata.get("chunks_created", 0),
                "characters_extracted": upload_metadata.get(
                    "characters_extracted", 0
                )
            })

        return jsonify({
            "error": "Please enter a message or attach study materials."
        }), 400

    # ---------------------------------
    # PROCESS THE MESSAGE
    # ---------------------------------

    try:

        if feature == "agent":

            result_response = run_agent()

        else:

            result_response = chat()

        result_data = result_response.get_json(silent=True) or {}

        result_status = result_response.status_code

        if result_status >= 400:

            return jsonify(result_data), result_status

        # Include uploaded-file information in the same response.

        if upload_metadata:

            result_data["files"] = upload_metadata.get("files", [])
            result_data["file_count"] = upload_metadata.get("file_count", 0)
            result_data["chunks_created"] = upload_metadata.get(
                "chunks_created", 0
            )

        return jsonify(result_data)

    except Exception as error:

        logger.exception("SINGLE REQUEST PROCESSING ERROR")

        return jsonify({
            "error": (
                "Unable to process your message and study materials. "
                "Please try again."
            ),
            "details": str(error)
        }), 500


# =====================================
# 14. FILE TOO LARGE ERROR
# =====================================

@app.errorhandler(RequestEntityTooLarge)
def file_too_large(error):

    return jsonify({
        "error": (
            "The total upload is too large. "
            "Please keep all selected files together under 10 MB."
        )
    }), 413


# =====================================
# 15. RUN FLASK SERVER
# =====================================

if __name__ == "__main__":

    app.run(
        debug=True,
        port=5001,
        use_reloader=False
    )
