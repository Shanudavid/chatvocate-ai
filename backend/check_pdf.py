
from pypdf import PdfReader
from pathlib import Path

pdf_path = Path("data/ipc.pdf")

reader = PdfReader(str(pdf_path))

found = False

for page_number, page in enumerate(reader.pages, start=1):

    text = page.extract_text() or ""

    if "302" in text:

        print("\n" + "=" * 60)
        print(f"PDF PAGE: {page_number}")
        print(text[:2000])
        print("=" * 60)

        found = True

if not found:
    print("Section number 302 was not found in the extracted PDF text.")
