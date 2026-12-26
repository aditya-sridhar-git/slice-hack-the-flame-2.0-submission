from engine.clean import clean_html, split_sentences
from engine.slice import TARGET, make_slices
from .helpers import page


LONG = "This filler sentence takes up space. " * 28


def cut(body):
    c = clean_html(page(body))
    return make_slices(c.blocks, c.title)


def test_splits_on_headings_and_keeps_the_path():
    s = cut(f"<h1>API</h1><p>{LONG}</p><h2>Limits</h2><p>100 a minute. {LONG}</p>")
    assert [x.title for x in s] == ["API", "API > Limits"] and "100 a minute." in s[1].content


def test_long_text_is_cut_only_between_sentences():
    sentences = [f"Sentence number {i} explains one more detail about case v. Smith." for i in range(200)]
    s = cut(f"<p>{' '.join(sentences)}</p>")
    assert len(s) > 5 and all(x.tokens <= TARGET + 40 for x in s)
    assert [y for x in s for y in split_sentences(x.content.split("\n\n", 1)[1])] == sentences


def test_table_keeps_headers_spans_and_every_part_repeats_the_header():
    s = cut("<table><tr><th>Plan<th>Seats</tr><tr><td rowspan=2>Free<td>3</tr><tr><td>4</tr></table>")
    assert s[0].kind == "table" and "| Free | 3 |" in s[0].content and "| Free | 4 |" in s[0].content
    rows = "".join(f"<tr><td>Lot {i} of the long list of items<td>{i}</tr>" for i in range(400))
    parts = cut(f"<table><tr><th>Name<th>Count</tr>{rows}</table>")
    assert len(parts) > 2 and all("| Name | Count |" in p.content for p in parts)


def test_chart_labels_survive():
    s = cut("<svg><title>Seats sold by month</title><text>January 40</text><text>February 55</text></svg>")
    assert s[0].kind == "chart" and "February 55" in s[0].content


def test_page_without_headings_and_empty_page():
    assert len(cut("<p>Only text.</p>")) == 1
    assert cut("") == []


def test_ids_are_stable_and_unique():
    body = f"<h2>A</h2><p>{LONG}</p><h2>A</h2><p>{LONG}</p><h2>B</h2><p>Other.</p>"
    a, b = cut(body), cut(body)
    assert [x.slice_id for x in a] == [x.slice_id for x in b] and len({x.slice_id for x in a}) == 3


def test_short_page_is_one_slice_with_its_table():
    s = cut("<h1>Five queues</h1><p>One server.</p><table><tr><th>Queue<th>Lost</tr><tr><td>Rapidline<td>0</tr></table><p>I would pick Rapidline.</p><h2>Related</h2><p>Logs.</p>")
    assert len(s) == 1 and all(x in s[0].content for x in ("One server.", "| Rapidline | 0 |", "I would pick Rapidline."))
