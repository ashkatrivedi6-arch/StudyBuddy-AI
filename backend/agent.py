# =====================================
# STUDYBUDDY AI - SMART ASSISTANT (AGENT)
# =====================================
# The agent reads the student's message, CHOOSES one tool from tools.py,
# runs it, and returns the answer.
#
# How it chooses (3 layers):
#   1. RULES    - very obvious requests ("make a quiz from my PDF").
#   2. LLM      - Llama picks the tool and answers in JSON.
#   3. FALLBACK - simple safe rules if Llama's choice is missing or invalid.
#
# This is a single-step tool-routing agent: choose a tool -> run it -> answer.
# =====================================

import json
import re


QUIZ_INTENT = re.compile(
    r"\b(quiz|quizzes|mcqs?|multiple[- ]choice|test me|practice questions?)\b",
    re.IGNORECASE
)

SUMMARY_INTENT = re.compile(
    r"\b(summar(y|ise|ize|ies)|overview|tl;?dr|main (topics?|points?|ideas?))\b",
    re.IGNORECASE
)

# "this pdf", "my document", "the uploaded notes" ...
PDF_MENTION = re.compile(
    r"\b(this|the|my|our|uploaded|attached)\s+(uploaded\s+)?"
    r"(pdf|document|file|notes|study material|material)\b",
    re.IGNORECASE
)

LONG_TEXT_LENGTH = 300     # longer than this = student pasted study text


class StudyAgent:

    def __init__(self, tools, llm, pdf_loaded, pdf_has_match, pdf_preview):
        """
        tools          : dict name -> Tool  (from tools.build_tools)
        llm            : function(prompt, system_prompt=None, options=None,
                                  response_format=None) -> text
        pdf_loaded     : function() -> bool
        pdf_has_match  : function(question) -> bool   (is the topic in the PDF?)
        pdf_preview    : function() -> first lines of the PDF (str)
        """

        self.tools = tools
        self.llm = llm
        self.pdf_loaded = pdf_loaded
        self.pdf_has_match = pdf_has_match
        self.pdf_preview = pdf_preview

    # -------------------------------------------------
    # LAYER 1: obvious rules
    # -------------------------------------------------
    def _rule_choice(self, message, pdf_ready):

        if not PDF_MENTION.search(message):
            return None

        if QUIZ_INTENT.search(message):
            return "pdf_quiz"

        if SUMMARY_INTENT.search(message):
            return "pdf_summary"

        # "What is this PDF about?", "Explain my notes" ...
        # (if no PDF is uploaded, this tool tells the student to upload one)
        return "pdf_question"

    # -------------------------------------------------
    # LAYER 2: ask Llama to choose
    # -------------------------------------------------
    def _llm_choice(self, message, pdf_ready, has_match):

        available = [
            tool for tool in self.tools.values()
            if pdf_ready or not tool.needs_pdf
        ]

        tool_list = "\n".join(
            f"- {tool.name}: {tool.description}" for tool in available
        )

        system_prompt = (
            "You are the tool router of a study assistant. "
            "Choose exactly ONE tool for the student's message.\n\n"
            f"TOOLS:\n{tool_list}\n\n"
            "Reply with JSON only, in this exact form:\n"
            '{"tool": "<tool name>", "reason": "<short reason>"}'
        )

        if pdf_ready:
            pdf_info = (
                "PDF uploaded: yes\n"
                f"PDF starts with: {self.pdf_preview()}\n"
                "Words of the message found in the PDF: "
                + ("yes" if has_match else "no")
            )
        else:
            pdf_info = "PDF uploaded: no"

        prompt = f"{pdf_info}\n\nStudent message:\n{message[:1500]}"

        raw = self.llm(
            prompt,
            system_prompt=system_prompt,
            options={"temperature": 0, "num_predict": 80},
            response_format="json"
        )

        data = None

        try:
            data = json.loads(raw)
        except Exception:
            found = re.search(r"\{.*\}", raw, re.DOTALL)
            if found:
                try:
                    data = json.loads(found.group(0))
                except Exception:
                    data = None

        if not isinstance(data, dict):
            return None, ""

        name = str(data.get("tool", "")).strip()

        if name in self.tools:
            return name, str(data.get("reason", ""))[:120]

        return None, ""

    # -------------------------------------------------
    # LAYER 3: safe fallback
    # -------------------------------------------------
    def _fallback_choice(self, message, pdf_ready, has_match):

        if QUIZ_INTENT.search(message):
            return "pdf_quiz" if (pdf_ready and has_match) else "topic_quiz"

        if SUMMARY_INTENT.search(message):
            if len(message) > LONG_TEXT_LENGTH:
                return "text_summary"
            if pdf_ready:
                return "pdf_summary"

        if pdf_ready and has_match:
            return "pdf_question"

        return "general_chat"

    # -------------------------------------------------
    # DECIDE + RUN
    # -------------------------------------------------
    def decide(self, message):

        pdf_ready = bool(self.pdf_loaded())
        has_match = pdf_ready and bool(self.pdf_has_match(message))

        # Layer 1
        name = self._rule_choice(message, pdf_ready)
        if name:
            return name, "rule", "clear request"

        # Layer 2
        try:
            name, reason = self._llm_choice(message, pdf_ready, has_match)
        except Exception as error:
            print("AGENT: LLM routing failed:", repr(error))
            name, reason = None, ""

        # A PDF tool is useless without a PDF -> use the fallback instead
        if name and self.tools[name].needs_pdf and not pdf_ready:
            name = None

        if name:
            return name, "llm", reason

        # Layer 3
        return (self._fallback_choice(message, pdf_ready, has_match),
                "fallback", "default rules")

    def run(self, message):

        name, how, reason = self.decide(message)

        tool = self.tools[name]

        print(f"AGENT DECISION: {name} (chosen by {how}) | reason: {reason}")

        answer = tool.run(message)

        return {
            "tool": name,
            "label": tool.label,
            "how": how,
            "response": answer
        }