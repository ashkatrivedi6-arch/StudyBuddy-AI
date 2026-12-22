# =====================================
# STUDYBUDDY AI - TOOLS
# =====================================
# A "tool" is one skill the Smart Assistant (agent.py) can use.
#
#   pdf_question   -> answer a question from the uploaded PDF
#   pdf_summary    -> summarize the uploaded PDF
#   pdf_quiz       -> make a quiz from the uploaded PDF
#   text_summary   -> summarize text the student pastes
#   topic_quiz     -> make a quiz about any topic
#   general_chat   -> answer general study questions
#
# tools.py does NOT talk to Ollama or the PDF directly.
# app.py hands these tools the functions they need (see build_tools),
# which keeps this file simple and easy to test.
# =====================================

import re
from dataclasses import dataclass
from typing import Callable

from rag import tokenize


# ---------------------------------------------------
# OLD SIMPLE FUNCTIONS (kept so nothing breaks)
# ---------------------------------------------------
def summarizer(text):

    if not text.strip():
        return "Please provide study material."

    sentences = text.split(".")
    summary = []

    for sentence in sentences:
        sentence = sentence.strip()

        if sentence:
            summary.append(sentence)

    return ". ".join(summary[:3]) + "."


def quiz_generator(topic):

    if not topic.strip():
        return ["Please enter a topic."]

    questions = [
        f"What is {topic}?",
        f"Why is {topic} important?",
        f"Give one example of {topic}.",
        f"What are the main applications of {topic}?",
        f"How does {topic} work?"
    ]

    return questions


# ---------------------------------------------------
# TOOL DESCRIPTION CARD
# ---------------------------------------------------
@dataclass
class Tool:
    name: str                    # short id used by the agent
    label: str                   # friendly name shown to the student
    description: str             # what the agent reads to choose this tool
    needs_pdf: bool              # True if a PDF must be uploaded first
    run: Callable[[str], str]    # function(user_message) -> answer text


NO_PDF_MESSAGE = "Please upload a PDF first."

# Words that describe the TASK ("make a quiz"), not the TOPIC
QUIZ_FILLER_WORDS = {
    "make", "create", "generate", "give", "prepare", "write", "build", "need",
    "quiz", "quizzes", "question", "questions", "mcq", "mcqs", "test", "tests",
    "multiple", "choice", "practice", "me", "some", "five", "ten", "three",
    "on", "about", "from", "based", "using", "related", "regarding", "of", "for",
    "my", "the", "this", "that", "a", "an", "pdf", "document", "notes", "file",
    "uploaded", "please", "to", "with", "and", "in", "it", "i", "want", "can",
    "you", "5", "10", "3",
}


def _quiz_focus(message):
    """'Make a quiz on machine learning from my pdf' -> 'machine learning'."""

    words = re.findall(r"[A-Za-z0-9']+", message)

    kept = [w for w in words if w.lower() not in QUIZ_FILLER_WORDS]

    return " ".join(kept)


# ---------------------------------------------------
# BUILD ALL TOOLS
# ---------------------------------------------------
def build_tools(llm, pdf_loaded, pdf_retrieve, pdf_overview, pdf_answer):
    """
    llm(prompt, system_prompt=None, options=None)  -> text from Llama
    pdf_loaded()          -> True if a PDF is uploaded
    pdf_retrieve(text)    -> PDF chunks matching the text ([] if none)
    pdf_overview()        -> chunks that represent the whole PDF
    pdf_answer(question)  -> full PDF answer (same pipeline as PDF Assistant)
    """

    # ----- 1. PDF QUESTION -----
    def pdf_question(message):
        return pdf_answer(message)

    # ----- 2. PDF SUMMARY -----
    def pdf_summary(message):
        return pdf_answer("Give me a summary of this document.")

    # ----- 3. PDF QUIZ -----
    def pdf_quiz(message):

        if not pdf_loaded():
            return NO_PDF_MESSAGE

        focus = _quiz_focus(message)

        if tokenize(focus, remove_stop_words=True):

            # The student named a topic ("quiz on machine learning")
            chunks = pdf_retrieve(focus)

            if not chunks:
                return (
                    f"The uploaded PDF does not contain information about "
                    f"\"{focus}\", so I cannot make a quiz from it."
                )

        else:

            # "make a quiz from my PDF" -> use the whole document
            chunks = pdf_overview()

        material = "\n\n".join(chunks)

        prompt = f"""Create 5 multiple-choice questions using ONLY the study material below.

Rules:
- Every question must be answerable from the material.
- Give 4 options (A, B, C, D) for each question.
- After each question write: Correct answer: <letter>
- Use simple English.
- Do not use any facts that are not in the material.

STUDY MATERIAL:
{material}"""

        return llm(
            prompt,
            options={"num_ctx": 8192, "temperature": 0.3, "num_predict": 700}
        )

    # ----- 4. TEXT SUMMARY (pasted text) -----
    def text_summary(message):

        prompt = f"""
You are StudyBuddy AI.

Create a clear and simple summary of the following study material.
Use headings and bullet points when helpful.
Keep the important information.

Study material:
{message}
"""
        return llm(prompt)

    # ----- 5. TOPIC QUIZ (no PDF needed) -----
    def topic_quiz(message):

        topic = _quiz_focus(message) or message

        prompt = f"""
You are StudyBuddy AI.

Create 5 multiple-choice questions about:
{topic}

For each question:
- Give 4 options.
- Clearly mention the correct answer.
- Keep the language simple.
"""
        return llm(prompt)

    # ----- 6. GENERAL CHAT -----
    def general_chat(message):

        prompt = f"""
You are StudyBuddy AI, a friendly study assistant.

Answer the student's question in simple English.
Explain difficult concepts clearly and use examples when helpful.

Student question:
{message}
"""
        return llm(prompt)

    # ----- THE TOOL LIST -----
    tools = [
        Tool("pdf_question", "PDF Question Answering",
             "Answer a question using the student's uploaded PDF.",
             True, pdf_question),

        Tool("pdf_summary", "PDF Summary",
             "Summarize the whole uploaded PDF or list its main topics.",
             True, pdf_summary),

        Tool("pdf_quiz", "PDF Quiz",
             "Create a multiple-choice quiz from the uploaded PDF.",
             True, pdf_quiz),

        Tool("text_summary", "Text Summarizer",
             "Summarize study text that the student pasted into the message.",
             False, text_summary),

        Tool("topic_quiz", "Quiz Generator",
             "Create a multiple-choice quiz about any topic, without a PDF.",
             False, topic_quiz),

        Tool("general_chat", "AI Chat",
             "Answer general study questions that are not about the PDF.",
             False, general_chat),
    ]

    return {tool.name: tool for tool in tools}