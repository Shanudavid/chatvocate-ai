
import re
import os
import json

import chromadb
from openai import OpenAI
from dotenv import load_dotenv


# 1. Load environment variables
load_dotenv()

client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)


# 2. Initialize ChromaDB
chroma_client = chromadb.PersistentClient(
    path="./chroma_db"
)

collection = chroma_client.get_or_create_collection(
    name="ipc_documents"
)


# 3. Generate embeddings
def get_embedding(text):

    response = client.embeddings.create(
        model="text-embedding-3-small",
        input=text
    )

    return response.data[0].embedding


def get_embeddings(texts):

    response = client.embeddings.create(
        model="text-embedding-3-small",
        input=texts
    )

    return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]


# 4. Clean text for section-heading comparison
def normalize_text(text):

    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


SECTION_HEADING_PATTERN = re.compile(
    r"(?m)^[ \t]*(?:\d+\[)?(?P<section>\d{1,4}[A-Za-z]?)[ \t]*"
    r"\.[ \t]*(?P<title>(?:[^\n]*\n){0,1}?[ \t]*[^\n]*?)"
    r"\.(?:[ \t]*[\u2014\u2013]|\ufffd)"
)


def is_history_question(question):

    return bool(re.search(
        r"\b(what have i asked|what did i ask|previous messages?|"
        r"earlier messages?|conversation history|chat history)\b",
        question,
        re.IGNORECASE
    ))


def is_follow_up_question(question):

    return bool(re.search(
        r"\b(this|that|it|its|they|them|these|those|same|former|latter)\b"
        r"|\b(previous|above|earlier|last)\s+"
        r"(one|ones|section|offen[cs]e|provision|definition|answer|example|topic)\b"
        r"|\b(explain|describe)\s+(it|that|this)\s+again\b"
        r"|\b(give|provide|show)\s+(me\s+)?(an?\s+)?example\b"
        r"|\b(what|which)\s+(is|was|about)\s+the\s+"
        r"(punishment|definition|meaning|example|difference)\b",
        question,
        re.IGNORECASE
    ))


def get_follow_up_history(history):

    if not history:
        return []

    start = max(0, len(history) - 2)
    if history[-1].get("role") == "user":
        start = len(history) - 1

    # Keep earlier turns only while the prior user question was itself a
    # follow-up. This carries a topic through a chain without exposing older,
    # unrelated offences to the resolver.
    while start >= 0 and len(history) - start < 8:
        message = history[start]
        if message.get("role") != "user" or not is_follow_up_question(message.get("content", "")):
            break
        previous_user = next((
            index for index in range(start - 1, -1, -1)
            if history[index].get("role") == "user"
        ), None)
        if previous_user is None:
            break
        start = previous_user

    return history[start:]


def resolve_follow_up(question, history):

    if not is_follow_up_question(question):
        return question, None

    relevant_history = get_follow_up_history(history)
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "system",
                "content": (
                    "Resolve the user's latest question using the supplied "
                    "conversation only. Return JSON with status exactly one of "
                    "standalone, resolved, or ambiguous, plus resolved_question "
                    "and clarification_question. If the latest question is a "
                    "follow-up with one clear subject, rewrite it as a "
                    "standalone question without changing its intent. Use the "
                    "supplied recent conversation context. The most recent "
                    "user question and assistant answer are authoritative; "
                    "do not revive an older topic unless the user refers to it. "
                    "When the most recent assistant answer identifies one "
                    "offence, section, or legal concept, resolve singular "
                    "references such as 'this', 'it', or 'its' to that subject; "
                    "do not ask for clarification only because the latest "
                    "message omits the subject's name. "
                    "Keep an offence or legal concept distinct from a related "
                    "section that only states its punishment. Resolve a request "
                    "for the definition or exceptions of the offence itself, "
                    "even when the immediately prior answer cited its punishment section. "
                    "If there is no conversation history, treat an unresolved "
                    "reference with no subject in the latest question as "
                    "ambiguous; if the question names its own subject, preserve "
                    "it as standalone. "
                    "If the latest assistant message asked for clarification, "
                    "and the user says 'the previous one' or similar, look back "
                    "to the most recent unambiguous offence or section already "
                    "discussed. Use it only if there is one clear referent. "
                    "Do not invent or assume a section or offence that the "
                    "conversation did not identify. If multiple subjects are "
                    "plausible, mark ambiguous and ask a short clarification. "
                    "If the question is already standalone, mark standalone "
                    "and preserve it. Do not answer the legal question."
                )
            },
            {
                "role": "user",
                "content": json.dumps({
                    "conversation": relevant_history,
                    "latest_question": question
                })
            }
        ],
        response_format={"type": "json_object"},
        temperature=0
    )

    try:
        payload = json.loads(response.choices[0].message.content or "{}")
    except (json.JSONDecodeError, TypeError):
        return question, None

    if payload.get("status") == "ambiguous":
        clarification = payload.get("clarification_question")
        if isinstance(clarification, str) and clarification.strip():
            return question, clarification.strip()
        return question, "Which provision or offence are you referring to?"

    resolved = payload.get("resolved_question")
    if payload.get("status") == "resolved" and isinstance(resolved, str):
        resolved = resolved.strip()
        if resolved:
            return resolved, None

    return question, None


