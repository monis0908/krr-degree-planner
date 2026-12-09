from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

from rdflib import Namespace


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.kb_loader import load_graph
from backend.reasoning_engine import (
    r1_transitive_prerequisite_inference,
    r2_direct_eligibility,
    r3_missing_prerequisite_diagnosis,
    r4_corequisite_satisfaction,
    r5_credit_limit_and_senior_standing,
    r6_degree_audit_and_plan,
)
from backend.sparql_queries import (
    run_all_courses,
    run_q1,
    run_q2,
    run_q3,
    run_q4,
    run_q5,
    run_q6,
)

BS = Namespace("http://nust.edu.pk/bsai#")


def _display_value(value: Any) -> str:
    if hasattr(value, "toPython"):
        return str(value.toPython())
    return str(value)


def _print_rows(label: str, rows: list[dict[str, Any]], limit: int = 12) -> None:
    print(f"\n{label} ({len(rows)} rows)")
    for row in rows[:limit]:
        print("  " + " | ".join(
            f"{key}={_display_value(value)}" for key, value in row.items()
        ))
    if len(rows) > limit:
        print(f"  ... {len(rows) - limit} additional rows")


def _profile_through(courses: list[dict[str, Any]], semester: int) -> list[str]:
    return [
        str(course["code"])
        for course in courses
        if int(course["recommendedSemester"]) <= semester
    ]


def run_demo(triple_count: int) -> None:
    graph = load_graph()
    courses = run_all_courses(graph)
    senior = _profile_through(courses, 6)

    triples = sorted(
        graph.triples((BS.Course_CS_101, None, None)),
        key=lambda triple: tuple(map(str, triple)),
    )
    print("Sample stored triples for CS-101")
    for subject, predicate, object_ in triples[:triple_count]:
        print(f"  {subject} {predicate} {object_}")

    query_rows = {
        "Q1 — prerequisite chain for CS-421": run_q1(graph, "CS-421"),
        "Q2 — senior eligibility in Fall": run_q2(graph, senior, "Fall"),
        "Q3 — top downstream bottlenecks": run_q3(graph)[:10],
        "Q4 — senior degree audit": run_q4(graph, senior),
        "Q5 — missing chain to CS-482": run_q5(graph, "CS-482", senior),
        "Q6 — courses offered in Fall": run_q6(graph, "Fall"),
    }
    for label, rows in query_rows.items():
        _print_rows(label, rows)

    rules = [
        r1_transitive_prerequisite_inference(graph, "CS-421"),
        r2_direct_eligibility(graph, "CS-481", senior, "Fall"),
        r3_missing_prerequisite_diagnosis(graph, "CS-482", senior),
        r4_corequisite_satisfaction(graph, "CS-102", senior, []),
        r5_credit_limit_and_senior_standing(graph, senior, ["CS-481"]),
        r6_degree_audit_and_plan(graph, senior, ["Fall", "Spring"]),
    ]
    for result in rules:
        print(f"\n{result.rule}: decision={result.decision}")
        for line in result.trace:
            print(f"  {line}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Demonstrate the ontology-backed BSAI KRR planner."
    )
    parser.add_argument(
        "--triples",
        type=int,
        default=8,
        help="Number of stored ontology triples to display.",
    )
    args = parser.parse_args()
    if args.triples < 0:
        parser.error("--triples must be zero or greater.")
    run_demo(args.triples)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
