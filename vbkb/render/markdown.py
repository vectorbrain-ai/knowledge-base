"""Markdown as HTML for the web page of the dossier: the simple form the page `_Project.md` uses.

Pure: text in, HTML out; from outside only `markdown_html`.
"""

import html
import re
from collections.abc import Sequence

_WIKILINK = re.compile(r"\[\[([^\]|#]*)(?:[#|]([^\]]*))?\]\]")
_COMMENT = re.compile(r"%%.*?%%", re.DOTALL)
_CODE = re.compile(r"`([^`]+)`")
_REFERENCE = re.compile(r"&amp;(#\d+;)")  # `&#42;`, after escaping: a character without effect
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_BOX = re.compile(r"^\[!(\w+)\][+-]?[ \t]*(.*)$")
_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _inline(line: str) -> str:
    line = _WIKILINK.sub(lambda t: t[2] if "|" in t[0] else t[1], line)
    pieces = _CODE.split(line)
    result = []
    for number, piece in enumerate(pieces):
        if number % 2:
            result.append(f"<code>{html.escape(piece)}</code>")
            continue
        masked = _REFERENCE.sub(r"&\1", html.escape(piece))
        masked = _BOLD.sub(r"<strong>\1</strong>", masked)
        result.append(_ITALIC.sub(r"<em>\1</em>", masked))
    return "".join(result)


def markdown_html(source: str) -> str:
    """A simple Markdown as HTML: headings, paragraphs, lists, tables, emphasis,
    callout boxes (`> [!type] Title` as a quote with bold type, as in the recording);
    wikilinks appear as text. Everything is escaped."""
    lines = _COMMENT.sub("", source.replace("\r\n", "\n")).split("\n")
    return _blocks(lines)


def _blocks(lines: Sequence[str]) -> str:
    output: list[str] = []
    paragraph: list[str] = []

    def paragraph_finish() -> None:
        if paragraph:
            output.append("<p>" + "<br>\n".join(_inline(z.strip()) for z in paragraph) + "</p>")
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            paragraph_finish()
        elif (hit := _HEADING.fullmatch(line.strip())) and line.lstrip().startswith("#"):
            paragraph_finish()
            level = len(hit[1])
            output.append(f"<h{level}>{_inline(hit[2])}</h{level}>")
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            paragraph_finish()
            output.append("<hr>")
        elif line.lstrip().startswith(">"):
            paragraph_finish()
            end = _citation_end(lines, i)
            output.append(_citation([re.sub(r"^\s*> ?", "", z) for z in lines[i:end]]))
            i = end - 1
        elif "|" in line and i + 1 < len(lines) and _SEPARATOR.match(lines[i + 1]):
            paragraph_finish()
            end = i + 2
            while end < len(lines) and "|" in lines[end] and lines[end].strip():
                end += 1
            output.append(_table(lines[i], lines[i + 2 : end]))
            i = end - 1
        elif _LIST.match(line):
            paragraph_finish()
            end = _list_end(lines, i)
            points: list[tuple[str, bool]] = []  # (line, at a blank line)
            to_empty_line = False
            for z in lines[i:end]:
                if not z.strip():
                    points[-1] = (points[-1][0], True)
                    to_empty_line = True
                elif _LIST.match(z):
                    points.append((z, to_empty_line))
                    to_empty_line = False
            output.append(_list(points))
            i = end - 1
        else:
            paragraph.append(line)
        i += 1
    paragraph_finish()
    return "\n".join(output)


def _list_end(lines: Sequence[str], beginning: int) -> int:
    """The end of the list from `beginning`: list items and indented continuation lines; blank
    lines belong to it if a list item follows again (as in the recording)."""
    end = beginning
    while end < len(lines):
        line = lines[end]
        if _LIST.match(line) or (line.startswith("  ") and line.strip()):
            end += 1
            continue
        further = end
        while further < len(lines) and not lines[further].strip():
            further += 1
        if further == end or further == len(lines) or not _LIST.match(lines[further]):
            return end
        end = further
    return end


