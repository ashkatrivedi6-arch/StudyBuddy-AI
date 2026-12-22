# =====================================
# STUDYBUDDY AI - SMART ASSISTANT (AGENT)
# =====================================
# The agent reads the student's message, chooses a tool,
# runs it, and returns the answer.
#
# Three routing layers:
#   1. RULES    - recognize clear requests.
#   2. LLM      - AI selects the most suitable tool.
#   3. FALLBACK - safe rules if AI selection fails.
#
# Available features:
#   - Document Question Answering
#   - Document Summary
#   - Document Quiz
#   - Explain Topics
#   - Make Notes
#   - Text Summary
#   - Topic Quiz
#   - General Chat
# =====================================

import json
import re


# ---------------------------------------------------
# INTENT PATTERNS
# ---------------------------------------------------

QUIZ_INTENT = re.compile(
    r"\b(quiz|quizzes|mcqs?|multiple[- ]choice|test me|practice questions?)\b",
    re.IGNORECASE
)

SUMMARY_INTENT = re.compile(
    r"\b(summar(y|ise|ize|ies)|overview|tl;?dr|main (topics?|points?|ideas?))\b",
    re.IGNORECASE
)

EXPLAIN_INTENT = re.compile(
    r"\b(explain|describe|teach|elaborate|break down|"
    r"help me understand|what does .* mean)\b",
    re.IGNORECASE
)

NOTES_INTENT = re.compile(
    r"\b(make|create|prepare|generate|write|give|"
    r"organize|organise)\b.*\b(notes|revision notes|study notes)\b"
    r"|\b(notes|revision notes|study notes)\b",
    re.IGNORECASE
)

PDF_MENTION = re.compile(
    r"\b(this|the|my|our|uploaded|attached)\s+(uploaded\s+)?"
    r"(pdf|document|file|notes|study material|material)\b",
    re.IGNORECASE
)

LONG_TEXT_LENGTH = 300


