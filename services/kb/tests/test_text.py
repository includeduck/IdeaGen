from src import text


def test_clean_strips_html_and_entities() -> None:
    raw = "I built this because<p>exporting &amp; sharing is <i>slow</i>&#x27;s pain"
    assert text.clean(raw) == "I built this because\nexporting & sharing is slow 's pain"


def test_card_document_puts_name_and_summary_first_without_repeating() -> None:
    doc = text.card_document("Acme", "Fast invoices", "Acme\nFast invoices\nMore detail here.")
    assert doc == "Acme\nFast invoices\nMore detail here."


def test_short_text_is_one_chunk_and_long_text_overlaps() -> None:
    assert text.chunk("short text") == ["short text"]
    long = " ".join(f"word{i}" for i in range(400))
    parts = text.chunk(long, size=300, overlap=60)
    assert len(parts) > 3
    assert all(len(p) <= 300 for p in parts)
    # consecutive chunks share words (overlap) and nothing is lost at the end
    assert set(parts[0].split()[-3:]) & set(parts[1].split())
    assert parts[-1].endswith("word399")


def test_norm_name() -> None:
    assert text.norm_name("Lecture-Cards!") == text.norm_name("lecture cards")