# 5. Extract only the requested IPC section
def extract_section_text(document, section_number):

    # Require the title's terminal period plus the provision separator. This
    # excludes numbered footnotes such as "1. Subs. by Act ... 1-1-1956".
    headings = list(SECTION_HEADING_PATTERN.finditer(document))
    heading = next((
        item for item in headings
        if item.group("section") == str(section_number)
    ), None)

    if not heading:
        return None

    following_text = document[heading.end():].lstrip()
    if not following_text or following_text[0].islower():
        return None

    # Start from the requested section
    source_text = document[heading.start():]

    # Find the next section after the current heading
    next_section = next((
        item for item in headings if item.start() > heading.start()
    ), None)
    if next_section:
        source_text = document[heading.start():next_section.start()]

    return source_text.strip()


# 6. Expand the query into legal search language without selecting sections.
def expand_retrieval_queries(question):

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "system",
                "content": (
                    "Extract the material facts as short exact quotes from the "
                    "user's question; do not infer extra facts. Then write up "
                    "to three IPC document search queries that translate the "
                    "described conduct into legal language while retaining the "
                    "actor, action, intent, circumstances, and outcome that "
                    "distinguish it from nearby offences. If the user asks which "
                    "offence or provision applies, include a query for the "
                    "matching offence definition and its statutory punishment "
                    "when available. Do not return a broad topic-only query. "
                    "Do not answer or include section numbers. "
                    "Also classify request_type as exactly one of "
                    "applicability, definition, punishment, comparison, or "
                    "other. Use applicability when the user describes conduct "
                    "and asks which offence, section, or provision applies. Use "
                    "definition when the user asks what a named offence or "
                    "section means. Return JSON with keys stated_facts, "
                    "search_queries, and request_type."
                )
            },
            {"role": "user", "content": question}
        ],
        response_format={"type": "json_object"},
        temperature=0
    )

    try:
        payload = json.loads(response.choices[0].message.content or "{}")
        expanded = payload.get("search_queries", [])
        facts = payload.get("stated_facts", [])
        request_type = payload.get("request_type", "other")
    except (json.JSONDecodeError, TypeError):
        expanded = []
        facts = []
        request_type = "other"

    queries = [question]
    if isinstance(expanded, list):
        for query in expanded:
            if isinstance(query, str) and query.strip():
                cleaned = query.strip()
                if cleaned not in queries:
                    queries.append(cleaned)
            if len(queries) == 4:
                break

    if not isinstance(facts, list):
        facts = []
    if request_type not in {
        "applicability", "definition", "punishment", "comparison", "other"
    }:
        request_type = "other"
    return queries, [fact for fact in facts if isinstance(fact, str)], request_type


