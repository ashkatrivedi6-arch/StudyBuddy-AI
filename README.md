# 📚 StudyBuddy AI – Your Intelligent Study Assistant

**StudyBuddy AI** is a Generative AI-powered study assistant designed to make learning easier, smarter, and more interactive. It helps students understand study materials, summarize lengthy documents, generate quizzes, and get instant answers using Artificial Intelligence.

Built as part of the **Codomax Digital Solutions – Generative AI Internship (Module 06: GenAI Capstone Project)**.

---

## 🌟 Project Overview

Students often struggle with lengthy study materials, difficult concepts, and exam preparation. StudyBuddy AI addresses these challenges by providing an intelligent learning companion that helps students study efficiently.

With AI-powered assistance and document-based question answering, students can upload PDFs, ask questions, generate summaries, and practise through quizzes.

## ✨ Features

- 🤖 **AI Chat Assistant** – Ask questions and get clear, easy-to-understand answers.
- 📄 **PDF Upload** – Upload study materials in PDF format.
- 🔍 **Document Q&A** – Ask questions and retrieve relevant information from uploaded documents.
- 📝 **AI Summarizer** – Convert lengthy study materials into simple summaries.
- 🧠 **Quiz Generator** – Generate practice questions to test your knowledge.
- ⚡ **Smart AI Agent** – An intelligent assistant that selects appropriate tools to handle study-related tasks.

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend development |
| Flask | Backend API |
| HTML5 | Frontend structure |
| CSS3 | UI design and styling |
| JavaScript | Frontend functionality |
| Google Gemini API | AI-powered responses |
| FAISS / Retrieval | Document retrieval |
| Sentence Transformers | Text embeddings |
| PyPDF | PDF text extraction |
| Render | Backend deployment |
| Vercel | Frontend deployment |
| GitHub | Version control |

## 🏗️ Project Structure

```text
StudyBuddy-AI/
│
├── backend/
│   ├── app.py
│   ├── rag.py
│   ├── agent.py
│   └── tools.py
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
│
├── requirements.txt
├── .gitignore
├── .env.example
└── README.md
```

## ⚙️ How It Works

1. The student interacts with the frontend.
2. The frontend sends requests to the Flask backend.
3. The backend processes the request using the AI model.
4. For document-based questions, the RAG system retrieves relevant information from uploaded PDFs.
5. The AI generates an appropriate response.
6. The result is displayed to the student.

## 🚀 Run Locally

### 1. Clone the Repository

```bash
git clone https://github.com/ashkatrivedi6-arch/StudyBuddy-AI.git
```

### 2. Open the Project Folder

```bash
cd StudyBuddy-AI
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root and add your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key
```

Never upload your actual `.env` file or API key to GitHub.

### 5. Start the Backend

```bash
python backend/app.py
```

### 6. Open the Frontend

Open `frontend/index.html` in your browser.

**Note:** For local development, ensure the frontend API URL points to your local Flask server. For the deployed website, it should point to your deployed Render backend.

## ☁️ Deployment

- **Frontend:** Vercel
- **Backend:** Render
- **Source Code:** GitHub

The frontend and backend are deployed separately and communicate through API requests.

## 🎯 Project Objectives

- Make learning easier and more interactive.
- Reduce the time required to understand lengthy study materials.
- Demonstrate practical applications of Generative AI.
- Explore Retrieval-Augmented Generation (RAG).
- Understand AI agents and tool-based automation.
- Build a real-world AI-powered application.

## 🔮 Future Enhancements

- User authentication and personalized study history.
- Support for additional document formats.
- Improved quiz customization and evaluation.
- Multilingual learning support.
- Voice-based interaction.
- Personalized learning recommendations.

## 👩‍💻 Developed By

**Ashka Trivedi**  
Generative AI Intern  
**Codomax Digital Solutions**

## 🙏 Acknowledgement

This project was developed as the capstone project for the Generative AI Internship at Codomax Digital Solutions.

---

⭐ If you find this project useful, consider giving the repository a star!

**Made with ❤️ to make learning smarter and easier.**
