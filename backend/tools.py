# =====================================
# STUDYBUDDY AI - TOOLS
# =====================================

import re
from dataclasses import dataclass
from typing import Callable

from rag import tokenize


# ---------------------------------------------------
# OLD SIMPLE FUNCTIONS (kept for compatibility)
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
    name: str
    label: str
    description: str
    needs_pdf: bool
    run: Callable[[str], str]


NO_PDF_MESSAGE = "Please upload your study material first."


# ---------------------------------------------------
# QUIZ TOPIC EXTRACTION
# ---------------------------------------------------

QUIZ_FILLER_WORDS = {
    "make", "create", "generate", "give", "prepare", "write", "build",
    "need", "quiz", "quizzes", "question", "questions", "mcq", "mcqs",
    "test", "tests", "multiple", "choice", "practice", "me", "some",
    "five", "ten", "three", "on", "about", "from", "based", "using",
    "related", "regarding", "of", "for", "my", "the", "this", "that",
    "a", "an", "pdf", "document", "documents", "notes", "file", "files",
    "uploaded", "please", "to", "with", "and", "in", "it", "i", "want",
    "can", "you", "5", "10", "3",
}


def _quiz_focus(message):
    """Extract the topic from a quiz request."""

    words = re.findall(r"[A-Za-z0-9']+", message)

    kept = [
        word for word in words
        if word.lower() not in QUIZ_FILLER_WORDS
    ]

    return " ".join(kept)


# ---------------------------------------------------
# BUILD ALL TOOLS
# ---------------------------------------------------

def build_tools(llm, pdf_loaded, pdf_retrieve, pdf_overview, pdf_answer):

    # 1. DOCUMENT QUESTION ANSWERING
    def pdf_question(message):
        return pdf_answer(message)

    # 2. DOCUMENT SUMMARY
    def pdf_summary(message):

        if not pdf_loaded():
            return NO_PDF_MESSAGE

        return pdf_answer(
            "Summarize the entire uploaded study material. "
            "Include its main topics, important concepts, "
            "and key points in simple English."
        )

    # 3. DOCUMENT QUIZ
    def pdf_quiz(message):

        if not pdf_loaded():
            return NO_PDF_MESSAGE

        focus = _quiz_focus(message)

        if tokenize(focus, remove_stop_words=True):

            chunks = pdf_retrieve(focus)

            if not chunks:
                return (
                    f"The uploaded study material does not contain "
                    f"information about \"{focus}\", so I cannot "
                    f"create a quiz from it."
                )

        else:
            chunks = pdf_overview()

        material = "\n\n".join(chunks)

        if not material.strip():
            return "I couldn't find enough study material to create a quiz."

        prompt = f"""
You are StudyBuddy AI, a friendly study assistant.

Create 5 multiple-choice questions using ONLY the study material below.

Rules:
- Every question must be answerable from the material.
- Give 4 options (A, B, C, D) for each question.
- Clearly mention the correct answer after each question.
- Use simple English.
- Do not include information outside the material.

STUDY MATERIAL:
{material}
"""

        return llm(
            prompt,
            options={
                "num_ctx": 8192,
                "temperature": 0.3,
                "num_predict": 1200
            }
        )

    # 4. EXPLAIN TOPICS
    def explain_topic(message):

        if not pdf_loaded():
            return (
                "Please upload your study material first. "
                "Then I can explain its topics with simple "
                "definitions and examples."
            )

        topic = message.strip()

        chunks = pdf_retrieve(topic)

        if not chunks:
            return (
                f"I couldn't find relevant information about "
                f"\"{topic}\" in your uploaded study material."
            )

        material = "\n\n".join(chunks)

        prompt = f"""
You are StudyBuddy AI, a friendly and patient tutor.

Explain the requested topic using the uploaded study material.

Student's request:
{message}

Study material:
{material}

Instructions:
- Start with a clear and simple definition.
- Explain the concept step by step.
- Use easy English.
- Include examples wherever helpful.
- Explain important terms.
- Use headings and bullet points.
- Make the explanation suitable for a student preparing for exams.
- Do not invent facts that are not supported by the material.
"""

        return llm(prompt)

    # 5. MAKE NOTES
    def make_notes(message):

        if not pdf_loaded():
            return (
                "Please upload your study material first. "
                "Then I can create organized study notes for you."
            )

        topic = message.strip()

        chunks = pdf_retrieve(topic)

        if not chunks:
            chunks = pdf_overview()

        material = "\n\n".join(chunks)

        if not material.strip():
            return "I couldn't find enough material to create notes."

        prompt = f"""
You are StudyBuddy AI, an expert study-notes creator.

Create clear, organized, exam-friendly notes from the study material.

Student's request:
{message}

Study material:
{material}

Instructions:
- Use meaningful headings and subheadings.
- Explain important concepts in simple English.
- Use bullet points and numbered lists.
- Highlight important definitions.
- Include key terms and examples.
- Include important facts and points for revision.
- Keep the notes well organized and easy to understand.
- Do not add unsupported information.
"""

        return llm(prompt)

    # 6. TEXT SUMMARY
    def text_summary(message):

        if not message.strip():
            if pdf_loaded():
                return pdf_summary(message)

            return "Please provide study material to summarize."

        prompt = f"""
You are StudyBuddy AI.

Create a clear and simple summary of the following study material.

Instructions:
- Use headings and bullet points when helpful.
- Keep all important information.
- Explain difficult terms simply.
- Avoid unnecessary repetition.

Study material:
{message}
"""

        return llm(prompt)

    # 7. TOPIC QUIZ
    def topic_quiz(message):

        topic = _quiz_focus(message) or message

        prompt = f"""
You are StudyBuddy AI.

Create 5 multiple-choice questions about:

{topic}

For each question:
- Give 4 options (A, B, C, D).
- Clearly mention the correct answer.
- Use simple English.
- Make the questions useful for student practice.
"""

        return llm(prompt)

    # 8. GENERAL CHAT
    def general_chat(message):

        prompt = f"""
You are StudyBuddy AI, a friendly study assistant.

Answer the student's question in simple English.
Explain difficult concepts clearly.
Use examples when helpful.
Keep the answer organized and student-friendly.

Student question:
{message}
"""

        return llm(prompt)

    # TOOL LIST
    tools = [

        Tool(
            "pdf_question",
            "Document Question Answering",
            "Answer questions using the student's uploaded study documents.",
            True,
            pdf_question
        ),

        Tool(
            "pdf_summary",
            "Document Summary",
            "Summarize the whole uploaded study material and list its main topics.",
            True,
            pdf_summary
        ),

        Tool(
            "pdf_quiz",
            "Document Quiz",
            "Create multiple-choice questions using uploaded study material.",
            True,
            pdf_quiz
        ),

        Tool(
            "explain_topic",
            "Explain Topics",
            "Explain a topic from uploaded study material with definitions and examples.",
            True,
            explain_topic
        ),

        Tool(
            "make_notes",
            "Make Notes",
            "Create organized, simple, exam-friendly notes from uploaded study material.",
            True,
            make_notes
        ),

        Tool(
            "text_summary",
            "Text Summarizer",
            "Summarize study text pasted into the student's message.",
            False,
            text_summary
        ),

        Tool(
            "topic_quiz",
            "Quiz Generator",
            "Create a multiple-choice quiz about any topic without requiring uploaded material.",
            False,
            topic_quiz
        ),

        Tool(
            "general_chat",
            "AI Chat",
            "Answer general study questions that are not specifically about uploaded documents.",
            False,
            general_chat
        ),
    ]

    return {
        tool.name: tool
        for tool in tools
    }