def select_relevant_sections(question, facts, candidates):

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an evidence-based IPC provision filter, not an "
                    "answer writer. Evaluate each candidate's actual text and "
                    "whether its legal rule helps answer the user's question. "
                    "A title or shared word alone is not enough. Select the "
                    "smallest set of provisions that materially explains the "
                    "issue, including complementary definitions, exceptions or "
                    "defences, and punishment when the question needs them. "
                    "For a question asking what exceptions apply to a named "
                    "offence, select the provision that states those exceptions; "
                    "do not add general interpretation provisions that only say "
                    "definitions are subject to exceptions. "
                    "For a hypothetical, select a rule when the question raises "
                    "that rule even if the facts do not establish every legal "
                    "element. Unknown facts are limits on the conclusion, not "
                    "grounds to discard useful legal context. Distinguish a rule "
                    "that is relevant to explain from a rule whose elements are "
                    "actually established. Do not select an offence merely as an "
                    "alternative because it is nearby or broadly related; its "
                    "text must materially address conduct or a legal issue the "
                    "user raised. For each selected provision, provide an exact "
                    "quote from its excerpt and an exact quote from the user's "
                    "question that makes the provision relevant. List missing "
                    "facts or elements as limitations. Use conflicts only for "
                    "facts that the question affirmatively contradicts; do not "
                    "treat unknown facts as conflicts. Return JSON with a "
                    "selected array of objects containing section_number, "
                    "supporting_quote, question_fact_quote, conflicts (an "
                    "array), and limitations (an array). Use only candidate "
                    "section numbers."
                )
            },
            {
                "role": "user",
                "content": json.dumps({
                    "question": question,
                    "facts": facts,
                    "candidates": candidates
                })
            }
        ],
        response_format={"type": "json_object"},
        temperature=0
    )

    try:
        payload = json.loads(response.choices[0].message.content or "{}")
        selected = payload.get("selected", [])
    except (json.JSONDecodeError, TypeError):
        return []

    allowed = {
        item["section_number"]: normalize_text(item["document_excerpts"])
        for item in candidates
    }
    accepted = []
    if isinstance(selected, list):
        for item in selected:
            if not isinstance(item, dict):
                continue
            section = item.get("section_number")
            quote = item.get("supporting_quote")
            if not isinstance(section, str) or section not in allowed:
                continue
            question_fact = item.get("question_fact_quote")
            conflicts = item.get("conflicts")
            if not isinstance(quote, str) or len(quote.split()) < 4:
                continue
            if normalize_text(quote) not in allowed[section]:
                continue
            if not isinstance(question_fact, str) or not question_fact.strip():
                continue
            if normalize_text(question_fact) not in normalize_text(question):
                continue
            if not isinstance(conflicts, list):
                continue
            accepted.append(section)

    return list(dict.fromkeys(accepted))


def retrieve_exact_sections(section_numbers):

    exact_matches = []
    seen_texts = set()

    for requested_number in section_numbers:
        results = collection.get(
            where={"section_number": requested_number},
            include=["documents", "metadatas"]
        )

        # Existing collections created before section metadata was added only
        # have page metadata. Preserve their indexed content by extracting the
        # requested provision from matching document text in that schema.
        if not results["ids"]:
            results = collection.get(
                where_document={"$contains": f"{requested_number}."},
                include=["documents", "metadatas"]
            )
            for document, metadata in zip(
                results["documents"], results["metadatas"]
            ):
                section_text = extract_section_text(
                    document, requested_number
                )
                if not section_text:
                    continue
                normalized_section = normalize_text(section_text)
                if normalized_section in seen_texts:
                    continue
                seen_texts.add(normalized_section)
                exact_matches.append({
                    "section_number": requested_number,
                    "text": section_text,
                    "page": metadata.get("page", "Unknown")
                })
            continue

        chunks = sorted(
            zip(results["ids"], results["documents"], results["metadatas"]),
            key=lambda item: int(item[0].rsplit("_", 1)[-1])
            if item[0].rsplit("_", 1)[-1].isdigit() else 0
        )
        for _, document, metadata in chunks:
            normalized_section = normalize_text(document)
            if not normalized_section or normalized_section in seen_texts:
                continue
            seen_texts.add(normalized_section)
            exact_matches.append({
                "section_number": requested_number,
                "text": document,
                "page": metadata.get("page", "Unknown")
            })

    return exact_matches


def exact_heading_matches(search_queries, candidates):

    common_words = {
        "a", "an", "and", "are", "does", "for", "in", "is", "it",
        "of", "on", "or", "the", "to", "under", "what", "which",
        "with", "ipc", "section", "sections", "provision", "provisions",
        "offence", "offenses", "offense", "applies", "apply", "may"
    }
    exact_sections = set()

    for query in search_queries:
        terms = set(normalize_text(query).split()) - common_words
        if len(terms) < 2:
            continue

        matches = [
            item["section_number"]
            for item in candidates
            if terms.issubset(set(normalize_text(item["heading"]).split()))
        ]
        if len(matches) == 1:
            exact_sections.add(matches[0])

    return list(exact_sections) if len(exact_sections) == 1 else []


