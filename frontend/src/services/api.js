import axios from "axios";

const API = axios.create({
    baseURL: "http://127.0.0.1:8000/api/",
});

export const sendMessage = async (question, sessionId) => {

    const response = await API.post("chat/", {
        question: question,
        session_id: sessionId,
    });

    return response.data;
};