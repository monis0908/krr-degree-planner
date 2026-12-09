from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Sequence

from rdflib import Graph

from backend.sparql_queries import (
    category_audit_complete,
    completed_facts,
    corequisites_for_course,
    course_facts,
    course_uri,
    run_q1,
    run_q2,
    run_q4,
    run_q5,
    run_q6,
)


DEFAULT_CREDIT_LIMIT = 18
HARD_CREDIT_LIMIT = 21


@dataclass
class ReasoningResult:
    rule: str
    decision: bool
    trace: list[str] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)


def r1_transitive_prerequisite_inference(
    graph: Graph,
    course_code: str,
) -> ReasoningResult:
    """R1: infer every prerequisite reachable through hasPrerequisite+."""
    prerequisites = run_q1(graph, course_code)
    trace = [
        f"Fact: {row['code']} ({row['title']}) is a prerequisite of {course_code}."
        for row in prerequisites
    ]
    trace.append(
        "R1 fired: SPARQL property-path closure found transitive prerequisites."
        if prerequisites
        else f"R1 evaluated: {course_code} has no prerequisite chain."
    )
    return ReasoningResult("R1", bool(prerequisites), trace, prerequisites)


def r2_direct_eligibility(
    graph: Graph,
    course_code: str,
    completed_course_codes: Sequence[str],
    target_semester: str,
) -> ReasoningResult:
    """R2: check completion, prerequisites, semester offering, and credit standing."""
    completed, completed_hours = completed_facts(graph, completed_course_codes)
    details = course_facts(graph, course_code)
    prerequisites = run_q1(graph, course_code)
    missing = [row for row in prerequisites if str(row["code"]) not in completed]
    offered = any(
        str(row["courseCode"]) == course_code
        for row in run_q6(graph, target_semester)
    )
    minimum = int(details["minimum"])
    not_completed = course_code not in completed
    credit_standing = completed_hours >= minimum
    eligible_query_codes = {
        str(row["code"])
        for row in run_q2(graph, completed_course_codes, target_semester)
    }
    decision = (
        not_completed
        and not missing
        and offered
        and credit_standing
        and course_code in eligible_query_codes
    )
    trace = [
        f"Fact: {course_code} is {'not completed' if not_completed else 'already completed'}.",
        f"Fact: prerequisite check found {len(missing)} unmet of {len(prerequisites)} inferred prerequisites.",
        f"Fact: {course_code} is {'offered' if offered else 'not offered'} in {target_semester} (or Both).",
        f"Fact: completed credit hours are {completed_hours}; course minimum is {minimum}.",
        f"R2 fired: course is {'eligible' if decision else 'not eligible'} under all direct eligibility conditions.",
    ]
    trace.extend(
        f"Blocking prerequisite: {row['code']} ({row['title']})." for row in missing
    )
    facts = [
        {
            "courseCode": course_code,
            "completed": not not_completed,
            "missingPrerequisites": [str(row["code"]) for row in missing],
            "offeredInTargetSemester": offered,
            "completedCreditHours": completed_hours,
            "minimumCompletedCredits": minimum,
            "eligibleByQ2": course_code in eligible_query_codes,
        }
    ]
    return ReasoningResult("R2", decision, trace, facts)


def r3_missing_prerequisite_diagnosis(
    graph: Graph,
    target_course_code: str,
    completed_course_codes: Sequence[str],
) -> ReasoningResult:
    """R3: diagnose the incomplete prerequisite chain, ordered by depth."""
    blocking_chain = run_q5(graph, target_course_code, completed_course_codes)
    trace = [
        (
            f"Fact: depth {row['depth']} prerequisite {row['code']} "
            f"({row['title']}) is missing for {row['requiredBy']}."
        )
        for row in blocking_chain
    ]
    trace.append(
        f"R3 fired: found {len(blocking_chain)} blocking prerequisites."
        if blocking_chain
        else f"R3 evaluated: no blocking prerequisite remains for {target_course_code}."
    )
    return ReasoningResult("R3", not blocking_chain, trace, blocking_chain)


def r4_corequisite_satisfaction(
    graph: Graph,
    course_code: str,
    completed_course_codes: Sequence[str],
    same_semester_course_codes: Sequence[str],
) -> ReasoningResult:
    """R4: require each corequisite to be completed or scheduled together."""
    course_uri(graph, course_code)
    for code in same_semester_course_codes:
        course_uri(graph, code)
    completed, _ = completed_facts(graph, completed_course_codes)
    scheduled = set(same_semester_course_codes)
    corequisites = corequisites_for_course(graph, course_code)
    unsatisfied = [
        row
        for row in corequisites
        if str(row["code"]) not in completed and str(row["code"]) not in scheduled
    ]
    trace = [
        f"Fact: corequisite {row['code']} is "
        f"{'completed' if str(row['code']) in completed else 'scheduled this semester' if str(row['code']) in scheduled else 'missing'}."
        for row in corequisites
    ]
    trace.append(
        f"R4 fired: corequisites for {course_code} are "
        f"{'satisfied' if not unsatisfied else 'not satisfied'}."
    )
    if not corequisites:
        trace.insert(0, f"Fact: {course_code} has no ontology-defined corequisites.")
    facts = [
        {
            "courseCode": course_code,
            "corequisites": [str(row["code"]) for row in corequisites],
            "unsatisfied": [str(row["code"]) for row in unsatisfied],
        }
    ]
    return ReasoningResult("R4", not unsatisfied, trace, facts)


