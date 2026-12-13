import { useState } from "react";
import { sendMessage } from "./services/api";
import "./App.css";

function App() {

    const [question, setQuestion] = useState("");

    const [messages, setMessages] = useState([
        {
            role: "assistant",
            content: "Hello! I am Chatvocate, your IPC legal assistant. Ask me about IPC sections, legal terms or scenarios."
        }
    ]);

    const [loading, setLoading] = useState(false);

    const [sessionId] = useState(() => {

        let id = localStorage.getItem("chatvocate_session");

        if (!id) {
            id = crypto.randomUUID();
            localStorage.setItem("chatvocate_session", id);
        }

        return id;
    });


    const handleSend = async (e) => {

        e.preventDefault();

        if (!question.trim() || loading) return;

        const userQuestion = question.trim();

        setMessages(prev => [
            ...prev,
            {
                role: "user",
                content: userQuestion
            }
        ]);

        setQuestion("");

        setLoading(true);

        try {

            const data = await sendMessage(
                userQuestion,
                sessionId
            );

            setMessages(prev => [
                ...prev,
                {
                    role: "assistant",
                    content: data.answer,
                    sources: data.sources
                }
            ]);

        } catch (error) {

            setMessages(prev => [
                ...prev,
                {
                    role: "assistant",
                    content:
                        error.response?.data?.error ||
                        "Something went wrong. Please check the backend server."
                }
            ]);

        } finally {

            setLoading(false);

        }
    };


    const clearChat = () => {

        localStorage.removeItem("chatvocate_session");

        window.location.reload();

    };


    return (
        <div className="chat-page">
            <div className="chat-container">
                <header className="chat-header">
                    <div className="brand-lockup">
                        <div className="brand-mark" aria-hidden="true">
                            <svg viewBox="0 0 32 32" fill="none">
                                <path d="M16 3.5 26 7v7.2c0 6.4-4.2 11.2-10 14.3C10.2 25.4 6 20.6 6 14.2V7l10-3.5Z" stroke="currentColor" strokeWidth="1.8" />
                                <path d="M11 12h10M12.5 12v6.5M19.5 12v6.5M10.5 19h11" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
                            </svg>
                        </div>
                        <div className="brand-copy">
                            <h1>Chatvocate</h1>
                            <p><span className="status-dot" /> IPC legal assistant</p>
                        </div>
                    </div>

                    <button
                        className="new-chat-button"
                        onClick={clearChat}
                        type="button"
                    >
                        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
                            <path d="M10 4v12M4 10h12" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
                        </svg>
                        <span>New chat</span>
                    </button>
                </header>

                <main className="chat-body" aria-label="Chat conversation">
                    <div className="conversation-heading">
                        <span className="eyebrow">IPC KNOWLEDGE ASSISTANT</span>
                        <h2>How can I help you today?</h2>
                        <p>Ask about a provision, legal concept, or situation in the Indian Penal Code.</p>
                    </div>

                    <div className="messages" aria-live="polite">
                        {messages.map((message, index) => (
                            <div
                                key={index}
                                className={`message ${message.role}`}
                            >
                                {message.role === "assistant" && (
                                    <div className="message-avatar" aria-hidden="true">C</div>
                                )}
                                <div className="message-content">
                                    <div className="message-meta">
                                        <strong>
                                            {message.role === "user"
                                                ? "You"
                                                : "Chatvocate"}
                                        </strong>
                                        {message.role === "assistant" && <span>IPC assistant</span>}
                                    </div>

                                    <p>{message.content}</p>

                                    {message.sources?.length > 0 && (
                                        <div className="sources">
                                            <strong>Sources from the IPC</strong>
                                            <div className="source-list">
                                                {message.sources.map(
                                                    (source, sourceIndex) => (
                                                        <span className="source-chip" key={sourceIndex}>
                                                            <span className="source-icon" aria-hidden="true">S</span>
                                                            <span>Section {source.section_number}</span>
                                                            <span className="source-divider" aria-hidden="true"></span>
                                                            <span>Page {source.page}</span>
                                                        </span>
                                                    )
                                                )}
                                            </div>
                                        </div>
                                    )}
                                </div>
                            </div>
                        ))}

                        {loading && (
                            <div className="message assistant loading-message" role="status">
                                <div className="message-avatar" aria-hidden="true">C</div>
                                <div className="message-content loading-content">
                                    <div className="message-meta">
                                        <strong>Chatvocate</strong>
                                        <span>Reviewing the IPC</span>
                                    </div>
                                    <div className="loading-indicator">
                                        <span />
                                        <span />
                                        <span />
                                        <em>Preparing a response</em>
                                    </div>
                                </div>
                            </div>
                        )}
                    </div>
                </main>

                <form className="chat-input" onSubmit={handleSend}>
                    <div className="composer">
                        <input
                            type="text"
                            placeholder="Ask about an IPC section or situation..."
                            value={question}
                            onChange={(e) =>
                                setQuestion(e.target.value)
                            }
                            disabled={loading}
                            aria-label="Your question"
                        />

                        <button
                            type="submit"
                            className="send-button"
                            disabled={loading || !question.trim()}
                            aria-label="Send message"
                        >
                            <span>Send</span>
                            <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
                                <path d="M4 10h11M10 5l5 5-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                        </button>
                    </div>
                    <p className="composer-note">Answers are based on the indexed IPC document.</p>
                </form>

                <footer className="chat-footer">
                    <span>Chatvocate</span>
                    <span className="footer-divider" aria-hidden="true"></span>
                    <span>RAG-based IPC legal assistant</span>
                </footer>
            </div>
        </div>
    );
}

export default App;

