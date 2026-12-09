import json
from dataclasses import dataclass


MAX_DIAGRAMS = 3
MAX_NODES = 7
MAX_LINKS = 9
DIAGRAM_TOKEN_BUDGET = 1200
KINDS = {
    "flowchart": "Flowchart",
    "timeline": "Timeline",
    "concept_map": "Concept map",
}

DIAGRAM_INSTRUCTIONS = (
    f"Return the Markdown summary in the summary field. Add at most {MAX_DIAGRAMS} diagrams "
    "only if they clarify a process, a chronology, or relationships supported by the notes. "
    "Use an empty diagrams list if none help. Use the same language as the notes and keep "
    "labels brief. For timelines, order nodes chronologically and leave links empty. "
    "For concept maps, put the main idea first. Link endpoints are zero-based node indices. "
    "Use an empty label when a link needs no description. Never invent steps or relationships."
)
RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "diagrams": {
            "type": "array",
            "maxItems": MAX_DIAGRAMS,
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "title": {"type": "string"},
                    "nodes": {
                        "type": "array", "minItems": 2, "maxItems": MAX_NODES,
                        "items": {"type": "string"},
                    },
                    "links": {
                        "type": "array", "maxItems": MAX_LINKS,
                        "items": {
                            "type": "object",
                            "properties": {
                                "start": {"type": "integer"},
                                "end": {"type": "integer"},
                                "label": {"type": "string"},
                            },
                            "required": ["start", "end", "label"],
                        },
                    },
                },
                "required": ["kind", "title", "nodes", "links"],
            },
        },
    },
    "required": ["summary", "diagrams"],
}


@dataclass(frozen=True)
class Link:
    start: int
    end: int
    label: str


@dataclass(frozen=True)
class Diagram:
    kind: str
    title: str
    nodes: tuple[str, ...]
    links: tuple[Link, ...]

    @property
    def type_label(self):
        return KINDS[self.kind]

    @property
    def rows(self):
        if self.kind == "concept_map":
            return [(0,), *[tuple(range(i, min(i + 3, len(self.nodes)))) for i in range(1, len(self.nodes), 3)]]

        # Put a flowchart step below its predecessors when the graph permits it.
        pending = list(range(len(self.nodes)))
        rows = []
        while pending:
            destinations = {link.end for link in self.links if link.start in pending}
            layer = [node for node in pending if node not in destinations]
            if not layer:
                layer = pending[:1]
            rows.extend(layer[i:i + 3] for i in range(0, len(layer), 3))
            pending = [node for node in pending if node not in layer]
        return rows


@dataclass(frozen=True)
class SummaryResult:
    text: str
    diagrams: tuple[Diagram, ...] = ()


def short_text(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def parse_diagram(data):
    if not isinstance(data, dict):
        return None
    kind = data.get("kind")
    title = short_text(data.get("title"), 90)
    nodes = data.get("nodes")
    if not isinstance(kind, str) or kind not in KINDS or not title:
        return None
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= MAX_NODES:
        return None
    labels = tuple(short_text(node, 90) for node in nodes)
    if not all(labels):
        return None
    if kind == "timeline":
        return Diagram(kind, title, labels, ())

    links = data.get("links")
    if not isinstance(links, list):
        return None

    valid_links = []
    seen = set()
    for edge in links[:MAX_LINKS]:
        if not isinstance(edge, dict):
            continue
        start, end = edge.get("start"), edge.get("end")
        if type(start) is not int or type(end) is not int:
            continue
        if start == end or not (0 <= start < len(labels) and 0 <= end < len(labels)):
            continue
        if (start, end) not in seen:
            seen.add((start, end))
            valid_links.append(Link(start, end, short_text(edge.get("label"), 60)))

    return Diagram(kind, title, labels, tuple(valid_links)) if valid_links else None


def parse_diagram_result(text):
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("summary"), str):
        raise ValueError("Expected a summary in the structured response.")

    diagrams = []
    output = data.get("diagrams")
    if isinstance(output, list):
        for entry in output[:MAX_DIAGRAMS]:
            diagram = parse_diagram(entry)
            if diagram is not None and diagram not in diagrams:
                diagrams.append(diagram)
    return SummaryResult(data["summary"].strip(), tuple(diagrams))
