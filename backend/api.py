from __future__ import annotations

from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from rdflib import Literal as RDFLiteral
from rdflib import URIRef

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
    Q1,
    Q2,
    Q3,
    Q4,
    Q5,
    Q6,
    course_facts,
    run_all_courses,
    run_q1,
    run_q2,
    run_q3,
    run_q4,
    run_q5,
    run_q6,
)
from backend.study_planner import generate_study_plan


app = FastAPI(
    title="BSAI Degree Planning API",
    description="Ontology-backed course eligibility and study planning.",
    version="1.0.0",
)
GRAPH = load_graph()


class EligibilityRequest(BaseModel):
    completed_courses: list[str] = Field(default_factory=list)
    target_semester: Literal["Fall", "Spring"]
    planned_courses: list[str] | None = None
    max_credits: int = Field(default=18, ge=0)
    course_code: str | None = None


class StudyPlanRequest(BaseModel):
    completed_courses: list[str] = Field(default_factory=list)
    start_semester: Literal["Fall", "Spring"] = "Fall"
    max_credits: int = Field(default=18, ge=0)


def _json_value(value):
    if isinstance(value, RDFLiteral):
        return value.toPython()
    if isinstance(value, URIRef):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _reasoning_payload(result):
    return _json_value(asdict(result))


@app.get("/courses")
def get_courses():
    rows = run_all_courses(GRAPH)
    return [
        {
            "code": str(row["code"]),
            "title": str(row["title"]),
            "credits": int(row["credits"]),
            "recommended_semester": int(row["recommendedSemester"]),
            "offered_in": str(row["offered"]),
            "category": str(row["category"]),
        }
        for row in rows
    ]


@app.post("/check-eligibility")
def check_eligibility(request: EligibilityRequest):
    candidates = list(
        dict.fromkeys(
            [request.course_code]
            if request.course_code
            else request.planned_courses or []
        )
    )
    if not candidates:
        raise HTTPException(
            status_code=422,
            detail="Provide course_code or at least one planned_course.",
        )
    planned = list(dict.fromkeys(request.planned_courses or []))
    for candidate in candidates:
        if candidate not in planned:
            planned.append(candidate)

    try:
        course_results = []
        for code in candidates:
            eligibility = r2_direct_eligibility(
                GRAPH,
                code,
                request.completed_courses,
                request.target_semester,
            )
            corequisites = r4_corequisite_satisfaction(
                GRAPH,
                code,
                request.completed_courses,
                planned,
            )
            course_results.append(
                {
                    "course_code": code,
                    "eligibility": _reasoning_payload(eligibility),
                    "corequisites": _reasoning_payload(corequisites),
                }
            )
        load_check = r5_credit_limit_and_senior_standing(
            GRAPH,
            request.completed_courses,
            planned,
            request.max_credits,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    trace = [
        line
        for result in course_results
        for check in (result["eligibility"], result["corequisites"])
        for line in check["trace"]
    ]
    trace.extend(load_check.trace)
    eligible = (
        load_check.decision
        and all(
            result["eligibility"]["decision"]
            and result["corequisites"]["decision"]
            for result in course_results
        )
    )
    return {
        "eligible": eligible,
        "courses": course_results,
        "credit_check": _reasoning_payload(load_check),
        "reasoning_trace": trace,
    }


@app.post("/study-plan")
def study_plan(request: StudyPlanRequest):
    try:
        return _json_value(
            generate_study_plan(
                GRAPH,
                request.completed_courses,
                request.start_semester,
                request.max_credits,
            )
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/prereq-chain/{course_code}")
def prerequisite_chain(course_code: str):
    try:
        course_facts(GRAPH, course_code)
        inference = r1_transitive_prerequisite_inference(GRAPH, course_code)
        diagnosis = r3_missing_prerequisite_diagnosis(GRAPH, course_code, [])
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {
        "course_code": course_code,
        "prerequisites": _json_value(run_q1(GRAPH, course_code)),
        "inference": _reasoning_payload(inference),
        "diagnosis": _reasoning_payload(diagnosis),
    }


@app.get("/sparql-demo")
def sparql_demo():
    empty_profile: list[str] = []
    queries = {
        "Q1": {"query": Q1, "results": run_q1(GRAPH, "CS-421")},
        "Q2": {
            "query": Q2,
            "results": run_q2(GRAPH, empty_profile, "Fall"),
        },
        "Q3": {"query": Q3, "results": run_q3(GRAPH)[:10]},
        "Q4": {"query": Q4, "results": run_q4(GRAPH, empty_profile)},
        "Q5": {
            "query": Q5,
            "results": run_q5(GRAPH, "CS-421", empty_profile),
        },
        "Q6": {
            "query": Q6,
            "results": run_q6(GRAPH, "Fall")[:30],
        },
    }
    rules = {
        "R1": r1_transitive_prerequisite_inference.__doc__,
        "R2": r2_direct_eligibility.__doc__,
        "R3": r3_missing_prerequisite_diagnosis.__doc__,
        "R4": r4_corequisite_satisfaction.__doc__,
        "R5": r5_credit_limit_and_senior_standing.__doc__,
        "R6": r6_degree_audit_and_plan.__doc__,
    }
    return _json_value({"queries": queries, "rules": rules})
