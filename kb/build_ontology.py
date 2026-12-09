from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from owlrl import DeductiveClosure, OWLRL_Semantics
from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef, XSD
from rdflib.namespace import OWL


KB_DIR = Path(__file__).resolve().parent
CURRICULUM_PATH = KB_DIR / "bsai_curriculum.csv"
TURTLE_PATH = KB_DIR / "university_kb.ttl"
OWL_PATH = KB_DIR / "university_kb.owl"
BS = Namespace("http://nust.edu.pk/bsai#")

CATEGORIES = {
    "ComputingCore": BS.ComputingCore,
    "AICore": BS.AICore,
    "MathScience": BS.MathScience,
    "AIElective": BS.AIELective,
    "GeneralEd": BS.GeneralEd,
    "Capstone": BS.CapstoneCourse,
}

SEMESTERS = {
    "Fall": BS.Fall,
    "Spring": BS.Spring,
    "Both": BS.Both,
}

REQUIRED_COLUMNS = {
    "code",
    "title",
    "credits",
    "semester_no",
    "offered_in",
    "category",
    "prerequisites",
    "corequisites",
    "min_credits",
}


def _codes(value: str) -> list[str]:
    return [code.strip() for code in value.split(";") if code.strip()]


def _load_courses() -> list[dict[str, str]]:
    with CURRICULUM_PATH.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            raise ValueError("The curriculum CSV is missing required columns.")
        courses = list(reader)
    if not courses:
        raise ValueError("The curriculum CSV contains no courses.")

    by_code: dict[str, dict[str, str]] = {}
    for course in courses:
        code = course["code"].strip()
        if not code or code in by_code:
            raise ValueError(f"Missing or duplicate course code: {code!r}")
        if course["category"] not in CATEGORIES:
            raise ValueError(f"Unknown category for {code}: {course['category']}")
        if course["offered_in"] not in SEMESTERS:
            raise ValueError(f"Invalid offered_in value for {code}.")
        try:
            credits = int(course["credits"])
            semester_no = int(course["semester_no"])
            min_credits = int(course["min_credits"])
        except ValueError as error:
            raise ValueError(f"Invalid numeric value for {code}.") from error
        if credits < 1 or semester_no not in range(1, 9) or min_credits < 0:
            raise ValueError(f"Out-of-range curriculum value for {code}.")
        course["code"] = code
        by_code[code] = course

    for course in courses:
        code = course["code"]
        prerequisites = _codes(course["prerequisites"])
        corequisites = _codes(course["corequisites"])
        if code in prerequisites or code in corequisites:
            raise ValueError(f"{code} cannot require or corequire itself.")
        for related_code in prerequisites + corequisites:
            if related_code not in by_code:
                raise ValueError(f"{code} references unknown course {related_code}.")

    _ensure_acyclic(courses)
    return courses


def _ensure_acyclic(courses: list[dict[str, str]]) -> None:
    prerequisites = {
        course["code"]: _codes(course["prerequisites"]) for course in courses
    }
    state: dict[str, int] = {}

    def visit(code: str) -> None:
        if state.get(code) == 1:
            raise ValueError(f"Prerequisite cycle detected at {code}.")
        if state.get(code) == 2:
            return
        state[code] = 1
        for prerequisite in prerequisites[code]:
            visit(prerequisite)
        state[code] = 2

    for code in prerequisites:
        visit(code)


def _course_uri(code: str) -> URIRef:
    return BS[f"Course_{code.replace('-', '_')}"]


