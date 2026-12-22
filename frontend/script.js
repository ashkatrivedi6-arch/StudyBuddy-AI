// =====================================
// STUDYBUDDY AI - FRONTEND JAVASCRIPT
// AI STUDY ASSISTANT + AUTOMATIC TOOL SELECTION
// MULTI-FILE UPLOAD
// SINGLE REQUEST: FILES + MESSAGE
// MARKDOWN + DOCUMENT PROCESSING
// =====================================

let currentFeature = "agent";
let isSending = false;

// Files waiting in the composer.
let selectedFiles = [];

const API_URL = "https://studybuddy-ai-qzcw.onrender.com";

const REQUEST_TIMEOUT_MS = 240000;
const MAX_UPLOAD_SIZE = 10 * 1024 * 1024;
const MAX_FILES = 10;

const SUPPORTED_EXTENSIONS = [
    "pdf", "docx", "txt", "jpg", "jpeg",
    "png", "xlsx", "csv", "pptx"
];

const featureNames = {
    agent: "💬 AI Study Assistant",
    pdf: "📄 Document Assistant",
    summary: "📝 AI Summarizer",
    quiz: "❓ Quiz Generator",
    explain: "💡 Explain Topics",
    notes: "📒 Make Notes"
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
                document.createTextNode(text.slice(lastIndex, match.index))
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
                paragraph.appendChild(document.createElement("br"));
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
            container.appendChild(document.createElement("hr"));
            return;
        }

        const headingMatch = trimmedLine.match(/^(#{1,6})\s+(.+)$/);

        if (headingMatch) {

            flushParagraph();
            closeList();

            const heading = document.createElement(
                "h" + headingMatch[1].length
            );

            renderInlineMarkdown(headingMatch[2], heading);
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

            renderInlineMarkdown(bulletMatch[1], listItem);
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

            renderInlineMarkdown(numberedMatch[1], listItem);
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

    if (!featureNames[feature] || isSending) return;

    currentFeature = feature;

    const title = document.getElementById("feature-title");
    const chatBox = document.getElementById("chat-box");
    const input = document.getElementById("user-input");

    title.textContent = featureNames[feature];

    const messages = {

        agent:
            "Hello! I'm your AI Study Assistant. Ask me anything, upload your study materials, or tell me what you want to do. I'll automatically choose the right approach to help you! 😊",

        pdf:
            "Upload your study materials using the attachment button below. You can upload PDF, Word, text, images, Excel and PowerPoint files, then ask questions about them.",

        summary:
            "I can summarize your study materials into simple and easy-to-understand points. Upload your files first or enter the material you want summarized.",

        quiz:
            "Let's test your knowledge! Enter a topic or upload your study materials to generate a practice quiz.",

        explain:
            "Which topic would you like me to explain? I'll break difficult concepts into simple, beginner-friendly explanations with examples.",

        notes:
            "Tell me the topic or upload your study material. I'll create organized, easy-to-understand study notes for revision."

    };

    chatBox.innerHTML = "";

    addMessage(messages[feature], "bot-message");

    const placeholders = {

        agent: "Ask anything or tell me what you want to study...",

        pdf: "Ask something about your uploaded files...",

        summary: "Enter material or leave empty to summarize uploaded files...",

        quiz: "Enter a topic for your quiz...",

        explain: "Enter the topic you want explained...",

        notes: "Enter a topic to create study notes..."

    };

    input.placeholder = placeholders[feature];

    input.focus();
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

    const buttons = document.querySelectorAll(".input-area button");

    buttons.forEach(function (button) {

        button.disabled = isBusy;
        button.style.opacity = isBusy ? "0.6" : "";
        button.style.cursor = isBusy ? "not-allowed" : "";

    });
}


// =====================================
// BACKEND REQUEST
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

        const responseText = await response.text();

        let data = {};

        if (responseText) {
            try {
                data = JSON.parse(responseText);
            }
            catch (error) {
                data = { message: responseText };
            }
        }

        return {
            ok: response.ok,
            status: response.status,
            data: data
        };

    }

    finally {
        clearTimeout(timer);
    }
}


