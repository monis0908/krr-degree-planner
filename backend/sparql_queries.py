from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD


BS = Namespace("http://nust.edu.pk/bsai#")

Q1 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?prerequisite ?code ?title
WHERE {
  ?target bsai:courseCode ?targetCode ;
          bsai:hasPrerequisite+ ?prerequisite .
  ?prerequisite bsai:courseCode ?code ;
                bsai:courseTitle ?title .
}
ORDER BY ?code
"""

Q2 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?course ?code ?title ?credits ?offered
WHERE {
  ?student a bsai:Student .
  OPTIONAL {
    SELECT ?student (SUM(?completedHours) AS ?completedCredits)
    WHERE {
      ?student bsai:hasCompleted ?completedCourse .
      ?completedCourse bsai:creditHours ?completedHours .
    }
    GROUP BY ?student
  }
  ?course a bsai:Course ;
          bsai:courseCode ?code ;
          bsai:courseTitle ?title ;
          bsai:creditHours ?credits ;
          bsai:minCompletedCredits ?minimum ;
          bsai:offeredIn ?offered .
  FILTER(?offered = ?targetSemester || ?offered = bsai:Both)
  FILTER(COALESCE(?completedCredits, 0) >= ?minimum)
  FILTER NOT EXISTS { ?student bsai:hasCompleted ?course }
  FILTER NOT EXISTS {
    ?course bsai:hasIndirectPrerequisite ?required .
    FILTER NOT EXISTS { ?student bsai:hasCompleted ?required }
  }
}
ORDER BY ?code
"""

Q3 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course ?code ?title (COUNT(DISTINCT ?dependent) AS ?dependentCount)
WHERE {
  ?course a bsai:Course ;
          bsai:courseCode ?code ;
          bsai:courseTitle ?title .
  OPTIONAL { ?dependent bsai:hasPrerequisite+ ?course . }
}
GROUP BY ?course ?code ?title
ORDER BY DESC(?dependentCount) ?code
"""

Q4 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?category ?categoryName ?requiredCredits
       (COALESCE(SUM(?completedHours), 0) AS ?completedCredits)
WHERE {
  ?category a bsai:RequirementCategory ;
            rdfs:label ?categoryName ;
            bsai:requiredCategoryCredits ?requiredCredits .
  OPTIONAL {
    ?student bsai:hasCompleted ?completedCourse .
    ?completedCourse bsai:belongsToCategory ?category ;
                     bsai:creditHours ?completedHours .
  }
}
GROUP BY ?category ?categoryName ?requiredCredits
ORDER BY ?categoryName
"""

Q5 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?dependent ?dependentCode ?required ?requiredCode
                ?requiredTitle ?completed
WHERE {
  ?target bsai:courseCode ?targetCode ;
          bsai:hasPrerequisite* ?dependent .
  ?dependent bsai:hasPrerequisite ?required ;
             bsai:courseCode ?dependentCode .
  ?required bsai:courseCode ?requiredCode ;
            bsai:courseTitle ?requiredTitle .
  OPTIONAL {
    ?student bsai:hasCompleted ?required .
    BIND(true AS ?completed)
  }
}
ORDER BY ?dependentCode ?requiredCode
"""

Q6 = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?course ?courseCode ?title ?creditHours ?corequisite
                ?corequisiteCode ?corequisiteTitle
WHERE {
  ?course a bsai:Course ;
          bsai:courseCode ?courseCode ;
          bsai:courseTitle ?title ;
          bsai:creditHours ?creditHours ;
          bsai:offeredIn ?offering .
  FILTER(?offering = ?targetSemester || ?offering = bsai:Both)
  OPTIONAL {
    ?course bsai:hasCorequisite ?corequisite .
    ?corequisite bsai:courseCode ?corequisiteCode ;
                 bsai:courseTitle ?corequisiteTitle .
  }
}
ORDER BY ?courseCode ?corequisiteCode
"""

COURSE_BY_CODE = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course
WHERE { ?course a bsai:Course ; bsai:courseCode ?courseCode . }
"""

SEMESTER_BY_LABEL = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?semester
WHERE {
  ?semester a bsai:Semester ;
            rdfs:label ?label .
  FILTER(LCASE(STR(?label)) = LCASE(STR(?semesterName)))
}
"""

