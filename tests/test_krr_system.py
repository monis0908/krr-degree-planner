import json
from pathlib import Path

import pytest
from rdflib import Namespace, RDF, RDFS
from rdflib.namespace import OWL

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
    run_all_courses,
    run_q1,
    run_q2,
    run_q3,
    run_q4,
    run_q5,
    run_q6,
)
from backend.study_planner import generate_study_plan
from tests.generate_eval_report import evaluate_case


ROOT = Path(__file__).resolve().parents[1]
BS = Namespace("http://nust.edu.pk/bsai#")
TEST_CASES = json.loads(
    (ROOT / "tests" / "test_cases.json").read_text(encoding="utf-8")
)


@pytest.fixture(scope="session")
def graph():
    return load_graph()


def _completed_through(graph, semester_number):
    return [
        str(row["code"])
        for row in run_all_courses(graph)
        if int(row["recommendedSemester"]) <= semester_number
    ]


def test_ontology_curriculum_and_axioms(graph):
    courses = run_all_courses(graph)
    assert len(courses) == 42
    assert len({str(row["code"]) for row in courses}) == 42
    assert sum(int(row["credits"]) for row in courses) == 133
    assert (BS.hasPrerequisite, RDFS.subPropertyOf, BS.hasIndirectPrerequisite) in graph
    assert (BS.hasIndirectPrerequisite, RDF.type, OWL.TransitiveProperty) in graph
    assert (BS.hasCorequisite, RDF.type, OWL.SymmetricProperty) in graph
    assert (BS.Course_CS_101, RDF.type, BS.ComputingCore) in graph
    assert (BS.Fall, RDF.type, BS.Semester) in graph
    assert (BS.Spring, RDF.type, BS.Semester) in graph
    assert (BS.Both, RDF.type, BS.Semester) in graph
    assert (BS.BSAI, RDF.type, BS.DegreeProgram) in graph


def test_all_sparql_queries(graph):
    assert all(query.strip().startswith("PREFIX") for query in (Q1, Q2, Q3, Q4, Q5, Q6))

    q1 = run_q1(graph, "CS-421")
    q1_codes = {str(row["code"]) for row in q1}
    assert {"CS-411", "CS-401", "CS-101"}.issubset(q1_codes)

    q2 = run_q2(graph, ["CS-101"], "Spring")
    q2_codes = {str(row["code"]) for row in q2}
    assert "CS-102" in q2_codes
    assert "CS-101" not in q2_codes

    q3 = run_q3(graph)
    dependent_counts = [int(row["dependentCount"]) for row in q3]
    assert len(q3) == 42
    assert dependent_counts == sorted(dependent_counts, reverse=True)

    q4 = run_q4(graph, ["CS-101", "CS-101L"])
    computing_audit = next(row for row in q4 if str(row["categoryName"]) == "ComputingCore")
    assert int(computing_audit["completedCredits"]) == 5
    assert int(computing_audit["requiredCredits"]) >= 5

    q5 = run_q5(graph, "CS-421", ["CS-411"])
    assert q5
    assert "CS-101" in {row["code"] for row in q5}
    assert [row["depth"] for row in q5] == sorted(row["depth"] for row in q5)

    q6 = run_q6(graph, "Spring")
    assert any(
        str(row["courseCode"]) == "CS-102"
        and str(row["corequisiteCode"]) == "CS-102L"
        for row in q6
    )
    assert any(str(row["courseCode"]) == "HUM-301" for row in q6)


def test_all_six_reasoning_rules(graph):
    freshman = ["CS-101"]
    senior = _completed_through(graph, 6)

    r1 = r1_transitive_prerequisite_inference(graph, "CS-421")
    assert r1.decision
    assert any("R1 fired" in line for line in r1.trace)

    r2 = r2_direct_eligibility(graph, "CS-102", freshman, "Spring")
    assert r2.decision
    assert any("R2 fired" in line for line in r2.trace)

    r3 = r3_missing_prerequisite_diagnosis(graph, "CS-421", ["CS-411"])
    assert not r3.decision
    assert r3.facts
    assert any("R3 fired" in line for line in r3.trace)

    r4 = r4_corequisite_satisfaction(
        graph,
        "CS-102",
        freshman,
        ["CS-102", "CS-102L"],
    )
    assert r4.decision
    assert any("R4 fired" in line for line in r4.trace)

    r5 = r5_credit_limit_and_senior_standing(
        graph,
        senior,
        ["CS-481"],
        credit_limit=30,
    )
    assert r5.decision
    assert r5.facts[0]["effectiveCreditLimit"] == 21
    assert any("R5 fired" in line for line in r5.trace)

    r6 = r6_degree_audit_and_plan(graph, senior, ["Fall", "Spring"])
    assert r6.rule == "R6"
    assert len(r6.facts[0]["audit"]) == 6
    assert len(r6.facts[0]["multiSemesterPlan"]) == 2
    assert any("R6" in line for line in r6.trace)


def test_topological_study_plan_and_audit(graph):
    result = generate_study_plan(graph, [])
    course_term = {
        course["code"]: term["sequence"]
        for term in result["schedule"]
        for course in term["courses"]
    }
    assert result["progress"] == {
        "completedCourses": 42,
        "requiredCourses": 42,
        "completedCreditHours": 133,
        "requiredCreditHours": 133,
    }
    assert result["auditComplete"]
    assert not result["unplannedCourses"]
    assert all(term["creditHours"] <= 18 for term in result["schedule"])

    from backend.sparql_queries import run_prerequisite_edges

    for edge in run_prerequisite_edges(graph):
        assert course_term[str(edge["prerequisiteCode"])] < course_term[str(edge["courseCode"])]


@pytest.mark.parametrize("case", TEST_CASES, ids=lambda case: case["id"])
def test_evaluation_scenarios(graph, case):
    result = evaluate_case(case, graph)
    assert result["Actual"] == result["Expected"]
    assert result["Pass/Fail"] == "Pass"
