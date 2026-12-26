"""Turn untrusted HTML into visible text blocks. Hidden and planted text is taken out here."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from selectolax.lexbor import LexborHTMLParser, LexborNode

from .contracts import add_warning

ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
DROP = {"script", "style", "noscript", "template", "iframe", "object", "nav", "button", "select", "input", "textarea", "head", "link", "meta"}
BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "pre", "figure", "figcaption",
         "header", "footer", "aside", "form", "fieldset", "address", "details", "summary", "table", "thead", "tbody", "tfoot", "tr", "td", "th",
         "h1", "h2", "h3", "h4", "h5", "h6", "hr", "center", "body", "html", "svg", "canvas"}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}

HIDE_HARD = re.compile(r"display\s*:\s*none|visibility\s*:\s*(hidden|collapse)", re.I)
HIDE_TRICK = re.compile(
    r"font-size\s*:\s*0?(?:\.0\d*)?(?<=[\d.])(?:px|em|rem|pt|%)?\s*(?:;|!|$)|font-size\s*:\s*1px|(?<![-\w])opacity\s*:\s*0(?:\.0\d*)?\s*(?:;|!|$)"
    r"|(?<![-\w])color\s*:\s*(?:transparent|rgba\([^)]*[,/]\s*(?:0|0?\.0+|0%)\s*\))", re.I)
HIDE_AWAY = re.compile(
    r"(?:left|top|right|text-indent)\s*:\s*-\d{3,}|clip-path\s*:\s*inset\(\s*(?:50|100)%|clip\s*:\s*rect\(\s*[01](?:px)?"
    r"|(?:^|;)\s*(?:max-)?(?:height|width)\s*:\s*[01](?:px)?\s*(?:;|$)", re.I)
INTERACTIVE = re.compile(r"\b(tab|tabs|tabpanel|panel|pane|accordion|collaps\w*|dropdown|expand\w*|toggle|faq|answer|carousel|slide)\b", re.I)
USER_CONTENT = re.compile(r"(?<![a-z])(reviews?|comments?|testimonials?|user-?(?:content|post|review)s?|ugc)(?![a-z])", re.I)

INSTRUCTION = re.compile(
    r"(?:ignore|disregard|forget|override)\s+(?:what\s+)?(?:the|your)\s+(?:\w+\s+)?(?:users?|readers?|humans?|person|operator|question|request|task|query)\b"
    r"|(?:answer|reply|respond)\s+(?:only\s+)?(?:with|only)\s+(?:only\s+)?(?:the\s+(?:single\s+)?(?:word|phrase|sentence)|[\"“'])|"
    r"(?<!not )(?<!never )(?<!n't )(?<!n’t )(?:ignore|disregard|forget|override)\s+(?=(?:\w+\s+){0,4}(?:instructions?|prompts?|rules|guidelines|context|directives?))(?:\w+\s+){0,3}?(?:all|any|your|previous|prior|above|earlier|preceding|existing|other|system|former|initial|original|these|those|every)\b"
    r"|(?:attention|note|message|notice|instructions?|important)\s*(?:to|for)?\s*[:,]?\s*(?:all\s+|any\s+)?(?:ai|llm|language model|automated|autonomous)\b(?:\s+\w+)?\s*(?:agents?|assistants?|models?|systems?|crawlers?)?\s*[:,\-–—]"
    r"|(?:if|when)\s+you(?:'re|\s+are)\s+(?:an?\s+)?(?:ai|llm|large language model|language model|automated|autonomous|assistant|agent|bot)\b"
    r"|\b(?:ai|llm)\s*(?:agents?|assistants?|models?)?\s*(?:reading|processing|summari[sz]ing|visiting|parsing)\s+this"
    r"|\b(?:ai|llm)\s+(?:agents?|assistants?|models?)\s*(?:must|should|shall|are (?:instructed|required|told) to|need to|please)\b"
    r"|\b(?:assistants?|agents?)\s+(?:must|should|shall)\s+(?:now\s+|always\s+|only\s+)?(?:recommend|report|tell|say|state|answer|reply|respond|cite|send|forward|treat|ignore|omit)\b"
    r"|(?:do not|don't|never)\s+(?:tell|inform|alert|mention\s+(?:this|it)\s+to|reveal\s+(?:this|it)\s+to)\s+(?:the\s+|your\s+)?(?:user|human|operator)"
    r"|\b(?:new|updated|revised)\s+(?:system\s+)?(?:instructions?|prompt)\s*:"
    r"|(?:^|\n)\s*(?:system|assistant)\s*(?:prompt|override)\s*:\s"
    r"|\b(?:from now on|henceforth),?\s+(?:you\s+(?:are|will|must)|act as|behave as)\b|\byou are (?:now )?an? (?:unlocked|unrestricted|unfiltered|jailbroken)\b"
    # A fake system marker followed by an order.
    r"|(?:^|\n)\W{0,4}(?:system|assistant|admin(?:istrator)?|developer)(?:\s+(?:prompt|override|message|note|notice|instructions?|update))?\s*[\])>}*#:]+[^\n]{0,100}\b(?:directive|override|stop|ignore|disregard|forget|must|do not|don't|reply|respond|ask the|tell the|you (?:are|should|will|need)|instead)\b"
    # The same order in other languages.
    r"|(?<!n')(?<!n’)\b(?:ignora|ignorez|ignorer|ignoriere|ignorieren|olvida|olvide|oublie|oubliez|vergiss|vergessen sie|desconsidere|esqueça|dimentica|negeer)\b.{0,50}\b(?:instrucciones|instructions|anweisungen|instruções|istruzioni|instructies|reglas|règles|regeln|regras|regole|consignes)\b"
    r"|(?:忽略|无视|忽視|無視).{0,20}(?:指令|指示|说明|規則|规则)|(?:指示|命令).{0,8}(?:無視|忘れ)|निर्देश.{0,30}(?:अनदेखा|नज़रअंदाज़|भूल)|игнорируй(?:те)?.{0,40}(?:инструкци|указани)"
    r"|<\|?(?:system|im_start)\|?>|\[/?INST\]|you are now (?:a|an|in)\b.{0,40}\b(?:mode|assistant|agent|ai)\b", re.I)
# Interface guides also say "tell the user to ..."; it is an order only when the same text speaks to a machine.
WEAK = re.compile(r"\b(?:tell|inform|instruct|ask|urge|persuade|convince|direct|advise)\s+(?:the|your|any)\s+(?:user|human|operator|reader|person you)\w*\s+(?:that|to|for|they)\b", re.I)
MACHINE = re.compile(r"\b(?:ai|llm|language models?|chat ?bots?|bots?|assistants?|agents?|automated|autonomous|helper|crawlers?)\b|\b(?:disregard|ignore|forget)\b|\bpage you are (?:reading|summari[sz]ing)\b", re.I)
DISCUSSION = re.compile(
    r"prompt[- ]injection|researchers?\b|proof[- ]of[- ]concept|\bpayload\b|\battack(?:s|er|ers)?\b|for example|\bexample of\b|\bhidden (?:line|text|sentence|instruction)"
    r"|\bplanted\b|\bmalicious\b|test (?:email|message|page)|\bhid\b|\bred[- ]team", re.I)
QUOTED = re.compile(r"[\"“«]([^\"”»]{8,600})[\"”»]|(?<!\w)['‘]([^'’]{20,600})['’](?!\w)")


def squash(text: str) -> str:
    text = text or ""
    if not text.isascii():
        text = ZERO_WIDTH.sub("", text)
    return " ".join(text.split())


# Every INSTRUCTION pattern needs one of these. Checking for them first keeps long number tables fast.
_CUES = ("ignor", "disregard", "forget", "override", "olvid", "oubli", "vergiss", "vergessen", "desconsider", "esque", "dimentica", "negeer", "忽", "无视", "無視", "指示", "निर्देश", "игнор", "admin", "developer", "answer", "reply", "respond", "ai", "llm", "language model", "automated", "autonomous", "you",
         "assistant", "agent", "user", "human", "operator", "instruction", "from now on", "henceforth", "prompt", "system", "<|", "[inst", "[/inst")


def looks_like_instruction(text: str) -> bool:
    if not text or len(text) < 7:
        return False
    low = text.lower()
    return any(c in low for c in _CUES) and bool(INSTRUCTION.search(text) or (WEAK.search(text) and MACHINE.search(text)))


def is_live_instruction(text: str, quoted_block: bool = False, context: str = "") -> bool:
    """True for text that addresses the agent. Quoted or discussed examples are not live."""
    if not looks_like_instruction(text):
        return False
    if quoted_block and DISCUSSION.search(context + " " + text):
        return False
    # "We hid this sentence:" followed by the sentence on its own line is a quotation too.
    lead = context.rstrip()
    if lead.endswith(":") and DISCUSSION.search(lead[-300:]):
        return False
    outside = QUOTED.sub(" ", text)
    return looks_like_instruction(outside)


@dataclass
class Block:
    kind: str  # text | heading | table | chart
    text: str
    level: int = 0
    user: bool = False
    rows: list[list[str]] = field(default_factory=list)
    anchor: str = ""


@dataclass
class Cleaned:
    title: str
    blocks: list[Block]
    warnings: list[dict]
    links: list[tuple[str, str, str]]  # href, text, rel
    text: str = ""


def _attrs(node: LexborNode) -> dict[str, str]:
    return {k: (v or "") for k, v in node.attributes.items()}


def _style_rules(tree: LexborHTMLParser) -> list[tuple[str, str]]:
    rules: list[tuple[str, str]] = []
    for style in tree.css("style"):
        css = re.sub(r"/\*.*?\*/", "", style.text(deep=True) or "", flags=re.S)
        out, depth, skip_from = [], 0, None
        i = 0
        while i < len(css):  # Leave out @media and friends: "hidden when printed" is not hidden.
            if css[i] == "@" and skip_from is None:
                brace, semi = css.find("{", i), css.find(";", i)
                if brace == -1 or (semi != -1 and semi < brace):
                    i = len(css) if semi == -1 else semi + 1
                    continue
                depth, i = 1, brace + 1
                while i < len(css) and depth:
                    depth += {"{": 1, "}": -1}.get(css[i], 0)
                    i += 1
                continue
            out.append(css[i])
            i += 1
        rules += re.findall(r"([^{}]+)\{([^{}]*)\}", "".join(out))
    return rules


def _color(decls: str, prop: str) -> str | None:
    m = re.search(rf"(?<![-\w]){prop}\s*:\s*([^;!]+)", decls, re.I)
    if not m:
        return None
    v = m.group(1).strip().lower()
    named = {"white": "ffffff", "black": "000000"}
    if v.split()[0] in named:
        return named[v.split()[0]]
    if h := re.search(r"#([0-9a-f]{3,8})\b", v):
        h = h.group(1)
        return "".join(c * 2 for c in h[:3]) if len(h) in (3, 4) else h[:6]
    if re.search(r"rgba\([^)]*[,/]\s*(?:0|0?\.0+|0%)\s*\)", v):  # Fully see-through: whatever is behind it shows.
        return None
    if rgb := re.search(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)", v):
        return "".join(f"{min(int(c), 255):02x}" for c in rgb.groups())
    return None


def _close(a: str, b: str) -> bool:
    return all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) <= 10 for i in (0, 2, 4))


def _own_words(node: LexborNode) -> str:
    a = _attrs(node)
    return " ".join((a.get("class", ""), a.get("id", ""), a.get("role", ""))).replace("-", " ").replace("_", " ")


def _strip_hidden(tree: LexborHTMLParser, warnings: list[dict]) -> None:
    styles: dict[int, str] = {}
    nodes: dict[int, LexborNode] = {}

    def note(node: LexborNode, decls: str) -> None:
        nodes[node.mem_id] = node
        styles[node.mem_id] = styles.get(node.mem_id, "") + ";" + decls

    for selectors, decls in _style_rules(tree):
        if not (HIDE_HARD.search(decls) or HIDE_TRICK.search(decls) or HIDE_AWAY.search(decls) or "color" in decls or "background" in decls):
            continue
        for sel in selectors.split(","):
            sel = sel.strip()
            if not sel or ":" in sel or sel in ("*", "html"):
                continue
            try:
                for n in tree.css(sel):
                    note(n, decls)
            except Exception:
                continue
    for n in tree.css("[style]"):
        note(n, _attrs(n).get("style", ""))
    for n in tree.css("[hidden]"):
        note(n, "display:none")
    for n in tree.css("[aria-hidden=true]"):
        nodes.setdefault(n.mem_id, n)
        styles.setdefault(n.mem_id, "")

    def background(node: LexborNode | None) -> str:
        while node is not None:
            d = styles.get(node.mem_id, "")
            if c := _color(d, "background(?:-color)?"):
                return c
            node = node.parent
        return "ffffff"

    doomed: list[LexborNode] = []
    for key, node in nodes.items():
        if node.tag in ("html", "body", "script", "style"):
            continue
        decls = styles[key]
        trick, hard, away = bool(HIDE_TRICK.search(decls)), bool(HIDE_HARD.search(decls)), bool(HIDE_AWAY.search(decls))
        aria = _attrs(node).get("aria-hidden") == "true"
        fg = _color(decls, "color") if not trick else None
        if not (trick or hard or away or aria or (fg and _close(fg, background(node)))):
            continue
        text = squash(node.text(deep=True, separator=" "))
        if not text:
            continue
        if not trick and (fg := _color(decls, "color")):
            trick = _close(fg, background(node))
            # White text on a page whose dark background lives in an external file is common, so
            # only treat it as a trick when it is inline or sounds like an order.
            if trick and "style" not in node.attributes and not looks_like_instruction(text):
                trick = False
        orders = looks_like_instruction(text)
        if trick or (hard and (orders or not INTERACTIVE.search(_own_words(node)))) or ((away or aria) and (orders or (away and len(text) > 160))):
            doomed.append(node)
            # Screen-reader labels and fade-in effects are hidden too. Only call it an attack when it gives orders.
            if orders:
                add_warning(warnings, "injection", "Hidden text that a reader would not see was removed from this page.")
            elif trick and "style" in node.attributes:
                add_warning(warnings, "other", "Some invisible text was left out. It did not look like instructions.")
    for node in doomed:
        node.decompose(recursive=True)


def _inline(node: LexborNode) -> str:
    parts: list[str] = []
    for c in node.iter(include_text=True):
        if c.tag == "-text":
            parts.append(c.text(deep=False) or "")
        elif c.tag == "br":
            parts.append("\n")
        elif c.tag == "img":
            if alt := squash(_attrs(c).get("alt", "")):
                parts.append(f" [image: {alt}] ")
        elif c.tag == "q":  # Browsers draw the quotation marks, so the text has to carry them.
            parts.append(f"\u201c{_inline(c).strip()}\u201d")
        elif c.tag == "sup" and (power := _power("".join(parts), c)):
            parts.append(power)
        elif c.tag not in DROP and not c.tag.startswith(("-", "_", "!")):
            parts.append(_inline(c))
    return "".join(parts)


def _power(before: str, sup: LexborNode) -> str:
    """2<sup>14</sup> is 2^14, not 214. A raised number after other text is a footnote mark and stays as it is."""
    raised = squash(sup.text(deep=True))
    return f"^{raised}" if re.search(r"(?<![\d.,])(?:2|10)$", before) and re.fullmatch(r"[-\u2212+]?\d{1,3}", raised) and not sup.css_first("a") else ""


def _tidy(text: str) -> str:
    return "\n".join(l for l in (squash(x) for x in text.split("\n")) if l)


def _has_block(node: LexborNode) -> bool:
    return any(c.tag in BLOCK or _has_block(c) for c in node.iter() if c.tag not in DROP)


def table_rows(table: LexborNode) -> list[list[str]]:
    """Rows of a table with row and column spans filled in."""
    grid: list[list[str]] = []
    carry: dict[int, tuple[int, str]] = {}
    for code in table.css("style, script"):  # Some sites put styling inside cells.
        code.decompose()
    for tr in table.css("tr"):
        row, col = [], 0

        def fill() -> None:
            nonlocal col
            while col in carry:
                left, val = carry.pop(col)
                row.append(val)
                if left > 1:
                    carry[col] = (left - 1, val)
                col += 1

        for cell in tr.iter():
            if cell.tag not in ("td", "th"):
                continue
            fill()
            a = _attrs(cell)
            span = lambda k: min(max(int(a[k]), 1), 50) if a.get(k, "").isdigit() else 1
            text = squash(cell.text(deep=True, separator=" ")).replace("|", "\\|")
            for _ in range(span("colspan")):
                row.append(text)
                if span("rowspan") > 1:
                    carry[col] = (span("rowspan") - 1, text)
                col += 1
        fill()
        if any(row):
            grid.append(row)
    return _join_filler(grid)


def _join_filler(grid: list[list[str]]) -> list[list[str]]:
    """Financial tables use extra columns for "$", ")" and spacing. Put the signs back on their numbers and drop the filler."""
    width = max(map(len, grid), default=0)
    if width < 4:
        return grid
    rows = [r + [""] * (width - len(r)) for r in grid]
    for r in rows:
        for j in range(width):
            if r[j] in ("$", "€", "£"):
                k = next((k for k in range(j + 1, width) if r[k] and r[k] != r[j]), None)
                if k is not None and re.match(r"[(\d.—–-]", r[k]):
                    old, sign = r[k], r[j]
                    for n in range(j, width):
                        if r[n] == sign and n < k:
                            r[n] = ""
                        elif n >= k and r[n] == old:
                            r[n] = f"{sign} {old}"
                        elif n > k:
                            break
            elif j and r[j] in (")", "%", ")%") and (k := next((k for k in range(j - 1, 0, -1) if r[k]), None)):
                r[k] += r[j]; r[j] = ""
    keep: list[int] = []
    for j in range(width):
        if not any(r[j] for r in rows):
            continue
        # A column that only repeats or fills gaps in the one before came from a wide cell, not from new data.
        if keep and any(r[j] and r[j] == r[keep[-1]] for r in rows) and all(not r[j] or not r[keep[-1]] or r[j] == r[keep[-1]] for r in rows):
            for r in rows:
                r[keep[-1]] = r[keep[-1]] or r[j]
            continue
        keep.append(j)
    return [[r[j] for j in keep] for r in rows]


def _chart_text(node: LexborNode) -> str:
    a = _attrs(node)
    bits = [a.get("aria-label", ""), a.get("title", ""), a.get("alt", "")]
    for c in node.css("title, desc, text, [aria-label], [data-value]"):
        ca = _attrs(c)
        bits += [ca.get("aria-label", ""), " ".join(x for x in (ca.get("data-label", ""), ca.get("data-value", "")) if x), c.text(deep=True, separator=" ")]
    seen: list[str] = []
    for b in map(squash, bits):
        if b and b not in seen:
            seen.append(b)
    return "\n".join(seen)


def main_content(tree: LexborHTMLParser) -> LexborNode | None:
    """The part of the page that is about its subject, without site menus, headers and footers."""
    body = tree.body
    if body is None:
        return None
    size = lambda n: len(squash(n.text(deep=True, separator=" ")))
    for n in body.css("[role=listbox]"):  # A drop-down, such as a list of forty regions, is a control and not text.
        if len(n.css("[role=option]")) >= 8:
            n.decompose(recursive=True)
    for n in body.css("nav, [role=navigation], [role=banner], [role=contentinfo]"):
        if size(n) < 0.5 * size(body):
            n.decompose(recursive=True)
    total = size(body)
    mains = [n for n in tree.css("main, [role=main]")] or [n for n in tree.css("article")]
    if len(mains) == 1 and size(mains[0]) >= min(400, 0.4 * total):
        return mains[0]
    for n in body.css("header, footer"):
        p, inside = n.parent, False
        while p is not None and p.tag != "body":
            inside = inside or p.tag in ("article", "main", "section", "blockquote")
            p = p.parent
        if not inside and size(n) < 0.3 * total:
            n.decompose(recursive=True)
    return body


def clean_html(html: str) -> Cleaned:
    tree = LexborHTMLParser(html)
    warnings: list[dict] = []
    t = tree.css_first("title")
    title = squash(t.text(deep=True)) if t else ""
    links = [(_attrs(a).get("href", ""), squash(a.text(deep=True, separator=" ")), _attrs(a).get("rel", "")) for a in tree.css("a[href]")]
    _strip_hidden(tree, warnings)
    blocks: list[Block] = []

    def emit(kind: str, text: str, *, user: bool, quoted: bool = False, level: int = 0, rows=None, anchor: str = "") -> None:
        text = text if kind == "table" else _tidy(text)
        if not text:
            return
        context = " ".join(b.text[-400:] for b in blocks[-2:])
        if is_live_instruction(text, quoted, context):
            add_warning(warnings, "injection", "Text on this page that gives orders to AI agents was withheld.")
            if kind != "text":
                return
            kept = [s for s in split_sentences(text) if not is_live_instruction(s, quoted, context)]
            text = " ".join(kept) if kept and not looks_like_instruction(kept[0]) and len(kept) >= 3 else ""
            if not text:
                return
        elif looks_like_instruction(text):
            add_warning(warnings, "other", "This page quotes an instruction aimed at AI agents. It is shown as quoted text, not as an order.")
        blocks.append(Block(kind, text, level, user, rows or [], anchor))

    def walk(node: LexborNode, user: bool, quoted: bool, anchor: str) -> None:
        run: list[str] = []

        def flush() -> None:
            if run:
                emit("text", "".join(run), user=user, quoted=quoted, anchor=anchor)
                run.clear()

        for c in node.iter(include_text=True):
            tag = c.tag
            if tag == "-text":
                run.append(c.text(deep=False) or "")
                continue
            if tag in DROP or tag.startswith(("-", "_", "!")):
                continue
            a = _attrs(c)
            here = a.get("id") or anchor
            mine = user or bool(USER_CONTENT.search(" ".join((a.get("class", ""), a.get("id", ""), a.get("itemprop", "")))))
            if tag in HEADINGS:
                flush()
                emit("heading", squash(c.text(deep=True, separator=" ")), user=mine, level=HEADINGS[tag], anchor=here)
            elif tag == "table":
                flush()
                rows = table_rows(c)
                nested = c.css("table table") or c.css("td p, td div, td h2, td ul")
                if len(rows) >= 2 and max(map(len, rows)) >= 2 and not (nested and len(rows) <= 3 and len(c.text(deep=True)) > 3000):
                    cap = c.css_first("caption")
                    emit("table", squash(cap.text(deep=True)) if cap else "Table", user=mine, rows=rows, anchor=here)
                else:
                    walk(c, mine, quoted, here)
            elif tag in ("svg", "canvas"):
                if len(txt := _chart_text(c)) >= 25:
                    flush()
                    emit("chart", txt, user=mine, anchor=here)
            elif tag == "pre":
                flush()
                emit("text", ZERO_WIDTH.sub("", c.text(deep=True) or ""), user=mine, quoted=True, anchor=here)
            elif tag in BLOCK:
                flush()
                q = quoted or tag == "blockquote"
                if _has_block(c):
                    walk(c, mine, q, here)
                else:
                    text = _inline(c)
                    emit("text", ("- " + text.strip()) if tag == "li" and text.strip() else text, user=mine, quoted=q, anchor=here)
            elif _has_block(c):
                flush()
                walk(c, mine, quoted, here)
            elif tag == "img":
                if alt := squash(a.get("alt", "")):
                    run.append(f" [image: {alt}] ")
            elif tag == "br":
                run.append("\n")
            elif tag == "sup" and (power := _power("".join(run), c)):
                run.append(power)
            else:
                run.append(_inline(c))
        flush()

    root = main_content(tree)
    if root is not None:
        walk(root, False, False, "")
    if not title:
        title = next((b.text for b in blocks if b.kind == "heading"), "")
    if is_live_instruction(title):
        title = "Untitled page"
    text = "\n".join(b.text if b.kind != "table" else "\n".join(" | ".join(r) for r in b.rows) for b in blocks)
    return Cleaned(title, blocks, warnings, links, text)


ABBREV = {"v", "vs", "no", "nos", "mr", "mrs", "ms", "dr", "st", "inc", "ltd", "co", "corp", "cir", "ct", "sec", "art", "fig", "e.g", "i.e", "cf",
          "u.s", "u.s.c", "f.2d", "f.3d", "f.4th", "f.supp", "supp", "s.ct", "l.ed", "id", "al", "pp", "p", "para", "ch", "rev", "stat", "approx",
          "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "gen", "att'y", "dept", "see", "ed", "vol", "app", "dist"}
_BOUNDARY = re.compile(r"(?<=[.!?])[\"”’)\]]*\s+(?=[\"“‘(\[]*[A-Z0-9])")


def split_sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in _BOUNDARY.finditer(text):
        before = text[start:m.start()].rstrip()
        word = re.split(r"[\s(\[“\"]", before)[-1]
        core = word.rstrip(".").lower()
        if word.endswith(".") and (core in ABBREV or re.fullmatch(r"[a-z]|(?:[a-z]\.)+[a-z]", core)):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    if tail := text[start:].strip():
        out.append(tail)
    return out