COURSE_FACTS = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course ?code ?title ?credits ?minimum ?offered ?recommendedSemester
WHERE {
  ?course a bsai:Course ;
          bsai:courseCode ?code ;
          bsai:courseTitle ?title ;
          bsai:creditHours ?credits ;
          bsai:minCompletedCredits ?minimum ;
          bsai:offeredIn ?offered ;
          bsai:recommendedSemester ?recommendedSemester .
}
"""

COMPLETED_COURSES = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT ?course ?code ?credits
WHERE {
  ?student bsai:hasCompleted ?course .
  ?course bsai:courseCode ?code ;
          bsai:creditHours ?credits .
}
ORDER BY ?code
"""

COREQUISITES_BY_CODE = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?corequisite ?code ?title
WHERE {
  ?course bsai:courseCode ?courseCode ;
          bsai:hasCorequisite ?corequisite .
  ?corequisite bsai:courseCode ?code ;
               bsai:courseTitle ?title .
}
ORDER BY ?code
"""

ALL_COURSES_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?course ?code ?title ?credits ?recommendedSemester ?offered ?category
WHERE {
  ?course a bsai:Course ;
          bsai:courseCode ?code ;
          bsai:courseTitle ?title ;
          bsai:creditHours ?credits ;
          bsai:recommendedSemester ?recommendedSemester ;
          bsai:offeredIn ?offering ;
          bsai:belongsToCategory ?categoryResource .
  ?offering rdfs:label ?offered .
  ?categoryResource rdfs:label ?category .
}
ORDER BY ?recommendedSemester ?code
"""

PREREQUISITE_EDGES_QUERY = """
PREFIX bsai: <http://nust.edu.pk/bsai#>
SELECT DISTINCT ?courseCode ?prerequisiteCode
WHERE {
  ?course bsai:courseCode ?courseCode ;
          bsai:hasPrerequisite ?prerequisite .
  ?prerequisite bsai:courseCode ?prerequisiteCode .
}
ORDER BY ?courseCode ?prerequisiteCode
"""


def _rows(result: Any) -> list[dict[str, Any]]:
    return [{str(key): value for key, value in row.asdict().items()} for row in result]


def course_uri(graph: Graph, course_code: str) -> URIRef:
    result = graph.query(
        COURSE_BY_CODE,
        initBindings={"courseCode": Literal(course_code, datatype=XSD.string)},
    )
    row = next(iter(result), None)
    if row is None:
        raise ValueError(f"Unknown course code: {course_code}")
    return row.course


def _semester_uri(graph: Graph, semester_name: str) -> URIRef:
    result = graph.query(
        SEMESTER_BY_LABEL,
        initBindings={"semesterName": Literal(semester_name, datatype=XSD.string)},
    )
    row = next(iter(result), None)
    if row is None:
        raise ValueError(f"Unknown semester: {semester_name}")
    return row.semester


def student_graph(
    graph: Graph,
    completed_course_codes: list[str] | tuple[str, ...] | set[str],
) -> tuple[Graph, URIRef]:
    """Return a graph copy containing one query-scoped student and completions."""
    query_graph = Graph()
    for prefix, namespace in graph.namespaces():
        query_graph.bind(prefix, namespace)
    for triple in graph:
        query_graph.add(triple)
    student = BS.QueryStudent
    query_graph.add((student, RDF.type, BS.Student))
    for code in dict.fromkeys(completed_course_codes):
        query_graph.add((student, BS.hasCompleted, course_uri(graph, code)))
    return query_graph, student


def completed_facts(
    graph: Graph,
    completed_course_codes: list[str] | tuple[str, ...] | set[str],
) -> tuple[set[str], int]:
    query_graph, student = student_graph(graph, completed_course_codes)
    rows = _rows(
        query_graph.query(
            COMPLETED_COURSES,
            initBindings={"student": student},
        )
    )
    return {str(row["code"]) for row in rows}, sum(
        int(row["credits"]) for row in rows
    )


def course_facts(graph: Graph, course_code: str) -> dict[str, Any]:
    result = graph.query(
        COURSE_FACTS,
        initBindings={"code": Literal(course_code, datatype=XSD.string)},
    )
    row = next(iter(result), None)
    if row is None:
        raise ValueError(f"Unknown course code: {course_code}")
    return {str(key): value for key, value in row.asdict().items()}


