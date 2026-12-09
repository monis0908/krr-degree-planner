from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.kb_loader import load_graph
from backend.reasoning_engine import (
    r2_direct_eligibility,
    r4_corequisite_satisfaction,
    r5_credit_limit_and_senior_standing,
)
from backend.sparql_queries import course_facts
from backend.study_planner import generate_study_plan


CASES_PATH = ROOT / "tests" / "test_cases.json"
RESULTS_PATH = ROOT / "tests" / "evaluation_results.csv"
FIELDS = ["Test ID", "Scenario", "Input", "Expected", "Actual", "Pass/Fail"]


def evaluate_case(case: dict[str, Any], graph) -> dict[str, str]:
    case_type = case["type"]
    data = case["input"]
    expected = case["expected"]

    try:
        if case_type == "eligibility":
            course_code = data["course_code"]
            planned = list(dict.fromkeys(data.get("planned_courses", [])))
            if course_code not in planned:
                planned.append(course_code)
            eligibility = r2_direct_eligibility(
                graph,
                course_code,
                data.get("completed_courses", []),
                data["target_semester"],
            )
            corequisites = r4_corequisite_satisfaction(
                graph,
                course_code,
                data.get("completed_courses", []),
                planned,
            )
            credit_check = r5_credit_limit_and_senior_standing(
                graph,
                data.get("completed_courses", []),
                planned,
                data.get("max_credits", 18),
            )
            actual = (
                "eligible"
                if eligibility.decision
                and corequisites.decision
                and credit_check.decision
                else "ineligible"
            )
        elif case_type == "credit_limit":
            result = r5_credit_limit_and_senior_standing(
                graph,
                data.get("completed_courses", []),
                data["planned_courses"],
                data.get("max_credits", 18),
            )
            actual = "within_limit" if result.decision else "limit_exceeded"
        elif case_type == "invalid_course":
            course_facts(graph, data["course_code"])
            actual = "valid_input"
        elif case_type == "all_completed":
            result = generate_study_plan(
                graph,
                data["completed_courses"],
                max_credits=data.get("max_credits", 18),
            )
            actual = (
                "complete"
                if result["auditComplete"]
                and not result["schedule"]
                and not result["unplannedCourses"]
                else "incomplete"
            )
        else:
            raise ValueError(f"Unknown evaluation case type: {case_type}")
    except ValueError:
        actual = "invalid_input"

    return {
        "Test ID": case["id"],
        "Scenario": case["scenario"],
        "Input": json.dumps(data, separators=(",", ":"), sort_keys=True),
        "Expected": expected,
        "Actual": actual,
        "Pass/Fail": "Pass" if actual == expected else "Fail",
    }


def _print_table(rows: list[dict[str, str]]) -> None:
    widths = {
        field: max(
            len(field),
            *(min(len(row[field]), 72) for row in rows),
        )
        for field in FIELDS
    }
    print(" | ".join(field.ljust(widths[field]) for field in FIELDS))
    print("-+-".join("-" * widths[field] for field in FIELDS))
    for row in rows:
        values = []
        for field in FIELDS:
            value = row[field]
            if len(value) > widths[field]:
                value = value[: widths[field] - 3] + "..."
            values.append(value.ljust(widths[field]))
        print(" | ".join(values))


def main() -> int:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    graph = load_graph()
    rows = [evaluate_case(case, graph) for case in cases]
    with RESULTS_PATH.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    _print_table(rows)
    passed = sum(row["Pass/Fail"] == "Pass" for row in rows)
    accuracy = 100 * passed / len(rows) if rows else 0
    print(f"\nInference accuracy: {accuracy:.2f}% ({passed}/{len(rows)} cases)")
    print(f"Saved results to {RESULTS_PATH.relative_to(ROOT)}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
