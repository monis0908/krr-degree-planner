from __future__ import annotations

import argparse
from pathlib import Path
import sys

from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import Graph, Literal, Namespace, RDF


BS = Namespace("http://nust.edu.pk/bsai#")
ONTOLOGY_PATH = Path(__file__).parent / "ontology" / "bsai.ttl"
STUDENT = BS.CurrentStudent

COURSE_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course ?code ?title ?credits ?term
WHERE {
  ?course a bsai:Course ;
          bsai:courseCode ?code ;
          bsai:courseTitle ?title ;
          bsai:credits ?credits ;
          bsai:offeredTerm ?term ;
          bsai:partOfProgram bsai:BSAI .
}
ORDER BY ?code
"""

ELIGIBLE_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course ?code ?title ?credits ?term
WHERE {
  bsai:CurrentStudent bsai:eligibleFor ?course .
  ?course bsai:courseCode ?code ;
          bsai:courseTitle ?title ;
          bsai:credits ?credits ;
          bsai:offeredTerm ?term ;
          bsai:partOfProgram bsai:BSAI .
  FILTER NOT EXISTS { bsai:CurrentStudent bsai:completed ?course }
}
ORDER BY ?code
"""

PREREQUISITE_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?required ?code ?title
WHERE {
  ?course bsai:courseCode ?course_code ;
          bsai:hasPrerequisite ?required .
  ?required bsai:courseCode ?code ;
            bsai:courseTitle ?title .
}
ORDER BY ?code
"""

ELIGIBILITY_CHECK_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
ASK { bsai:CurrentStudent bsai:eligibleFor ?course . }
"""

COMPLETION_CHECK_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
ASK { bsai:CurrentStudent bsai:completed ?course . }
"""

COURSE_LOOKUP_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course
WHERE { ?course a bsai:Course ; bsai:courseCode ?course_code . }
"""

PROGRAM_LIMIT_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?limit
WHERE { bsai:BSAI bsai:recommendedCreditLimit ?limit . }
"""


class DegreePlanner:
    def __init__(self, ontology_path: Path = ONTOLOGY_PATH) -> None:
        self.graph = Graph()
        self.graph.parse(ontology_path, format="turtle")
        self.graph.bind("bsai", BS)
        self.graph.add((STUDENT, RDF.type, BS.Student))

    def _course(self, course_code: str):
        rows = self.graph.query(
            COURSE_LOOKUP_QUERY,
            initBindings={"course_code": Literal(course_code)},
        )
        course = next(iter(rows), None)
        if course is None:
            raise ValueError(f"Unknown course code: {course_code}")
        return course.course

    def add_completed_courses(self, course_codes: list[str]) -> None:
        for code in course_codes:
            self.graph.add((STUDENT, BS.completed, self._course(code)))

    def infer(self) -> None:
        DeductiveClosure(OWLRL_Semantics).expand(self.graph)
        rule = self.graph.value(BS.EligibilityRule, BS.ruleText)
        if rule is None:
            raise RuntimeError("The ontology does not define an eligibility rule.")
        inferred = self.graph.query(str(rule))
        for triple in inferred:
            self.graph.add(triple)

    def list_courses(self) -> None:
        print("BSAI catalog (illustrative sample)")
        for row in self.graph.query(COURSE_QUERY):
            print(f"{row.code}: {row.title} ({row.credits} credits, {row.term})")

    def check_eligibility(self, course_code: str) -> bool:
        course = self._course(course_code)
        self.infer()
        eligible = bool(
            self.graph.query(
                ELIGIBILITY_CHECK_QUERY,
                initBindings={"course": course},
            )
        )
        prerequisites = self.graph.query(
            PREREQUISITE_QUERY,
            initBindings={"course_code": Literal(course_code)},
        )
        requirements = list(prerequisites)
        print(f"Reasoning trace for {course_code}:")
        if not requirements:
            print("- The ontology defines no prerequisites for this course.")
        for requirement in requirements:
            completed = bool(
                self.graph.query(
                    COMPLETION_CHECK_QUERY,
                    initBindings={"course": requirement.required},
                )
            )
            status = "completed" if completed else "not completed"
            print(f"- {requirement.code} ({requirement.title}): {status}.")
        if eligible:
            print("- Inference rule: every prerequisite is completed; eligible.")
        else:
            print("- Inference rule: at least one prerequisite is unmet; not eligible.")
        return eligible

    def recommend(self, max_credits: int | None) -> None:
        if max_credits is None:
            row = next(iter(self.graph.query(PROGRAM_LIMIT_QUERY)), None)
            if row is None:
                raise RuntimeError("The ontology does not define a credit limit.")
            max_credits = int(row.limit)
        self.infer()
        rows = list(self.graph.query(ELIGIBLE_QUERY))
        selected = []
        total_credits = 0
        for row in rows:
            credits = int(row.credits)
            if total_credits + credits <= max_credits:
                selected.append(row)
                total_credits += credits
        print(f"Eligible recommendations ({total_credits}/{max_credits} credits):")
        if not selected:
            print("- No eligible courses fit within the requested credit limit.")
            return
        for row in selected:
            print(f"- {row.code}: {row.title} ({row.credits} credits, {row.term})")
        print("Reasoning trace: each recommendation was inferred eligible because all")
        print("ontology-defined prerequisites are in the completed-course record.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ontology-driven BS Artificial Intelligence degree planner."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list-courses", help="List courses in the ontology.")

    check = commands.add_parser("check", help="Check course eligibility.")
    check.add_argument("course_code")
    check.add_argument("--completed", nargs="*", default=[])

    plan = commands.add_parser("plan", help="Recommend eligible courses.")
    plan.add_argument("--completed", nargs="*", default=[])
    plan.add_argument("--max-credits", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    planner = DegreePlanner()
    try:
        if args.command == "list-courses":
            planner.list_courses()
        else:
            planner.add_completed_courses(args.completed)
            if args.command == "check":
                return 0 if planner.check_eligibility(args.course_code) else 1
            if args.max_credits is not None and args.max_credits < 0:
                raise ValueError("--max-credits must be zero or greater.")
            planner.recommend(args.max_credits)
    except (ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