class StudyAgent:

    def __init__(self, tools, llm, pdf_loaded, pdf_has_match, pdf_preview):

        """
        tools          : dict name -> Tool
        llm            : AI response function
        pdf_loaded     : function() -> True if study material is uploaded
        pdf_has_match  : function(question) -> True if relevant material exists
        pdf_preview    : function() -> preview of uploaded material
        """

        self.tools = tools
        self.llm = llm
        self.pdf_loaded = pdf_loaded
        self.pdf_has_match = pdf_has_match
        self.pdf_preview = pdf_preview

    # -------------------------------------------------
    # LAYER 1: RULE-BASED TOOL SELECTION
    # -------------------------------------------------

    def _rule_choice(self, message, pdf_ready, has_match=False):

        document_mentioned = bool(PDF_MENTION.search(message))

        # Quiz request
        if QUIZ_INTENT.search(message):

            if document_mentioned and pdf_ready:
                return "pdf_quiz"

            if pdf_ready and has_match:
                return "pdf_quiz"

            return "topic_quiz"

        # Summary request
        if SUMMARY_INTENT.search(message):

            if len(message) > LONG_TEXT_LENGTH:
                return "text_summary"

            if document_mentioned and pdf_ready:
                return "pdf_summary"

            if pdf_ready:
                return "pdf_summary"

        # Explain Topics request
        if EXPLAIN_INTENT.search(message):

            if pdf_ready and (
                has_match or document_mentioned
            ):
                return "explain_topic"

            if document_mentioned:
                return "explain_topic"

        # Make Notes request
        if NOTES_INTENT.search(message):

            if pdf_ready or document_mentioned:
                return "make_notes"

        # General uploaded document questions
        if document_mentioned:

            if pdf_ready:
                return "pdf_question"

        return None

    # -------------------------------------------------
    # LAYER 2: AI-BASED TOOL SELECTION
    # -------------------------------------------------

    def _llm_choice(self, message, pdf_ready, has_match):

        available = [
            tool for tool in self.tools.values()
            if pdf_ready or not tool.needs_pdf
        ]

        tool_list = "\n".join(
            f"- {tool.name}: {tool.description}"
            for tool in available
        )

        system_prompt = (
            "You are the intelligent tool router of StudyBuddy AI. "
            "Choose exactly ONE tool for the student's message.\n\n"

            "TOOL SELECTION RULES:\n"
            "- Use pdf_question for questions about uploaded material.\n"
            "- Use pdf_summary to summarize uploaded material.\n"
            "- Use pdf_quiz to create quizzes from uploaded material.\n"
            "- Use explain_topic to explain topics using uploaded material.\n"
            "- Use make_notes to create organized study notes.\n"
            "- Use text_summary to summarize text pasted by the student.\n"
            "- Use topic_quiz for quizzes about general topics.\n"
            "- Use general_chat for ordinary study questions.\n\n"

            "Choose a document tool when uploaded material is relevant.\n"
            "Do not choose a document tool if no document is uploaded.\n\n"

            f"AVAILABLE TOOLS:\n{tool_list}\n\n"

            "Reply with JSON only, in this exact format:\n"
            '{"tool": "<tool name>", "reason": "<short reason>"}'
        )

        if pdf_ready:

            pdf_info = (
                "Study material uploaded: yes\n"
                f"Document preview: {self.pdf_preview()}\n"
                "Relevant words found in the uploaded material: "
                + ("yes" if has_match else "no")
            )

        else:

            pdf_info = "Study material uploaded: no"

        prompt = (
            f"{pdf_info}\n\n"
            f"Student message:\n{message[:1500]}"
        )

        raw = self.llm(
            prompt,
            system_prompt=system_prompt,
            options={
                "temperature": 0,
                "num_predict": 100
            },
            response_format="json"
        )

        data = None

        try:
            data = json.loads(raw)

        except Exception:

            found = re.search(
                r"\{.*\}",
                raw,
                re.DOTALL
            )

            if found:

                try:
                    data = json.loads(found.group(0))

                except Exception:
                    data = None

        if not isinstance(data, dict):
            return None, ""

        name = str(data.get("tool", "")).strip()

        if name in self.tools:

            return (
                name,
                str(data.get("reason", ""))[:120]
            )

        return None, ""

    # -------------------------------------------------
    # LAYER 3: SAFE FALLBACK
    # -------------------------------------------------

    def _fallback_choice(self, message, pdf_ready, has_match):

        # Quiz
        if QUIZ_INTENT.search(message):

            if pdf_ready and has_match:
                return "pdf_quiz"

            return "topic_quiz"

        # Summary
        if SUMMARY_INTENT.search(message):

            if len(message) > LONG_TEXT_LENGTH:
                return "text_summary"

            if pdf_ready:
                return "pdf_summary"

        # Explain Topics
        if EXPLAIN_INTENT.search(message):

            if pdf_ready and has_match:
                return "explain_topic"

            return "general_chat"

        # Make Notes
        if NOTES_INTENT.search(message):

            if pdf_ready:
                return "make_notes"

            return "general_chat"

        # Document question
        if pdf_ready and has_match:
            return "pdf_question"

        # General question
        return "general_chat"

    # -------------------------------------------------
    # DECIDE WHICH TOOL TO USE
    # -------------------------------------------------

    def decide(self, message):

        pdf_ready = bool(self.pdf_loaded())

        has_match = (
            pdf_ready
            and bool(self.pdf_has_match(message))
        )

        # Layer 1: Rules
        name = self._rule_choice(
            message,
            pdf_ready,
            has_match
        )

        if name:
            return name, "rule", "clear request"

        # Layer 2: AI selection
        try:

            name, reason = self._llm_choice(
                message,
                pdf_ready,
                has_match
            )

        except Exception as error:

            print(
                "AGENT: AI routing failed:",
                repr(error)
            )

            name, reason = None, ""

        # Check whether the selected tool needs a document
        if (
            name
            and name in self.tools
            and self.tools[name].needs_pdf
            and not pdf_ready
        ):

            name = None

        if name:
            return name, "llm", reason

        # Layer 3: Fallback
        return (
            self._fallback_choice(
                message,
                pdf_ready,
                has_match
            ),
            "fallback",
            "default rules"
        )

    # -------------------------------------------------
    # RUN SELECTED TOOL
    # -------------------------------------------------

    def run(self, message):

        name, how, reason = self.decide(message)

        tool = self.tools[name]

        print(
            f"AGENT DECISION: {name} "
            f"(chosen by {how}) | reason: {reason}"
        )

        answer = tool.run(message)

        return {
            "tool": name,
            "label": tool.label,
            "how": how,
            "response": answer
        }