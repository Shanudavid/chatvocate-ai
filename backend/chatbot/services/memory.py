from chatbot.models import ChatSession, ChatMessage


def get_or_create_session(session_id):

    session, created = ChatSession.objects.get_or_create(
        session_id=session_id
    )

    return session


def save_message(session, role, content):

    return ChatMessage.objects.create(
        session=session,
        role=role,
        content=content
    )


def get_conversation_history(session, limit=10):

    messages = ChatMessage.objects.filter(
        session=session
    ).order_by("-created_at", "-pk")[:limit]

    messages = list(reversed(messages))

    history = []

    for message in messages:

        history.append({
            "role": message.role,
            "content": message.content
        })

    return history
