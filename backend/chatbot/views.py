from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from chatbot.services.memory import (
    get_or_create_session,
    save_message,
    get_conversation_history
)

from chatbot.services.rag import generate_answer


@api_view(["GET"])
def health(request):

    return Response({
        "message": "Chatvocate API is running"
    })


@api_view(["POST"])
def chat(request):

    question = request.data.get("question", "").strip()

    session_id = request.data.get("session_id", "").strip()

    if not question:

        return Response(
            {"error": "Question is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not session_id:

        return Response(
            {"error": "Session ID is required"},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:

        session = get_or_create_session(session_id)

        history = get_conversation_history(session)

        # Persist the user's turn before calling external services so a
        # temporary retrieval or model failure cannot erase it from history.
        save_message(
            session,
            "user",
            question
        )

        result = generate_answer(
            question,
            history
        )

        save_message(
            session,
            "assistant",
            result["answer"]
        )

        return Response({
            "session_id": session_id,
            "question": question,
            "answer": result["answer"],
            "sources": result["sources"]
        })

    except Exception as error:

        return Response(
            {"error": str(error)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
