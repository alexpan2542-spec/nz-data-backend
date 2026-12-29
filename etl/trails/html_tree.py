"""A tiny HTML tree for the DOC page parser, built on Python's own html.parser.

Why not BeautifulSoup or lxml? We only need "find elements by tag, class or attribute
and read their text", and DOC's pages are clean HTML. This is ~100 lines with no new
package to install, and easy to read.

    root = build_tree(html)
    title = root.find("doc-page-title")
    title.text()                        # "McIntosh Hut"
    root.find_all("div", cls="block")   # every <div class="... block ...">
"""

import re
from collections.abc import Iterator
from html.parser import HTMLParser

# Elements that never have an end tag (<img>, <br>...)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
# Elements whose text is code, not page text
SKIP_TEXT = {"script", "style", "template-code"}
# Block elements: their text is kept apart from the text around them
BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th", "br"}


class Node:
    """One element: its tag, attributes and children (Nodes and text strings)."""

    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict[str, str] | None = None, parent: "Node | None" = None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[Node | str] = []
        self.parent = parent

    def __repr__(self) -> str:
        return f"<{self.tag} {self.attrs}>"

    def get(self, name: str, default: str | None = None) -> str | None:
        return self.attrs.get(name, default)

    def has_class(self, name: str) -> bool:
        return name in (self.attrs.get("class") or "").split()

    def elements(self) -> list["Node"]:
        """The child elements (no text)."""
        return [c for c in self.children if isinstance(c, Node)]

    def iter(self) -> Iterator["Node"]:
        """This element and every element inside it, in page order."""
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter()

    def find_all(
        self, tag: str | None = None, cls: str | None = None, **attrs: str
    ) -> list["Node"]:
        """Elements inside this one (not itself) with this tag, class and attributes.
        Attribute names with '-' are written with '_': header_text="..."."""
        wanted = {k.replace("_", "-"): v for k, v in attrs.items()}
        found = []
        for node in self.iter():
            if node is self:
                continue
            if tag and node.tag != tag:
                continue
            if cls and not node.has_class(cls):
                continue
            if any(node.attrs.get(k) != v for k, v in wanted.items()):
                continue
            found.append(node)
        return found

    def find(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> "Node | None":
        found = self.find_all(tag, cls, **attrs)
        return found[0] if found else None

    def text(self) -> str:
        """All the text inside, with spaces tidied: '<p><b>20.2 km</b> one way</p>' ->
        '20.2 km one way'."""
        parts: list[str] = []
        self._collect_text(parts)
        return clean("".join(parts))

    def _collect_text(self, parts: list[str]) -> None:
        if self.tag in SKIP_TEXT:
            return
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                if child.tag in BLOCK:
                    parts.append(" ")
                child._collect_text(parts)
                if child.tag in BLOCK:
                    parts.append(" ")


def clean(text: str) -> str:
    """Tidy spaces: non-breaking spaces become normal ones, runs of space become one."""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)  # "&rsquo;" -> "’" in text and attributes
        self.root = Node("#root")
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <doc-alerts ... /> : an element with no children
        self.current.children.append(Node(tag, {k: v or "" for k, v in attrs}, self.current))

    def handle_endtag(self, tag: str) -> None:
        # Close the nearest open element with this tag. An end tag with no open element
        # (broken HTML) is ignored instead of closing the wrong things.
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def build_tree(html: str) -> Node:
    """Parse HTML into a tree; returns the root (a '#root' node holding the page)."""
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root