def r5_credit_limit_and_senior_standing(
    graph: Graph,
    completed_course_codes: Sequence[str],
    planned_course_codes: Sequence[str],
    credit_limit: int = DEFAULT_CREDIT_LIMIT,
) -> ReasoningResult:
    """R5: enforce the requested load (18 by default, capped at 21) and course thresholds."""
    if credit_limit < 0:
        raise ValueError("Credit limit cannot be negative.")
    _, completed_hours = completed_facts(graph, completed_course_codes)
    planned_facts = [course_facts(graph, code) for code in planned_course_codes]
    planned_hours = sum(int(row["credits"]) for row in planned_facts)
    effective_limit = min(credit_limit, HARD_CREDIT_LIMIT)
    standing_failures = [
        row
        for row in planned_facts
        if completed_hours < int(row["minimum"])
    ]
    within_limit = planned_hours <= effective_limit
    senior_standing = not standing_failures
    decision = within_limit and senior_standing
    trace = [
        f"Fact: planned load is {planned_hours} credit hours against an effective limit of {effective_limit}.",
        f"Fact: completed standing is {completed_hours} credit hours.",
    ]
    if credit_limit > HARD_CREDIT_LIMIT:
        trace.append(
            f"R5 applied the hard cap of {HARD_CREDIT_LIMIT} to the requested limit of {credit_limit}."
        )
    for row in standing_failures:
        trace.append(
            f"Fact: {row['code']} requires {row['minimum']} completed credit hours."
        )
    trace.append(
        f"R5 fired: credit limit and senior-standing checks "
        f"{'passed' if decision else 'failed'}."
    )
    facts = [
        {
            "plannedCreditHours": planned_hours,
            "requestedCreditLimit": credit_limit,
            "effectiveCreditLimit": effective_limit,
            "completedCreditHours": completed_hours,
            "standingFailures": [str(row["code"]) for row in standing_failures],
            "withinLimit": within_limit,
        }
    ]
    return ReasoningResult("R5", decision, trace, facts)


def build_multi_semester_plan(
    graph: Graph,
    completed_course_codes: Sequence[str],
    semesters: Sequence[str],
    credit_limit: int = DEFAULT_CREDIT_LIMIT,
) -> list[dict[str, Any]]:
    """Greedily schedule eligible ontology courses across the requested semesters."""
    if credit_limit < 0:
        raise ValueError("Credit limit cannot be negative.")
    effective_limit = min(credit_limit, HARD_CREDIT_LIMIT)
    completed = set(completed_course_codes)
    plan: list[dict[str, Any]] = []

    for semester in semesters:
        eligible_rows = run_q2(graph, completed, semester)
        eligible = {str(row["code"]): row for row in eligible_rows}
        corequisite_rows = run_q6(graph, semester)
        corequisites: dict[str, set[str]] = defaultdict(set)
        for row in corequisite_rows:
            if row.get("corequisiteCode") is not None:
                corequisites[str(row["courseCode"])].add(
                    str(row["corequisiteCode"])
                )

        scheduled: list[str] = []
        scheduled_hours = 0
        for code in sorted(eligible):
            if code in completed or code in scheduled:
                continue
            bundle: set[str] = set()
            pending = [code]
            possible = True
            while pending:
                current = pending.pop()
                if current in completed or current in scheduled or current in bundle:
                    continue
                if current not in eligible:
                    possible = False
                    break
                bundle.add(current)
                pending.extend(
                    corequisites.get(current, set())
                    - completed
                    - set(scheduled)
                    - bundle
                )
            bundle_hours = sum(int(eligible[item]["credits"]) for item in bundle) if possible else 0
            if possible and scheduled_hours + bundle_hours <= effective_limit:
                scheduled.extend(sorted(bundle))
                scheduled_hours += bundle_hours

        plan.append(
            {
                "semester": semester,
                "courses": scheduled,
                "creditHours": scheduled_hours,
            }
        )
        completed.update(scheduled)
    return plan


def r6_degree_audit_and_plan(
    graph: Graph,
    completed_course_codes: Sequence[str],
    semesters: Sequence[str],
    credit_limit: int = DEFAULT_CREDIT_LIMIT,
) -> ReasoningResult:
    """R6: run the category audit and expose a multi-semester planning hook."""
    audit = run_q4(graph, completed_course_codes)
    audit_complete = category_audit_complete(audit)
    plan = build_multi_semester_plan(
        graph,
        completed_course_codes,
        semesters,
        credit_limit,
    )
    trace = [
        f"Fact: {row['categoryName']} has {row['completedCredits']} of "
        f"{row['requiredCredits']} required credit hours."
        for row in audit
    ]
    trace.append(
        f"R6 audit fired: degree category requirements are "
        f"{'satisfied' if audit_complete else 'not yet satisfied'}."
    )
    for semester_plan in plan:
        trace.append(
            f"R6 plan hook: {semester_plan['semester']} schedules "
            f"{semester_plan['creditHours']} credit hours in {semester_plan['courses']}."
        )
    return ReasoningResult(
        "R6",
        audit_complete,
        trace,
        [{"audit": audit, "multiSemesterPlan": plan}],
    )
