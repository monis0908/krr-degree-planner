import unittest

from backend.kb_loader import load_graph
from backend.sparql_queries import corequisites_for_course, run_all_courses, run_prerequisite_edges
from backend.study_planner import generate_study_plan


class StudyPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = load_graph()

    def test_full_plan_is_topological_and_respects_rules(self):
        result = generate_study_plan(self.graph, [])
        terms = result["schedule"]
        scheduled = {
            course["code"]: term["sequence"]
            for term in terms
            for course in term["courses"]
        }
        catalog_codes = {str(row["code"]) for row in run_all_courses(self.graph)}
        topological_positions = {
            code: index for index, code in enumerate(result["topologicalOrder"])
        }

        self.assertEqual(set(scheduled), catalog_codes)
        self.assertTrue(all(term["creditHours"] <= 18 for term in terms))
        self.assertEqual(result["progress"]["completedCreditHours"], 133)
        self.assertTrue(result["auditComplete"])
        self.assertFalse(result["unplannedCourses"])

        for edge in run_prerequisite_edges(self.graph):
            dependent = str(edge["courseCode"])
            prerequisite = str(edge["prerequisiteCode"])
            self.assertLess(scheduled[prerequisite], scheduled[dependent])
            self.assertLess(
                topological_positions[prerequisite],
                topological_positions[dependent],
            )

        for course_code, term_number in scheduled.items():
            course_term = next(
                term for term in terms if term["sequence"] == term_number
            )
            term_codes = {course["code"] for course in course_term["courses"]}
            required_corequisites = {
                str(row["code"])
                for row in corequisites_for_course(self.graph, course_code)
            }
            self.assertTrue(required_corequisites.issubset(term_codes))


if __name__ == "__main__":
    unittest.main()