def add_title_linked_provisions(section_numbers, candidates):

    by_number = {item["section_number"]: item for item in candidates}
    linked = list(section_numbers)
    for section_number in section_numbers:
        if section_number not in by_number:
            continue
        title = normalize_text(by_number[section_number]["heading"])
        if title.startswith("punishment for "):
            related_title = title[len("punishment for "):]
            match = next((
                item["section_number"] for item in candidates
                if normalize_text(item["heading"]) == related_title
            ), None)
        else:
            related_title = f"punishment for {title}"
            match = next((
                item["section_number"] for item in candidates
                if normalize_text(item["heading"]) == related_title
            ), None)

        if not match:
            search_term = related_title.replace("punishment for ", "")
            related = collection.get(
                where_document={"$contains": search_term},
                include=["documents"]
            )
            for document in related["documents"]:
                heading = SECTION_HEADING_PATTERN.search(document)
                if (
                    heading
                    and normalize_text(heading.group("title")) == related_title
                ):
                    match = heading.group("section")
                    break

        if match and match not in linked:
            linked.append(match)

    return linked


def add_punishment_provisions(section_numbers, candidates):

    by_number = {item["section_number"]: item for item in candidates}
    punishment_sections = []

    for section_number in section_numbers:
        candidate = by_number.get(section_number)
        title = normalize_text(candidate["heading"]) if candidate else ""
        if title.startswith("punishment for "):
            punishment_sections.append(section_number)
            continue

        linked = add_title_linked_provisions([section_number], candidates)
        linked_punishments = [
            number for number in linked if number != section_number
        ]
        punishment_sections.extend(linked_punishments or [section_number])

    return list(dict.fromkeys(punishment_sections))


def retrieve_context(question, top_k=18):

    if is_history_question(question) or collection.count() == 0:
        return []

    # Check whether the user directly mentioned a section number
    section_match = re.search(
        r"\b(?:section|sec\.?)\s*(\d{1,4}[A-Za-z]?)\b"
        r"|^\s*(?:what\s+is\s+)?(\d{1,4}[A-Za-z]?)\s*[?.!]*\s*$",
        question,
        re.IGNORECASE
    )

    section_number = section_match.group(1) or section_match.group(2) if section_match else None

    if section_number:
        print("\nUSER REQUESTED SECTION:", section_number)
        return retrieve_exact_sections([section_number])

    # Search the original wording and model-generated legal formulations.
    # The model does not choose provisions at this stage.
    search_queries, facts, request_type = expand_retrieval_queries(question)
    query_embeddings = get_embeddings(search_queries)
    results = collection.query(
        query_embeddings=query_embeddings,
        n_results=min(top_k, collection.count()),
        include=["documents", "metadatas", "distances"]
    )

    section_candidates = {}

    for query_index, documents in enumerate(results["documents"]):
        for rank, (document, metadata, distance, chunk_id) in enumerate(zip(
            documents,
            results["metadatas"][query_index],
            results["distances"][query_index],
            results["ids"][query_index]
        )):
            section_number = metadata.get("section_number")
            if section_number:
                headings = [(None, section_number, metadata.get("heading"))]
            else:
                headings = [
                    (heading, heading.group("section"), heading.group("title"))
                    for heading in SECTION_HEADING_PATTERN.finditer(document)
                ]

            for heading_index, (heading, number, title) in enumerate(headings):
                if not title:
                    continue
                if heading is None:
                    excerpt = document[:1500]
                    heading_offset = 0
                else:
                    start = heading.start()
                    later_heading = next((
                        match for match in SECTION_HEADING_PATTERN.finditer(document)
                        if match.start() > heading.start()
                    ), None)
                    end = later_heading.start() if later_heading else len(document)
                    excerpt = document[start:end][:1500]
                    heading_offset = start

                candidate = section_candidates.setdefault(number, {
                    "section_number": number,
                    "title": title.strip(),
                    "distance": distance,
                    "chunks": {}
                })
                candidate["distance"] = min(candidate["distance"], distance)
                candidate["chunks"][f"{chunk_id}:{heading_offset}:{heading_index}"] = {
                    "rank": rank,
                    "page": metadata.get("page", "Unknown"),
                    "text": excerpt
                }

    if not section_candidates:
        return []

    ordered = sorted(
        section_candidates.values(),
        key=lambda item: item["distance"]
    )[:24]
    candidates = []
    for item in ordered:
        chunks = sorted(item["chunks"].values(), key=lambda chunk: chunk["rank"])
        evidence = "\n\n".join(chunk["text"] for chunk in chunks[:2])
        candidates.append({
            "section_number": item["section_number"],
            "heading": item["title"],
            "document_excerpts": evidence[:2800]
        })

    selected_sections = exact_heading_matches(search_queries, candidates)
    if selected_sections and request_type == "applicability":
        selected_sections = add_title_linked_provisions(
            selected_sections, candidates
        )
    elif selected_sections and request_type == "punishment":
        selected_sections = add_punishment_provisions(
            selected_sections, candidates
        )
    if not selected_sections:
        selected_sections = select_relevant_sections(question, facts, candidates)
        if request_type == "applicability":
            selected_sections = add_title_linked_provisions(
                selected_sections, candidates
            )
        elif request_type == "punishment":
            selected_sections = add_punishment_provisions(
                selected_sections, candidates
            )
    if not selected_sections:
        return []

    # Re-fetch complete provision chunks from Chroma. Candidate excerpts are
    # used only for selection; they are never passed on as the final context.
    return retrieve_exact_sections(selected_sections)


