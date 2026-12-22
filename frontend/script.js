// =====================================
// STUDYBUDDY AI - FRONTEND JAVASCRIPT
// =====================================

let currentFeature = "chat";

const API_URL = "http://127.0.0.1:5001";

// Wait up to 4 minutes (Llama on a laptop can be slow)
const REQUEST_TIMEOUT_MS = 240000;

const featureNames = {
    chat: "💬 AI Chat Assistant",
    pdf: "📄 PDF Assistant",
    summary: "📝 AI Summarizer",
    quiz: "❓ Quiz Generator"
};


// SELECT FEATURE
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
        summary: "Enter your study material to create a summary.",
        quiz: "Enter a topic to generate practice questions."
    };

    document.getElementById("chat-box").innerHTML = "";

    addMessage(messages[feature], "bot-message");
}


// DISPLAY MESSAGES
function addMessage(message, className) {

    const chatBox = document.getElementById("chat-box");

    const messageElement = document.createElement("p");

    messageElement.className = className;
    messageElement.textContent = message;

    chatBox.appendChild(messageElement);

    chatBox.scrollTop = chatBox.scrollHeight;

    return messageElement;
}


// DISABLE / ENABLE BUTTONS WHILE WAITING
// (stops accidental double clicks while the AI is working)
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


// SEND A REQUEST TO THE BACKEND (with timeout)
// Always returns { ok, data } — even if the server sends a broken reply.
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
            // Server did not send JSON (for example an HTML error page)
            data = {};
        }

        return { ok: response.ok, data: data };

    }

    finally {

        clearTimeout(timer);
    }
}


// SEND CHAT MESSAGE
async function sendMessage() {

    const input = document.getElementById("user-input");

    const message = input.value.trim();

    if (!message) {

        addMessage("Please enter something first!", "bot-message");
        return;
    }

    addMessage(message, "user-message");

    input.value = "";

    const loadingMessage = addMessage(
        "StudyBuddy AI is thinking...",
        "bot-message"
    );

    setBusy(true);

    try {

        const result = await callBackend(`${API_URL}/chat`, {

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
                result.data.error || "Something went wrong. Please try again.",
                "bot-message"
            );

            return;
        }

        addMessage(
            result.data.response || "The AI did not return an answer. Please try again.",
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


// UPLOAD PDF
async function uploadPDF() {

    const fileInput = document.getElementById("pdf-file");

    const file = fileInput.files[0];

    if (!file) {

        addMessage("Please select a PDF file first.", "bot-message");
        return;
    }

    if (!file.name.toLowerCase().endsWith(".pdf")) {

        addMessage("Please select a valid PDF file.", "bot-message");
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

        // Show only the success message.
        // Do not display filename or chunk count.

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