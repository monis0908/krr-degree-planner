from __future__ import annotations

from pathlib import Path

from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import Graph, Literal


ONTOLOGY_PATH = Path(__file__).resolve().parent.parent / "kb" / "university_kb.ttl"


def load_graph(path: str | Path = ONTOLOGY_PATH) -> Graph:
    """Load the Turtle knowledge base and materialize OWL-RL inferences."""
    graph = Graph()
    graph.parse(Path(path), format="turtle")
    DeductiveClosure(OWLRL_Semantics).expand(graph)
    for triple in list(graph):
        if isinstance(triple[0], Literal):
            graph.remove(triple)
    return graph