def _is_box(line: str) -> bool:
    return _BOX.match(re.sub(r"^\s*> ?", "", line).strip()) is not None


def _citation_end(lines: Sequence[str], beginning: int) -> int:
    """The end of the quote from `beginning`; callout boxes with only blank lines between them
    belong to one quote (as in the recording)."""
    end = beginning
    while end < len(lines) and lines[end].lstrip().startswith(">"):
        end += 1
    if not _is_box(lines[beginning]):
        return end
    while True:
        further = end
        while further < len(lines) and not lines[further].strip():
            further += 1
        if further == end or further == len(lines) or not _is_box(lines[further]):
            return end
        end = further
        while end < len(lines) and lines[end].lstrip().startswith(">"):
            end += 1


def _citation(lines: Sequence[str]) -> str:
    """A quote. Callout boxes as in the recording: per box a paragraph that begins with
    "<strong>type:</strong>" and the rest of the header line; the lines below stand raw
    (hyphens as text), only escaped and emphasized; a blank line begins a new paragraph."""
    if not lines or _BOX.match(lines[0].strip()) is None:
        return f"<blockquote>\n{_blocks(lines)}\n</blockquote>"
    paragraphs: list[list[str]] = []
    for line in lines:
        line = line.strip()
        if box := _BOX.match(line):
            remainder = line[box.end(1) + 1 :]
            paragraphs.append(
                [f"<strong>{html.escape(box[1].lower())}:</strong>{_inline(remainder)}"]
            )
        elif not line:
            paragraphs.append([])
        else:
            paragraphs[-1].append(_inline(line))
    content = "\n".join("<p>" + "\n".join(a) + "</p>" for a in paragraphs if a)
    return f"<blockquote>\n{content}\n</blockquote>"


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|").removesuffix("|")
    return [z.strip() for z in re.split(r"(?<!\\)\|", line)]


def _table(header: str, lines: Sequence[str]) -> str:
    html_header = "".join(f"<th>{_inline(z)}</th>" for z in _cells(header))
    html_lines = [
        "<tr>" + "".join(f"<td>{_inline(z)}</td>" for z in _cells(line)) + "</tr>" for line in lines
    ]
    return (
        f"<table><thead><tr>{html_header}</tr></thead><tbody>"
        + "".join(html_lines)
        + "</tbody></table>"
    )


_NUMBER_POINT = re.compile(r"(\d+)\.\s+(.*)")


def _list(points: Sequence[tuple[str, bool]]) -> str:
    """A list as in the recording: indentation under four spaces stays in the same flat
    list, only every four spaces creates a sublist; an item "- 1. ..." becomes its own
    numbered
    list in the item (`start` from a number other than 1). Blank lines between items do not
    end the list; an item directly before or after one (at a blank line) stands as its own
    paragraph `<li>\\n<p>…</p>\\n</li>`."""
    output: list[str] = []
    stack: list[tuple[int, str]] = []  # (level, tag)
    for line, at_empty_line in points:
        hit = _LIST.match(line)
        level, mark, content = len(hit[1].expandtabs(4)) // 4, hit[2], hit[3]
        day = "ol" if mark[0].isdigit() else "ul"
        while stack and level < stack[-1][0]:
            output.append(f"</li>\n</{stack.pop()[1]}>\n")
        if stack and level == stack[-1][0]:
            output.append("</li>\n")
        else:
            output.append(f"\n<{day}>\n" if stack else f"<{day}>\n")
            stack.append((level, day))
        point = _point(content)
        output.append(f"<li>\n<p>{point}</p>\n" if at_empty_line else f"<li>{point}")
    closing = [f"</li>\n</{day}>" for _, day in reversed(stack)]
    return "".join(output) + "\n".join(closing)


def _point(content: str) -> str:
    number = _NUMBER_POINT.fullmatch(content)
    if number is None:
        return _inline(content)
    start = "" if int(number[1]) == 1 else f' start="{int(number[1])}"'
    return f"\n<ol{start}>\n<li>{_inline(number[2])}</li>\n</ol>\n"