// =====================================
// GET BACKEND ERROR MESSAGE
// =====================================

function getBackendError(data, fallback) {

    if (!data) return fallback;

    return (
        data.details ||
        data.error ||
        data.message ||
        fallback
    );
}


// =====================================
// VALIDATE SELECTED FILES
// =====================================

function validateFiles(files) {

    if (!files || files.length === 0) {
        return "Please select at least one study file.";
    }

    if (files.length > MAX_FILES) {
        return "You can upload a maximum of " + MAX_FILES + " files at once.";
    }

    let totalSize = 0;

    for (const file of files) {

        totalSize += file.size;

        const extension = file.name
            .split(".")
            .pop()
            .toLowerCase();

        if (!SUPPORTED_EXTENSIONS.includes(extension)) {

            return "Unsupported file: " + file.name +
                ". Please select PDF, DOCX, TXT, JPG, JPEG, PNG, XLSX, CSV or PPTX files.";

        }

    }

    if (totalSize > MAX_UPLOAD_SIZE) {

        return "The total size of your selected files exceeds 10 MB. Please select smaller files.";

    }

    return null;
}


// =====================================
// ATTACHMENT HELPERS
// =====================================

function describeFile(file) {

    const extension = file.name.split(".").pop().toLowerCase();

    const icon = ["jpg", "jpeg", "png"].includes(extension) ? "🖼️"
        : ["xlsx", "csv"].includes(extension) ? "📊"
        : extension === "pptx" ? "📽️"
        : "📄";

    const size = file.size < 1024 * 1024
        ? (file.size / 1024).toFixed(1) + " KB"
        : (file.size / (1024 * 1024)).toFixed(1) + " MB";

    return icon + " " + file.name + " · " + size;
}


// =====================================
// CLEAR SELECTED FILES
// =====================================

function clearSelectedFiles() {

    selectedFiles = [];

    updateSelectedFiles();
}


// =====================================
// COMPOSER ATTACHMENT CARDS
// =====================================

function updateSelectedFiles() {

    const display = document.getElementById("selected-files");

    if (!display) return;

    display.innerHTML = "";

    if (selectedFiles.length === 0) return;

    const list = document.createElement("ul");

    selectedFiles.forEach(function (file) {

        const card = document.createElement("li");

        card.textContent = describeFile(file) + "  ";

        // A span keeps the large global button style off the card.
        const remove = document.createElement("span");

        remove.textContent = "✕";
        remove.tabIndex = 0;
        remove.setAttribute("role", "button");
        remove.setAttribute("aria-label", "Remove " + file.name);
        remove.title = "Remove file";

        function removeFile() {

            if (isSending) return;

            selectedFiles = selectedFiles.filter(function (item) {
                return item !== file;
            });

            updateSelectedFiles();
        }

        remove.addEventListener("click", removeFile);

        remove.addEventListener("keydown", function (event) {

            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                removeFile();
            }

        });

        card.appendChild(remove);
        list.appendChild(card);

    });

    display.appendChild(list);

    const error = validateFiles(selectedFiles);

    if (error) {

        const status = document.createElement("p");

        status.textContent = "⚠️ " + error;

        display.appendChild(status);
    }
}


// =====================================
// ADD FILES TO COMPOSER
// =====================================

function addFilesToInput(newFiles) {

    if (isSending) return;

    Array.from(newFiles).forEach(function (file) {

        const alreadyAdded = selectedFiles.some(function (item) {

            return item.name === file.name &&
                item.size === file.size &&
                item.lastModified === file.lastModified;

        });

        if (!alreadyAdded) {
            selectedFiles.push(file);
        }

    });

    updateSelectedFiles();
}


// =====================================
// SENT MESSAGE WITH ATTACHMENTS
// =====================================

