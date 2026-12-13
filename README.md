# Chatvocate AI – IPC Legal Assistant

An AI-powered legal information assistant built using React, Django REST Framework, and Retrieval-Augmented Generation (RAG). Chatvocate retrieves relevant provisions from the Indian Penal Code (IPC) and generates context-aware answers with supporting section and page references.

## Overview

Chatvocate is designed to help users understand provisions of the Indian Penal Code through a conversational interface. Instead of relying only on the language model's general knowledge, the application retrieves relevant information from an indexed IPC document before generating an answer.

## Features

- **AI-Powered Legal Q&A:** Ask questions about IPC sections, legal concepts, offences, and scenarios.
- **Retrieval-Augmented Generation (RAG):** Retrieves relevant information from the IPC knowledge base.
- **Document Processing:** Extracts text from the IPC PDF and divides it into smaller chunks.
- **Vector Search:** Uses ChromaDB to store and retrieve relevant document embeddings.
- **Context-Aware Responses:** Uses recent conversation history to understand follow-up questions.
- **Source References:** Displays relevant IPC section numbers and page references.
- **Chat Sessions:** Maintains conversation history using Django database models.
- **New Chat:** Allows users to start a fresh conversation.

## Tech Stack

### Frontend
- React
- Vite
- JavaScript
- Axios
- CSS

### Backend
- Python
- Django
- Django REST Framework

### AI and RAG
- OpenAI API
- OpenAI Embeddings (`text-embedding-3-small`)
- GPT-4o
- GPT-4o-mini
- ChromaDB
- PyPDF

### Database
- SQLite (chat session and message storage)
- ChromaDB (vector storage)

## RAG Pipeline

The application follows a Retrieval-Augmented Generation workflow:

1. **Document Loading:** Reads the IPC PDF document.
2. **Text Extraction:** Extracts text from PDF pages using PyPDF.
3. **Text Chunking:** Splits extracted content into smaller, meaningful chunks while retaining section information.
4. **Embedding Generation:** Converts text chunks into vector embeddings using the OpenAI embedding model.
5. **Vector Storage:** Stores document chunks, embeddings, and metadata in ChromaDB.
6. **Query Processing:** Receives the user's question and expands it into relevant search queries.
7. **Retrieval:** Searches ChromaDB for relevant IPC provisions.
8. **Response Generation:** Uses retrieved context and conversation history to generate an answer.
9. **Source Display:** Returns relevant IPC section and page references with the response.

## Project Structure

```text
Chatvocate/
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── assets/
│   │   ├── services/
│   │   │   └── api.js
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
│
├── backend/
│   ├── chatbot/
│   │   ├── management/
│   │   │   └── commands/
│   │   │       └── ingest_ipc.py
│   │   ├── services/
│   │   │   ├── rag.py
│   │   │   └── memory.py
│   │   ├── models.py
│   │   ├── serializers.py
│   │   ├── views.py
│   │   └── urls.py
│   │
│   ├── config/
│   ├── data/
│   │   └── ipc.pdf
│   ├── manage.py
│   └── requirements.txt
│
├── .gitignore
└── README.md
```

## Installation and Setup

### Prerequisites

- Python
- Node.js and npm
- OpenAI API key
- Git

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/chatvocate-ai.git
cd chatvocate-ai
```

### 2. Backend Setup

Navigate to the backend:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv venv
```

Activate it on Windows:

```bash
venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file in the backend folder:

```env
OPENAI_API_KEY=your_openai_api_key
DJANGO_SECRET_KEY=your_django_secret_key
```

Apply database migrations:

```bash
python manage.py migrate
```

### 3. Index the IPC Document

Ensure the IPC PDF is available at:

```text
backend/data/ipc.pdf
```

Run the document ingestion command from the backend folder:

```bash
python manage.py ingest_ipc
```

This extracts the document, generates embeddings, and stores the indexed information in ChromaDB.

### 4. Start the Django Server

```bash
python manage.py runserver
```

Backend API:

```text
http://127.0.0.1:8000/
```

API endpoints:

- `GET /api/health/` – Check backend status.
- `POST /api/chat/` – Send a question to the chatbot.

### 5. Frontend Setup

Open another terminal and navigate to the frontend:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Start the React development server:

```bash
npm run dev
```

Frontend:

```text
http://localhost:5173/
```

**Note:** The current frontend API configuration uses `http://127.0.0.1:8000/api/`. The Django backend must be running locally for the frontend to communicate with it.

## API Usage

### Chat Endpoint

`POST /api/chat/`

Example request:

```json
{
  "question": "Explain the relevant IPC provision.",
  "session_id": "unique-session-id"
}
```

The response includes:
- Session ID
- User question
- Generated answer
- Relevant IPC source references

## Environment Variables

Keep all API keys and secret credentials in the local `.env` file. Never commit real credentials to GitHub.

## Disclaimer

Chatvocate is an AI-powered legal information project intended for educational and informational purposes. Its responses should not be treated as professional legal advice. Users should consult a qualified legal professional for advice on specific legal matters.

## Future Enhancements

- Deploy the frontend and backend.
- Improve document coverage and retrieval accuracy.
- Add support for additional legal documents.
- Improve response evaluation and citation accuracy.

## Author

Developed as an AI-powered full-stack project using React, Django, and Retrieval-Augmented Generation.
