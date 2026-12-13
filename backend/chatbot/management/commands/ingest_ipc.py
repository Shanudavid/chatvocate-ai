
from django.core.management.base import BaseCommand

from pypdf import PdfReader

from chatbot.services.rag import (
    collection,
    get_embeddings
)

from pathlib import Path
import re


class Command(BaseCommand):

    help = "Extract IPC PDF and store its embeddings in ChromaDB"

    def handle(self, *args, **kwargs):

        # 1. Locate the PDF
        pdf_path = (
            Path(__file__).resolve().parents[3]
            / "data"
            / "ipc.pdf"
        )

        if not pdf_path.exists():

            self.stdout.write(
                self.style.ERROR("IPC PDF not found!")
            )

            return

        reader = PdfReader(str(pdf_path))

        documents = []
        metadatas = []
        ids = []

        section_heading_pattern = re.compile(
            r"^\s*(?:\d+\[)?(?P<section>\d{1,4}[A-Za-z]?)[ \t]*"
            r"\.[ \t]*(?P<title>[^\n]*(?:[\u2014\u2013-]|\ufffd))"
        )

        # 2. Extract text and create paragraph-aware chunks
        counter = 0
        current_section_heading = ""
        current_section_number = ""
        current_chunk_page = None

        def store_chunk(chunk):
            nonlocal counter
            if not chunk.strip() or not current_section_number:
                return
            documents.append(chunk.strip())
            metadatas.append({
                "section_number": current_section_number,
                "heading": current_section_heading,
                "page": current_chunk_page,
            })
            ids.append(f"ipc_v3_{counter}")
            counter += 1

        for page_number, page in enumerate(reader.pages, start=1):

            text = page.extract_text() or ""

            paragraphs = text.split("\n")

            current_chunk = ""

            for paragraph in paragraphs:

                paragraph = paragraph.strip()

                if not paragraph:
                    continue

                # Start each provision in its own chunk. If a long provision
                # continues into another chunk or PDF page, repeat its heading
                # so retrieval can identify the continuation reliably.
                section_match = section_heading_pattern.match(paragraph)
                if section_match:

                    store_chunk(current_chunk)

                    current_section_heading = paragraph
                    current_section_number = section_match.group("section")
                    current_chunk_page = page_number
                    current_chunk = paragraph
                    continue

                if not current_chunk and current_section_heading:
                    current_chunk = current_section_heading
                    current_chunk_page = page_number

                if len(current_chunk) + len(paragraph) > 1500:

                    store_chunk(current_chunk)

                    current_chunk = (
                        f"{current_section_heading}\n{paragraph}"
                        if current_section_heading else paragraph
                    )
                    current_chunk_page = page_number

                else:

                    current_chunk += "\n" + paragraph

            if current_chunk.strip():
                store_chunk(current_chunk)

        # 3. Check extracted documents
        if not documents:

            self.stdout.write(
                self.style.ERROR(
                    "No extractable text found in PDF."
                )
            )

            return

        # 4. Keep the current index intact until all replacement embeddings
        # have been generated and the new chunks are stored successfully.
        existing = collection.get()

        # 5. Generate embeddings
        embeddings = []

        batch_size = 50
        for start in range(0, len(documents), batch_size):
            batch = documents[start:start + batch_size]
            embeddings.extend(get_embeddings(batch))
            self.stdout.write(
                f"Processed {min(start + len(batch), len(documents))} "
                f"of {len(documents)} chunks"
            )

        # 6. Store and verify replacement chunks before removing old records.
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

        stored_ids = set(collection.get(ids=ids, include=[])['ids'])
        if len(stored_ids) != len(ids):
            raise RuntimeError("New IPC chunks could not be verified in ChromaDB.")

        old_ids = [item for item in existing["ids"] if item not in stored_ids]
        if old_ids:
            collection.delete(ids=old_ids)

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully indexed {len(documents)} chunks!"
            )
        )