function addUserMessage(message, files) {

    // As in ChatGPT: the file card sits just above the question.

    if (files.length > 0) {
        addMessage(files.map(describeFile).join("\n"), "user-message");
    }

    if (message) {
        addMessage(message, "user-message");
    }
}


// =====================================
// FILE ATTACHMENT AND DRAG & DROP
// =====================================

function setupFileUpload() {

    const fileInput = document.getElementById("pdf-file");
    const inputArea = document.querySelector(".input-area");

    if (!fileInput || !inputArea) return;

    fileInput.addEventListener("change", function () {
        addFilesToInput(fileInput.files);

        // Lets the same file be picked again later.
        fileInput.value = "";
    });

    ["dragenter", "dragover", "dragleave", "drop"].forEach(function (eventName) {

        document.addEventListener(eventName, function (event) {
            event.preventDefault();
        });

    });

    let dragCounter = 0;

    inputArea.addEventListener("dragenter", function (event) {

        event.preventDefault();

        dragCounter++;

        inputArea.classList.add("drag-active");

    });

    inputArea.addEventListener("dragover", function (event) {

        event.preventDefault();

        if (event.dataTransfer) {
            event.dataTransfer.dropEffect = "copy";
        }

    });

    inputArea.addEventListener("dragleave", function (event) {

        event.preventDefault();

        dragCounter--;

        if (dragCounter <= 0) {

            dragCounter = 0;

            inputArea.classList.remove("drag-active");

        }

    });

    inputArea.addEventListener("drop", function (event) {

        event.preventDefault();

        dragCounter = 0;

        inputArea.classList.remove("drag-active");

        const droppedFiles = event.dataTransfer.files;

        if (droppedFiles && droppedFiles.length > 0) {
            addFilesToInput(droppedFiles);
        }

    });

}


// =====================================
// SEND MESSAGE + FILES TOGETHER
// SINGLE BACKEND REQUEST
// =====================================

