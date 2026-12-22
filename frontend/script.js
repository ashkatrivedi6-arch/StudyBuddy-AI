
// =====================================
// STUDYBUDDY AI - FRONTEND JAVASCRIPT
// WITH MARKDOWN + SMART AI AGENT
// =====================================

let currentFeature = "chat";

const API_URL = "https://studybuddy-ai-qzcw.onrender.com";

// Wait up to 4 minutes for AI responses
const REQUEST_TIMEOUT_MS = 240000;

const featureNames = {
    chat: "💬 AI Chat Assistant",
    pdf: "📄 PDF Assistant",
    summary: "📝 AI Summarizer",
    quiz: "❓ Quiz Generator",
    agent: "🤖 Smart Assistant"
};


// =====================================
// MARKDOWN INLINE RENDERER
// =====================================

function renderInlineMarkdown(text, container) {

    text = text.replace(/\\([#*_\-`])/g, "$1");

    const pattern = /(\*\*.*?\*\*|__.*?__|\*[^*\n]+\*|_[^_\n]+_|`[^`]+`)/g;

    let lastIndex = 0;
    let match;

    while ((match = pattern.exec(text)) !== null) {

        if (match.index > lastIndex) {
            container.appendChild(
                document.createTextNode(
                    text.slice(lastIndex, match.index)
                )
            );
        }

        const token = match[0];
        let element;

        if (token.startsWith("**") || token.startsWith("__")) {

            element = document.createElement("strong");
            element.textContent = token.slice(2, -2);

        }

        else if (token.startsWith("*") || token.startsWith("_")) {

            element = document.createElement("em");
            element.textContent = token.slice(1, -1);

        }

        else {

            element = document.createElement("code");
            element.textContent = token.slice(1, -1);

        }

        container.appendChild(element);

        lastIndex = pattern.lastIndex;
    }

    if (lastIndex < text.length) {

        container.appendChild(
            document.createTextNode(text.slice(lastIndex))
        );

    }
}


// =====================================
// FULL MARKDOWN RENDERER
// =====================================

function renderMarkdown(message, container) {

    container.innerHTML = "";

    const normalizedMessage = String(message)
        .replace(/\r\n/g, "\n")
        .replace(/\\(?=#{1,6}\s)/gm, "")
        .replace(/\\(?=---\s*$)/gm, "")
        .replace(/\\(?=[*-]\s)/gm, "");

    const lines = normalizedMessage.split("\n");

    let paragraphLines = [];
    let currentList = null;

    function flushParagraph() {

        if (paragraphLines.length === 0) return;

        const paragraph = document.createElement("p");

        paragraphLines.forEach(function (line, index) {

            if (index > 0) {
                paragraph.appendChild(
                    document.createElement("br")
                );
            }

            renderInlineMarkdown(line, paragraph);

        });

        container.appendChild(paragraph);

        paragraphLines = [];
    }

    function closeList() {
        currentList = null;
    }

    lines.forEach(function (line) {

        const trimmedLine = line.trim();

        if (!trimmedLine) {

            flushParagraph();
            closeList();

            return;
        }

        if (/^---+$/.test(trimmedLine)) {

            flushParagraph();
            closeList();

            container.appendChild(
                document.createElement("hr")
            );

            return;
        }

        const headingMatch = trimmedLine.match(/^(#{1,6})\s+(.+)$/);

        if (headingMatch) {

            flushParagraph();
            closeList();

            const level = headingMatch[1].length;

            const heading = document.createElement("h" + level);

            renderInlineMarkdown(
                headingMatch[2],
                heading
            );

            container.appendChild(heading);

            return;
        }

        const bulletMatch = trimmedLine.match(/^[*-]\s+(.+)$/);

        if (bulletMatch) {

            flushParagraph();

            if (!currentList || currentList.tagName !== "UL") {

                closeList();

                currentList = document.createElement("ul");

                container.appendChild(currentList);

            }

            const listItem = document.createElement("li");

            renderInlineMarkdown(
                bulletMatch[1],
                listItem
            );

            currentList.appendChild(listItem);

            return;
        }

        const numberedMatch = trimmedLine.match(/^\d+[.)]\s+(.+)$/);

        if (numberedMatch) {

            flushParagraph();

            if (!currentList || currentList.tagName !== "OL") {

                closeList();

                currentList = document.createElement("ol");

                container.appendChild(currentList);

            }

            const listItem = document.createElement("li");

            renderInlineMarkdown(
                numberedMatch[1],
                listItem
            );

            currentList.appendChild(listItem);

            return;
        }

        closeList();

        paragraphLines.push(trimmedLine);

    });

    flushParagraph();
}


// =====================================
// SELECT FEATURE
// =====================================

function showFeature(feature) {

    if (!featureNames[feature]) return;

    currentFeature = feature;

    document.getElementById("feature-title").textContent =
        featureNames[feature];

    const pdfArea = document.getElementById("pdf-upload-area");

    pdfArea.style.display =
        feature === "pdf" ? "block" : "none";

    const messages = {

        chat: "Ask me anything about your studies!",

        pdf: "Upload your PDF study material to ask questions.",

        summary: "Enter study material to create a summary, or upload a PDF in PDF Assistant first. Then leave this box empty to summarize your uploaded PDF.",

        quiz: "Enter a topic to generate practice questions.",

        agent: "Hello! I'm your Smart Assistant. Tell me what you want to study, and I'll automatically choose the best tool to help you!"

    };

    document.getElementById("chat-box").innerHTML = "";

    addMessage(messages[feature], "bot-message");
}


// =====================================
// DISPLAY MESSAGES
// =====================================

function addMessage(message, className) {

    const chatBox = document.getElementById("chat-box");

    const messageElement = document.createElement("div");

    messageElement.className = className;

    if (className === "bot-message") {

        renderMarkdown(message, messageElement);

    }

    else {

        messageElement.textContent = message;

    }

    chatBox.appendChild(messageElement);

    chatBox.scrollTop = chatBox.scrollHeight;

    return messageElement;
}


// =====================================
// DISABLE / ENABLE BUTTONS
// =====================================

function setBusy(isBusy) {

    const buttons = document.querySelectorAll(
        ".input-area button, #pdf-upload-area button"
    );

    buttons.forEach(function (button) {

        button.disabled = isBusy;
        button.style.opacity = isBusy ? "0.6" : "";
        button.style.cursor = isBusy ? "not-allowed" : "";

    });
}


// =====================================
// SEND REQUEST TO BACKEND
// =====================================

async function callBackend(url, options) {

    const controller = new AbortController();

    const timer = setTimeout(function () {
        controller.abort();
    }, REQUEST_TIMEOUT_MS);

    try {

        const response = await fetch(url, {
            ...options,
            signal: controller.signal
        });

        let data = {};

        try {
            data = await response.json();
        }

        catch (jsonError) {
            data = {};
        }

        return {
            ok: response.ok,
            data: data
        };

    }

    finally {

        clearTimeout(timer);

    }
}


// =====================================
// SEND CHAT MESSAGE
// =====================================

async function sendMessage() {

    const input = document.getElementById("user-input");

    const message = input.value.trim();

    // Empty input is allowed only for AI Summarizer.

    if (!message && currentFeature !== "summary") {

        addMessage(
            "Please enter something first!",
            "bot-message"
        );

        return;
    }

    if (message) {

        addMessage(message, "user-message");

        input.value = "";

    }

    else if (currentFeature === "summary") {

        addMessage(
            "Summarize my uploaded PDF.",
            "user-message"
        );

    }

    let loadingText = "StudyBuddy AI is thinking...";

    if (currentFeature === "summary") {

        loadingText = "Creating your summary...";

    }

    else if (currentFeature === "quiz") {

        loadingText = "Generating your quiz...";

    }

    else if (currentFeature === "pdf") {

        loadingText = "Searching your PDF...";

    }

    else if (currentFeature === "agent") {

        loadingText = "Smart Assistant is choosing the best tool...";

    }

    const loadingMessage = addMessage(
        loadingText,
        "bot-message"
    );

    setBusy(true);

    try {

        // Smart Assistant uses its dedicated endpoint.
        // All other features continue using /chat.

        const endpoint = currentFeature === "agent"
            ? `${API_URL}/agent`
            : `${API_URL}/chat`;

        const result = await callBackend(endpoint, {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({
                message: message,
                feature: currentFeature
            })

        });

        loadingMessage.remove();

        if (!result.ok) {

            addMessage(
                result.data.error ||
                "Something went wrong. Please try again.",
                "bot-message"
            );

            return;
        }

        // Show which tool the agent selected.

        if (
            currentFeature === "agent" &&
            result.data.tool
        ) {

            const toolInfo = document.createElement("div");

            toolInfo.className = "agent-tool-info";

            toolInfo.textContent =
                "🛠️ Selected tool: " +
                (result.data.label || result.data.tool);

            document.getElementById("chat-box").appendChild(toolInfo);

        }

        addMessage(
            result.data.response ||
            "The AI did not return an answer. Please try again.",
            "bot-message"
        );

    }

    catch (error) {

        console.error("StudyBuddy chat error:", error);

        loadingMessage.remove();

        if (error.name === "AbortError") {

            addMessage(
                "The AI is taking too long to respond. Please try again.",
                "bot-message"
            );

        }

        else {

            addMessage(
                "Unable to connect to the backend. Please start the Python server.\n" +
                "(Details: " + error.name + " - " + error.message + ")",
                "bot-message"
            );

        }

    }

    finally {

        setBusy(false);

    }
}


// =====================================
// UPLOAD PDF
// =====================================

async function uploadPDF() {

    const fileInput = document.getElementById("pdf-file");

    const file = fileInput.files[0];

    if (!file) {

        addMessage(
            "Please select a PDF file first.",
            "bot-message"
        );

        return;
    }

    if (!file.name.toLowerCase().endsWith(".pdf")) {

        addMessage(
            "Please select a valid PDF file.",
            "bot-message"
        );

        return;
    }

    const formData = new FormData();

    formData.append("file", file);

    const loadingMessage = addMessage(
        "Uploading and processing your PDF...",
        "bot-message"
    );

    setBusy(true);

    try {

        const result = await callBackend(`${API_URL}/upload-pdf`, {

            method: "POST",

            body: formData

        });

        loadingMessage.remove();

        if (!result.ok) {

            addMessage(
                result.data.error || "PDF upload failed.",
                "bot-message"
            );

            return;
        }

        addMessage(
            result.data.message || "PDF uploaded successfully!",
            "bot-message"
        );

    }

    catch (error) {

        console.error("StudyBuddy upload error:", error);

        loadingMessage.remove();

        if (error.name === "AbortError") {

            addMessage(
                "The PDF is taking too long to process. Please try again.",
                "bot-message"
            );

        }

        else {

            addMessage(
                "Unable to upload PDF. Please check your backend server.",
                "bot-message"
            );

        }

    }

    finally {

        setBusy(false);

    }
}
