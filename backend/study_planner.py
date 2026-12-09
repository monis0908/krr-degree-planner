from __future__ import annotations

from bisect import insort
from typing import Any, Sequence

from rdflib import Graph

from backend.reasoning_engine import (
    DEFAULT_CREDIT_LIMIT,
    r3_missing_prerequisite_diagnosis,
    r4_corequisite_satisfaction,
    r5_credit_limit_and_senior_standing,
    r6_degree_audit_and_plan,
)
from backend.sparql_queries import (
    category_audit_complete,
    completed_facts,
    run_all_courses,
    run_prerequisite_edges,
    run_q6,
)


def _topological_order(
    courses: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> list[str]:
    course_codes = {str(course["code"]) for course in courses}
    semester_rank = {
        str(course["code"]): int(course["recommendedSemester"])
        for course in courses
    }
    prerequisites = {code: set() for code in course_codes}
    dependents = {code: set() for code in course_codes}
    for edge in edges:
        course = str(edge["courseCode"])
        prerequisite = str(edge["prerequisiteCode"])
        prerequisites[course].add(prerequisite)
        dependents[prerequisite].add(course)

    indegree = {code: len(prerequisites[code]) for code in course_codes}
    ready = sorted(
        (semester_rank[code], code)
        for code in course_codes
        if indegree[code] == 0
    )
    ordered: list[str] = []
    while ready:
        _, course = ready.pop(0)
        ordered.append(course)
        for dependent in dependents[course]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                insort(ready, (semester_rank[dependent], dependent))

    if len(ordered) != len(course_codes):
        raise ValueError("The ontology contains a prerequisite cycle.")
    return ordered


def _term_after(semester: str) -> str:
    return "Spring" if semester == "Fall" else "Fall"


def generate_study_plan(
    graph: Graph,
    completed_course_codes: Sequence[str],
    start_semester: str = "Fall",
    max_credits: int = DEFAULT_CREDIT_LIMIT,
) -> dict[str, Any]:
    """Create a prerequisite-ordered plan and a category-level degree audit."""
    if start_semester not in {"Fall", "Spring"}:
        raise ValueError("Start semester must be Fall or Spring.")
    if max_credits < 0:
        raise ValueError("Credit limit cannot be negative.")

    courses = run_all_courses(graph)
    if not courses:
        raise RuntimeError("The ontology contains no courses.")
    course_by_code = {str(course["code"]): course for course in courses}
    completed, completed_hours = completed_facts(graph, completed_course_codes)

    full_order = _topological_order(courses, run_prerequisite_edges(graph))
    remaining = set(course_by_code) - completed
    topological_order = [code for code in full_order if code in remaining]

    cap_check = r5_credit_limit_and_senior_standing(
        graph,
        completed_course_codes,
        [],
        max_credits,
    )
    effective_limit = int(cap_check.facts[0]["effectiveCreditLimit"])
    scheduled_terms: list[dict[str, Any]] = []
    semester = start_semester
    no_progress_terms = 0
    max_terms = max(8, 2 * len(courses))

    for sequence in range(1, max_terms + 1):
        if not remaining:
            break
        audit_and_hook = r6_degree_audit_and_plan(
            graph,
            sorted(completed),
            [semester],
            max_credits,
        )
        hook = audit_and_hook.facts[0]["multiSemesterPlan"][0]
        selected = set(hook["courses"])
        ordered_selected = [code for code in topological_order if code in selected]
        corequisite_courses = {
            str(row["courseCode"])
            for row in run_q6(graph, semester)
            if row.get("corequisiteCode") is not None
        }
        corequisite_checks = [
            r4_corequisite_satisfaction(
                graph,
                code,
                sorted(completed),
                ordered_selected,
            )
            for code in ordered_selected
            if code in corequisite_courses
        ]
        if any(not result.decision for result in corequisite_checks):
            raise RuntimeError("Planner produced a semester with an unmet corequisite.")
        load_check = r5_credit_limit_and_senior_standing(
            graph,
            sorted(completed),
            ordered_selected,
            max_credits,
        )
        if not load_check.decision:
            raise RuntimeError("Planner produced a semester that violates R5.")
        reasoning = audit_and_hook.trace[:]
        reasoning.extend(
            line for result in corequisite_checks for line in result.trace
        )
        reasoning.extend(load_check.trace)
        term_courses = [course_by_code[code] for code in ordered_selected]
        scheduled_terms.append(
            {
                "sequence": sequence,
                "semester": semester,
                "courses": [
                    {
                        "code": str(course["code"]),
                        "title": str(course["title"]),
                        "credits": int(course["credits"]),
                        "category": str(course["category"]),
                    }
                    for course in term_courses
                ],
                "creditHours": int(load_check.facts[0]["plannedCreditHours"]),
                "reasoning": reasoning,
            }
        )

        if ordered_selected:
            completed.update(ordered_selected)
            remaining.difference_update(ordered_selected)
            no_progress_terms = 0
        else:
            no_progress_terms += 1
            if no_progress_terms >= 2:
                break
        semester = _term_after(semester)

    final_audit = r6_degree_audit_and_plan(
        graph,
        sorted(completed),
        [],
        max_credits,
    )
    audit = final_audit.facts[0]["audit"]
    unplanned = []
    for code in topological_order:
        if code in remaining:
            diagnosis = r3_missing_prerequisite_diagnosis(
                graph,
                code,
                sorted(completed),
            )
            unplanned.append(
                {
                    "courseCode": code,
                    "missingPrerequisites": diagnosis.facts,
                    "reasoning": diagnosis.trace,
                }
            )

    return {
        "schedule": scheduled_terms,
        "audit": audit,
        "auditComplete": category_audit_complete(audit),
        "progress": {
            "completedCourses": len(completed),
            "requiredCourses": len(courses),
            "completedCreditHours": completed_hours
            + sum(
                int(course_by_code[code]["credits"])
                for term in scheduled_terms
                for code in (item["code"] for item in term["courses"])
            ),
            "requiredCreditHours": sum(int(course["credits"]) for course in courses),
        },
        "effectiveCreditLimit": effective_limit,
        "topologicalOrder": topological_order,
        "unplannedCourses": unplanned,
    }
