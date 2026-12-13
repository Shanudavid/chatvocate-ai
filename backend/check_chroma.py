
from chatbot.services.rag import collection

results = collection.get(
    where_document={
        "$contains": "302. Punishment for murder"
    },
    include=["documents", "metadatas"]
)

print("MATCHES FOUND:", len(results["ids"]))

for doc_id, document, metadata in zip(
    results["ids"],
    results["documents"],
    results["metadatas"]
):
    print("\n" + "=" * 60)
    print("CHUNK ID:", doc_id)
    print("PAGE:", metadata.get("page"))
    print("DOCUMENT:")
    print(document)
    print("=" * 60)