async function sendMessage() {

    // Prevent multiple simultaneous requests.

    if (isSending) return;

    const input = document.getElementById("user-input");

    if (!input) return;

    const message = input.value.trim();
    const files = selectedFiles.slice();

    const hasFiles = files.length > 0;

    const isSummary = currentFeature === "summary";

    if (!message && !hasFiles && !isSummary) {

        addMessage(
            "Please enter something or attach a file first!",
            "bot-message"
        );

        return;
    }

    // Validate files before sending.

    if (hasFiles) {

        const validationError = validateFiles(files);

        if (validationError) {
            addMessage(validationError, "bot-message");
            return;
        }

    }

    isSending = true;
    setBusy(true);
    input.readOnly = true;

    let loadingMessage = null;
    let succeeded = false;

    try {

        // =================================
        // STEP 1: DISPLAY USER MESSAGE
        // =================================

        const shownText = message || (
            !hasFiles && isSummary
                ? "Summarize my uploaded study materials."
                : ""
        );

        addUserMessage(shownText, files);

        // Empty the composer straight away. A failed request
        // puts both back (see "finally").

        input.value = "";
        clearSelectedFiles();

        // =================================
        // STEP 2: PREPARE ONE REQUEST
        // =================================

        const formData = new FormData();

        // Attach every selected file to the same request.

        files.forEach(function (file) {
            formData.append("files", file);
        });

        // Add the student's message.

        formData.append("message", message);

        // Add the selected AI feature.

        formData.append("feature", currentFeature);

        // =================================
        // STEP 3: SHOW LOADING MESSAGE
        // =================================

        let loadingText =
            "AI Study Assistant is thinking...";

        if (hasFiles && message) {

            loadingText =
                "📎 Processing your study materials and answering your question...";

        }

        else if (hasFiles) {

            loadingText =
                "📎 Uploading and processing your study materials...";

        }

        else if (currentFeature === "summary") {

            loadingText = "Creating your summary...";

        }

        else if (currentFeature === "quiz") {

            loadingText = "Generating your quiz...";

        }

        else if (currentFeature === "pdf") {

            loadingText =
                "Searching your uploaded study materials...";

        }

        else if (currentFeature === "explain") {

            loadingText =
                "Preparing a simple explanation...";

        }

        else if (currentFeature === "notes") {

            loadingText = "Creating your study notes...";

        }

        else if (currentFeature === "agent") {

            loadingText =
                "AI Study Assistant is understanding your request and selecting the best approach...";

        }

        loadingMessage = addMessage(
            loadingText,
            "bot-message"
        );

        // =================================
        // STEP 4: SEND EVERYTHING TOGETHER
        // =================================

        // IMPORTANT:
        // This is the ONLY fetch request.
        // Files + message + feature are sent together.
        //
        // Do not manually set Content-Type.
        // The browser automatically adds the multipart boundary.

        const result = await callBackend(
            `${API_URL}/process`,
            {
                method: "POST",
                body: formData
            }
        );

        loadingMessage.remove();
        loadingMessage = null;

        // =================================
        // STEP 5: HANDLE BACKEND ERRORS
        // =================================

        if (!result.ok) {

            addMessage(
                getBackendError(
                    result.data,
                    "Request failed. HTTP " + result.status
                ),
                "bot-message"
            );

            return;
        }

        // No answer counts as a failure: keep the composer for a retry.

        if (!result.data.response && !result.data.message) {

            addMessage(
                "The AI did not return an answer. Please try again.",
                "bot-message"
            );

            return;
        }

        succeeded = true;

        // =================================
        // STEP 7: HANDLE UPLOAD-ONLY RESPONSE
        // =================================

        if (!result.data.response && result.data.message) {

            addMessage(
                result.data.message,
                "bot-message"
            );

            if (result.data.files && result.data.files.length > 0) {

                addMessage(
                    "Your files are ready! You can now ask me questions, request a summary, create notes or generate a quiz. 😊",
                    "bot-message"
                );

            }

            return;
        }

        // =================================
        // STEP 8: DISPLAY SELECTED AGENT TOOL
        // =================================

        if (currentFeature === "agent" && result.data.tool) {

            const toolInfo = document.createElement("div");

            toolInfo.className = "agent-tool-info";

            toolInfo.textContent =
                "🛠️ Selected tool: " +
                (result.data.label || result.data.tool);

            document.getElementById("chat-box").appendChild(toolInfo);

        }

        // =================================
        // STEP 9: DISPLAY AI RESPONSE
        // =================================

        addMessage(
            result.data.response ||
            result.data.message,
            "bot-message"
        );

    }

    catch (error) {

        console.error("StudyBuddy request error:", error);

        if (loadingMessage) {
            loadingMessage.remove();
        }

        addMessage(
            error.name === "AbortError"
                ? "The request is taking too long. Please try again."
                : error.message || "Unable to connect to the backend.",
            "bot-message"
        );

    }

    finally {

        isSending = false;
        setBusy(false);
        input.readOnly = false;

        if (!succeeded) {
            input.value = message;
            selectedFiles = files;
            updateSelectedFiles();
        }

    }

}


// =====================================
// ENTER TO SEND / SHIFT + ENTER NEW LINE
// =====================================

function setupMessageInput() {

    const messageInput = document.getElementById("user-input");

    if (!messageInput) return;

    messageInput.addEventListener("keydown", function (event) {

        if (
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.isComposing
        ) {

            event.preventDefault();

            sendMessage();

        }

    });

}


// =====================================
// INITIALIZE STUDYBUDDY
// =====================================

function initializeStudyBuddy() {

    setupFileUpload();
    setupMessageInput();

    showFeature("agent");

}


// =====================================
// DOM READY
// =====================================

if (document.readyState === "loading") {

    document.addEventListener(
        "DOMContentLoaded",
        initializeStudyBuddy
    );

}

else {

    initializeStudyBuddy();

}