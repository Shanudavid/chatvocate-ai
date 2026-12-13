import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from chatbot.models import ChatMessage, ChatSession
from chatbot.services.memory import get_conversation_history
from chatbot.services.rag import (
    add_title_linked_provisions,
    add_punishment_provisions,
    extract_section_text,
    get_follow_up_history,
    generate_answer,
    is_follow_up_question,
    resolve_follow_up,
    retrieve_context,
)


class ConversationHistoryTests(TestCase):

    def test_history_is_chronological_and_isolated_by_session(self):
        first = ChatSession.objects.create(session_id="first-chat")
        second = ChatSession.objects.create(session_id="second-chat")
        ChatMessage.objects.create(
            session=first, role="user", content="What is cheating under IPC?"
        )
        ChatMessage.objects.create(
            session=first, role="assistant", content="Section 415 defines cheating."
        )
        ChatMessage.objects.create(
            session=second, role="user", content="What is murder under IPC?"
        )

        self.assertEqual(get_conversation_history(first), [
            {"role": "user", "content": "What is cheating under IPC?"},
            {"role": "assistant", "content": "Section 415 defines cheating."},
        ])

    @override_settings(ALLOWED_HOSTS=["testserver"])
    @patch("chatbot.views.generate_answer")
    def test_chat_endpoint_passes_only_current_session_history(self, answer):
        first = ChatSession.objects.create(session_id="chat-one")
        second = ChatSession.objects.create(session_id="chat-two")
        ChatMessage.objects.create(
            session=first, role="user", content="What is cheating under IPC?"
        )
        ChatMessage.objects.create(
            session=first, role="assistant", content="Section 415 defines cheating."
        )
        ChatMessage.objects.create(
            session=second, role="user", content="What is murder under IPC?"
        )
        answer.return_value = {"answer": "Mock answer", "sources": []}

        response = APIClient().post(
            "/api/chat/",
            {"question": "What is the punishment for this?", "session_id": "chat-one"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["question"], "What is the punishment for this?")
        self.assertEqual(answer.call_args.args[1], [
            {"role": "user", "content": "What is cheating under IPC?"},
            {"role": "assistant", "content": "Section 415 defines cheating."},
        ])

    @override_settings(ALLOWED_HOSTS=["testserver"])
    @patch("chatbot.views.generate_answer", side_effect=RuntimeError("temporary model failure"))
    def test_user_turn_is_saved_when_answer_generation_fails(self, answer):
        session = ChatSession.objects.create(session_id="failed-answer-chat")
        response = APIClient().post(
            "/api/chat/",
            {"question": "What is cheating under IPC?", "session_id": session.session_id},
            format="json",
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(get_conversation_history(session), [
            {"role": "user", "content": "What is cheating under IPC?"},
        ])


class FollowUpResolutionTests(TestCase):

    def test_latest_topic_excludes_older_competing_topic(self):
        history = [
            {"role": "user", "content": "What is robbery?"},
            {"role": "assistant", "content": "Section 390 defines robbery."},
            {"role": "user", "content": "Explain Section 411."},
            {"role": "assistant", "content": "Section 411 covers receiving stolen property."},
        ]
        self.assertEqual(get_follow_up_history(history), history[-2:])

    def test_punishment_follow_up_payload_drops_older_offence(self):
        history = [
            {"role": "user", "content": "What is robbery?"},
            {"role": "assistant", "content": "Section 390 defines robbery."},
            {"role": "user", "content": "Explain Section 411."},
            {"role": "assistant", "content": "Section 411 concerns receiving stolen property."},
        ]
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "resolved",
                "resolved_question": "What is the punishment under Section 411?",
                "clarification_question": "",
            })
        ))])

        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response) as completion:
            resolved, clarification = resolve_follow_up("What is the punishment for this?", history)

        sent = json.loads(completion.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(sent["conversation"], history[-2:])
        self.assertNotIn("robbery", json.dumps(sent["conversation"]).lower())
        self.assertEqual(resolved, "What is the punishment under Section 411?")
        self.assertIsNone(clarification)

    def test_clarification_context_keeps_one_prior_exchange(self):
        history = [
            {"role": "user", "content": "Explain Section 411."},
            {"role": "assistant", "content": "Section 411 covers receiving stolen property."},
            {"role": "user", "content": "What is the punishment for this?"},
            {"role": "assistant", "content": "Which offence are you referring to?"},
        ]
        self.assertEqual(get_follow_up_history(history), history[-4:])

    def test_follow_up_chain_keeps_root_topic_but_excludes_older_topic(self):
        history = [
            {"role": "user", "content": "What is robbery?"},
            {"role": "assistant", "content": "Section 390 defines robbery."},
            {"role": "user", "content": "What is murder under IPC?"},
            {"role": "assistant", "content": "Section 300 defines murder."},
            {"role": "user", "content": "What is its punishment?"},
            {"role": "assistant", "content": "Section 302 gives the punishment for murder."},
        ]
        relevant = get_follow_up_history(history)
        self.assertEqual(relevant, history[2:])

    def test_referential_question_resolves_from_recent_answer(self):
        history = [
            {"role": "user", "content": "What is cheating under IPC?"},
            {"role": "assistant", "content": "Section 415 defines cheating."},
        ]
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "resolved",
                "resolved_question": "What is the punishment for cheating under IPC?",
                "clarification_question": "",
            })
        ))])

        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response):
            resolved, clarification = resolve_follow_up(
                "What is the punishment for this?", history
            )

        self.assertEqual(resolved, "What is the punishment for cheating under IPC?")
        self.assertIsNone(clarification)

    def test_previous_one_is_a_follow_up_and_empty_history_clarifies(self):
        self.assertTrue(is_follow_up_question("The previous one?"))
        question = "What is its punishment?"
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "ambiguous",
                "resolved_question": "",
                "clarification_question": "Which offence or IPC provision are you referring to?",
            })
        ))])
        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response):
            resolved, clarification = resolve_follow_up(question, [])
        self.assertEqual(resolved, question)
        self.assertTrue(clarification)

    def test_standalone_question_with_its_own_subject_is_preserved(self):
        question = "What is cheating and its punishment under IPC?"
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "standalone",
                "resolved_question": question,
                "clarification_question": "",
            })
        ))])
        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response):
            resolved, clarification = resolve_follow_up(question, [])
        self.assertEqual(resolved, question)
        self.assertIsNone(clarification)

    def test_ambiguous_history_returns_clarification(self):
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "ambiguous",
                "resolved_question": "",
                "clarification_question": "Do you mean theft or robbery?",
            })
        ))])
        history = [{"role": "assistant", "content": "We discussed theft and robbery."}]

        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response):
            resolved, clarification = resolve_follow_up("What is its punishment?", history)

        self.assertEqual(resolved, "What is its punishment?")
        self.assertEqual(clarification, "Do you mean theft or robbery?")

    def test_previous_one_can_resolve_past_a_clarification_turn(self):
        history = [
            {"role": "user", "content": "What is cheating under IPC?"},
            {"role": "assistant", "content": "Section 415 defines cheating."},
            {"role": "user", "content": "What is the punishment for this?"},
            {"role": "assistant", "content": "Which offence are you referring to?"},
        ]
        response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=json.dumps({
                "status": "resolved",
                "resolved_question": "What is the punishment for cheating under IPC?",
                "clarification_question": "",
            })
        ))])

        with patch("chatbot.services.rag.client.chat.completions.create", return_value=response) as completion:
            resolved, clarification = resolve_follow_up("The previous one?", history)

        sent = json.loads(completion.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(sent["conversation"], history)
        self.assertEqual(sent["latest_question"], "The previous one?")
        self.assertEqual(resolved, "What is the punishment for cheating under IPC?")
        self.assertIsNone(clarification)

    def test_resolved_question_is_used_for_retrieval_answer_and_source(self):
        resolved_question = "What is the punishment for cheating under IPC?"
        chunks = [{"section_number": "417", "page": 96, "text": "417. Punishment for cheating."}]
        answer_response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content="Section 417 provides the punishment for cheating."
        ))])

        with (
            patch("chatbot.services.rag.resolve_follow_up", return_value=(resolved_question, None)),
            patch("chatbot.services.rag.retrieve_context", return_value=chunks) as retrieval,
            patch("chatbot.services.rag.client.chat.completions.create", return_value=answer_response) as completion,
        ):
            result = generate_answer(
                "What is the punishment for this?",
                [{"role": "assistant", "content": "Section 415 defines cheating."}],
            )

        self.assertEqual(retrieval.call_args.args[0], resolved_question)
        self.assertEqual(completion.call_args.kwargs["messages"][-1]["content"], resolved_question)
        self.assertEqual(result["sources"], [{"section_number": "417", "page": 96}])