def build_graph(courses: list[dict[str, str]]) -> Graph:
    graph = Graph()
    graph.bind("bsai", BS)
    graph.bind("owl", OWL)
    graph.bind("rdfs", RDFS)
    graph.bind("xsd", XSD)
    graph.add((BS.UniversityKnowledgeBase, RDF.type, OWL.Ontology))

    class_uris = {
        BS.Course,
        BS.Student,
        BS.Semester,
        BS.DegreeProgram,
        BS.RequirementCategory,
        *CATEGORIES.values(),
    }
    for class_uri in class_uris:
        graph.add((class_uri, RDF.type, OWL.Class))
    for class_uri in CATEGORIES.values():
        graph.add((class_uri, RDFS.subClassOf, BS.Course))

    program = BS.BSAI
    graph.add((program, RDF.type, BS.DegreeProgram))
    graph.add((program, RDFS.label, Literal("BS Artificial Intelligence")))

    for semester_name, semester_uri in SEMESTERS.items():
        graph.add((semester_uri, RDF.type, BS.Semester))
        graph.add((semester_uri, RDFS.label, Literal(semester_name)))

    category_individuals = {}
    category_credit_totals: dict[str, int] = defaultdict(int)
    for category, category_class in CATEGORIES.items():
        category_uri = BS[f"{category}Category"]
        category_individuals[category] = category_uri
        graph.add((category_uri, RDF.type, BS.RequirementCategory))
        graph.add((category_uri, RDFS.label, Literal(category)))
        graph.add((category_uri, BS.categoryClass, category_class))

    object_properties = {
        BS.hasPrerequisite: (BS.Course, BS.Course),
        BS.hasIndirectPrerequisite: (BS.Course, BS.Course),
        BS.hasCorequisite: (BS.Course, BS.Course),
        BS.offeredIn: (BS.Course, BS.Semester),
        BS.belongsToCategory: (BS.Course, BS.RequirementCategory),
        BS.hasCompleted: (BS.Student, BS.Course),
        BS.eligibleFor: (BS.Student, BS.Course),
    }
    for prop, (domain, range_) in object_properties.items():
        graph.add((prop, RDF.type, OWL.ObjectProperty))
        graph.add((prop, RDFS.domain, domain))
        graph.add((prop, RDFS.range, range_))
    graph.add((BS.categoryClass, RDF.type, OWL.ObjectProperty))
    graph.add((BS.categoryClass, RDFS.domain, BS.RequirementCategory))
    graph.add((BS.categoryClass, RDFS.range, OWL.Class))

    graph.add((BS.hasPrerequisite, RDFS.subPropertyOf, BS.hasIndirectPrerequisite))
    graph.add((BS.hasIndirectPrerequisite, RDF.type, OWL.TransitiveProperty))
    graph.add((BS.hasCorequisite, RDF.type, OWL.SymmetricProperty))

    data_properties = {
        BS.courseCode: (BS.Course, XSD.string),
        BS.courseTitle: (BS.Course, XSD.string),
        BS.creditHours: (BS.Course, XSD.integer),
        BS.recommendedSemester: (BS.Course, XSD.integer),
        BS.minCompletedCredits: (BS.Course, XSD.integer),
        BS.requiredCategoryCredits: (BS.RequirementCategory, XSD.integer),
    }
    for prop, (domain, range_) in data_properties.items():
        graph.add((prop, RDF.type, OWL.DatatypeProperty))
        graph.add((prop, RDFS.domain, domain))
        graph.add((prop, RDFS.range, range_))

    course_uris = {course["code"]: _course_uri(course["code"]) for course in courses}
    for course in courses:
        code = course["code"]
        course_uri = course_uris[code]
        category = course["category"]
        credits = int(course["credits"])
        category_credit_totals[category] += credits
        graph.add((course_uri, RDF.type, BS.Course))
        graph.add((course_uri, RDF.type, CATEGORIES[category]))
        graph.add((course_uri, BS.courseCode, Literal(code, datatype=XSD.string)))
        graph.add(
            (course_uri, BS.courseTitle, Literal(course["title"], datatype=XSD.string))
        )
        graph.add((course_uri, BS.creditHours, Literal(credits, datatype=XSD.integer)))
        graph.add(
            (
                course_uri,
                BS.recommendedSemester,
                Literal(int(course["semester_no"]), datatype=XSD.integer),
            )
        )
        graph.add(
            (
                course_uri,
                BS.minCompletedCredits,
                Literal(int(course["min_credits"]), datatype=XSD.integer),
            )
        )
        graph.add((course_uri, BS.offeredIn, SEMESTERS[course["offered_in"]]))
        graph.add(
            (course_uri, BS.belongsToCategory, category_individuals[category])
        )
        for prerequisite in _codes(course["prerequisites"]):
            graph.add((course_uri, BS.hasPrerequisite, course_uris[prerequisite]))
        for corequisite in _codes(course["corequisites"]):
            graph.add((course_uri, BS.hasCorequisite, course_uris[corequisite]))

    for category, total_credits in category_credit_totals.items():
        graph.add(
            (
                category_individuals[category],
                BS.requiredCategoryCredits,
                Literal(total_credits, datatype=XSD.integer),
            )
        )

    DeductiveClosure(OWLRL_Semantics).expand(graph)
    for triple in list(graph):
        # OWL-RL datatype equality can emit generalized triples with literal subjects.
        if isinstance(triple[0], Literal):
            graph.remove(triple)
    return graph


def main() -> None:
    courses = _load_courses()
    graph = build_graph(courses)
    graph.serialize(destination=TURTLE_PATH, format="turtle")
    graph.serialize(destination=OWL_PATH, format="xml")
    total_credits = sum(int(course["credits"]) for course in courses)
    print(
        f"Built {len(courses)} courses ({total_credits} credit hours): "
        f"{TURTLE_PATH.name}, {OWL_PATH.name}"
    )


if __name__ == "__main__":
    main()