# 8. Generate answer using OpenAI
def generate_answer(question, history):

    if is_history_question(question):
        if not history:
            return {
                "answer": "There are no earlier messages in this conversation.",
                "sources": []
            }

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content":
                 "Answer the user's question using only the conversation history. "
                 "Do not use or invent IPC information."},
                *history,
                {"role": "user", "content": question}
            ],
            temperature=0.2
        )
        return {"answer": response.choices[0].message.content, "sources": []}

    retrieval_question, clarification = resolve_follow_up(question, history)
    if clarification:
        return {"answer": clarification, "sources": []}

    retrieved_chunks = retrieve_context(retrieval_question)

    if not retrieved_chunks:

        return {
            "answer": (
                "The requested information could not be found "
                "in the IPC knowledge base. Please check whether "
                "the relevant section is available in the indexed PDF."
            ),
            "sources": []
        }

    # Combine retrieved context
    context = "\n\n".join(
        [
            f"Page {item['page']}: {item['text']}"
            for item in retrieved_chunks
        ]
    )

    # System prompt
    system_prompt = f"""
You are Chatvocate, an Indian Penal Code (IPC) legal information assistant.

Answer questions using only the supplied IPC context.

Instructions:
1. Explain legal sections in simple English.
2. Do not invent section numbers or legal provisions.
3. If the answer is not available in the context, say so.
4. Clearly distinguish information from the document and general explanations.
5. Do not claim to be a lawyer.
6. Avoid repeating generic legal disclaimers in every answer.
7. Use the supplied context to support your answer.
8. Do not claim that a source supports a statement unless it actually contains that information.
9. If the context contains an exact IPC section, prioritize that section.
10. Do not add unrelated legal provisions.
11. If the context addresses a material part of a hypothetical, answer that
    part instead of saying the information is not found. Explain the legal
    conditions and distinguish them from facts that are unknown or disputed.
    Do not conclude that an offence or defence applies unless the context and
    stated facts support that conclusion. If only part is covered, answer that
    part and identify what the supplied IPC text does not establish.

IPC DOCUMENT CONTEXT:

{context}
"""

    # Prepare conversation messages
    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    messages.extend(get_follow_up_history(history))

    messages.append({
        "role": "user",
        "content": retrieval_question
    })

    # Generate response
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0
    )

    answer = response.choices[0].message.content

    # Keep full text for answer generation, but return concise source metadata.
    sources = []
    seen_sources = set()

    for item in retrieved_chunks:
        source_key = (item["section_number"], item["page"])
        if source_key in seen_sources:
            continue

        seen_sources.add(source_key)
        sources.append({
            "section_number": item["section_number"],
            "page": item["page"]
        })

    return {
        "answer": answer,
        "sources": sources
    }