class SectionExtractionTests(TestCase):

    def test_wrapped_real_heading_is_extracted_and_toc_entry_rejected(self):
        toc = (
            "201. Causing disappearance of evidence, to screen offender—\n"
            "if a capital offence;\n202. Next provision."
        )
        provision = (
            "201. Causing disappearance of evidence, to screen\n"
            "offender.�Whoever, knowing or having reason to believe that an "
            "offence has been committed, causes evidence to disappear.\n"
            "202. Next provision.�Text"
        )

        self.assertIsNone(extract_section_text(toc, "201"))
        extracted = extract_section_text(provision, "201")
        self.assertIn("Whoever", extracted)
        self.assertNotIn("202. Next provision", extracted)

    def test_footnote_number_is_not_reported_as_section_one(self):
        footnote_chunk = (
            "1. Subs. by Act 26 of 1955, s. 117 and the Sch., for "
            "�transportation for life� (w.e.f. 1-1-1956).\n55\n"
            "Exception.�This provision shall not extend to any case."
        )
        actual_section = (
            "1. Title and extent of operation of the Code.�"
            "This Act shall be called the Indian Penal Code."
        )
        self.assertIsNone(extract_section_text(footnote_chunk, "1"))
        self.assertIn("Indian Penal Code", extract_section_text(actual_section, "1"))

    @patch("chatbot.services.rag.collection.get")
    def test_punishment_provision_can_be_linked_to_selected_definition(self, get_documents):
        get_documents.return_value = {
            "documents": ["392. Punishment for robbery.�Whoever commits robbery shall be punished."],
        }
        candidates = [{"section_number": "390", "heading": "Robbery."}]
        linked = add_title_linked_provisions(["390"], candidates)
        self.assertEqual(linked, ["390", "392"])

    @patch("chatbot.services.rag.collection.get")
    def test_punishment_question_keeps_only_the_punishment_provision(self, get_documents):
        get_documents.return_value = {
            "documents": ["392. Punishment for robbery.�Whoever commits robbery shall be punished."],
        }
        candidates = [{"section_number": "390", "heading": "Robbery."}]
        selected = add_punishment_provisions(["390"], candidates)
        self.assertEqual(selected, ["392"])

    @patch("chatbot.services.rag.retrieve_exact_sections")
    @patch("chatbot.services.rag.add_punishment_provisions", return_value=["392"])
    @patch("chatbot.services.rag.select_relevant_sections", return_value=["390"])
    @patch("chatbot.services.rag.exact_heading_matches", return_value=[])
    @patch("chatbot.services.rag.collection.query")
    @patch("chatbot.services.rag.get_embeddings", return_value=[[0.0] * 1536])
    @patch("chatbot.services.rag.expand_retrieval_queries", return_value=(
        ["What is the punishment for robbery?"], [], "punishment"
    ))
    def test_punishment_retrieval_uses_the_punishment_source(
        self, expand, embeddings, query, exact_matches, select, link, exact_sections
    ):
        query.return_value = {
            "documents": [["390. Robbery.�In all robbery there is either theft or extortion."]],
            "metadatas": [[{"page": 90}]],
            "distances": [[0.1]],
            "ids": [["candidate-390"]],
        }
        exact_sections.return_value = [
            {"section_number": "392", "page": 91, "text": "392. Punishment for robbery."},
        ]

        results = retrieve_context("What is the punishment for robbery?")

        link.assert_called_once()
        exact_sections.assert_called_once_with(["392"])
        self.assertEqual([item["section_number"] for item in results], ["392"])