def run_q1(graph: Graph, course_code: str) -> list[dict[str, Any]]:
    """Q1: return all direct and transitive prerequisites for a course."""
    return _rows(
        graph.query(
            Q1,
            initBindings={"targetCode": Literal(course_code, datatype=XSD.string)},
        )
    )


def run_q2(
    graph: Graph,
    completed_course_codes: list[str] | tuple[str, ...] | set[str],
    target_semester: str,
) -> list[dict[str, Any]]:
    """Q2: return courses eligible next term for a completed-course profile."""
    query_graph, student = student_graph(graph, completed_course_codes)
    return _rows(
        query_graph.query(
            Q2,
            initBindings={
                "student": student,
                "targetSemester": _semester_uri(graph, target_semester),
            },
        )
    )


def run_q3(graph: Graph) -> list[dict[str, Any]]:
    """Q3: rank all courses by their number of downstream dependents."""
    return _rows(graph.query(Q3))


def run_q4(
    graph: Graph,
    completed_course_codes: list[str] | tuple[str, ...] | set[str],
) -> list[dict[str, Any]]:
    """Q4: compare completed credit hours with each category requirement."""
    query_graph, student = student_graph(graph, completed_course_codes)
    return _rows(
        query_graph.query(
            Q4,
            initBindings={"student": student},
        )
    )


def run_q5(
    graph: Graph,
    target_course_code: str,
    completed_course_codes: list[str] | tuple[str, ...] | set[str],
) -> list[dict[str, Any]]:
    """Q5: return missing prerequisites in ascending distance from the target.

    SPARQL supplies the prerequisite-edge facts; a breadth-first traversal
    computes distance because SPARQL property paths do not expose path length.
    """
    query_graph, student = student_graph(graph, completed_course_codes)
    rows = _rows(
        query_graph.query(
            Q5,
            initBindings={
                "targetCode": Literal(target_course_code, datatype=XSD.string),
                "student": student,
            },
        )
    )
    target = course_uri(graph, target_course_code)
    edges: dict[URIRef, set[URIRef]] = defaultdict(set)
    for row in rows:
        edges[row["dependent"]].add(row["required"])

    distances = {target: 0}
    pending = deque([target])
    while pending:
        dependent = pending.popleft()
        for required in edges[dependent]:
            next_distance = distances[dependent] + 1
            if required not in distances or next_distance < distances[required]:
                distances[required] = next_distance
                pending.append(required)

    missing: dict[URIRef, dict[str, Any]] = {}
    for row in rows:
        required = row["required"]
        if row.get("completed") is None:
            missing[required] = {
                "course": required,
                "code": str(row["requiredCode"]),
                "title": str(row["requiredTitle"]),
                "requiredBy": str(row["dependentCode"]),
                "depth": distances.get(required, 0),
            }
    return sorted(missing.values(), key=lambda row: (row["depth"], row["code"]))


def run_q6(graph: Graph, semester: str) -> list[dict[str, Any]]:
    """Q6: list courses offered in a semester, their corequisites, and credits."""
    return _rows(
        graph.query(
            Q6,
            initBindings={"targetSemester": _semester_uri(graph, semester)},
        )
    )


def run_all_courses(graph: Graph) -> list[dict[str, Any]]:
    """Retrieve catalog facts and offerings from the knowledge graph."""
    return _rows(graph.query(ALL_COURSES_QUERY))


def run_prerequisite_edges(graph: Graph) -> list[dict[str, Any]]:
    """Retrieve direct prerequisite edges for topological ordering."""
    return _rows(graph.query(PREREQUISITE_EDGES_QUERY))


def corequisites_for_course(graph: Graph, course_code: str) -> list[dict[str, Any]]:
    """Retrieve a course's corequisites using SPARQL."""
    return _rows(
        graph.query(
            COREQUISITES_BY_CODE,
            initBindings={"courseCode": Literal(course_code, datatype=XSD.string)},
        )
    )


def category_audit_complete(rows: list[dict[str, Any]]) -> bool:
    return all(
        int(row["completedCredits"]) >= int(row["requiredCredits"])
        for row in rows
    )
