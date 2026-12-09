import unittest

from rdflib import Literal

from backend.kb_loader import load_graph
from backend.reasoning_engine import (
    r1_transitive_prerequisite_inference,
    r2_direct_eligibility,
    r3_missing_prerequisite_diagnosis,
    r4_corequisite_satisfaction,
    r5_credit_limit_and_senior_standing,
    r6_degree_audit_and_plan,
)
from backend.sparql_queries import run_q1, run_q2, run_q3, run_q4, run_q5, run_q6


class ReasoningEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = load_graph()

    def _codes_through_semester(self, semester: int) -> list[str]:
        query = """
        PREFIX bsai: <http://nust.edu.pk/bsai#>
        SELECT ?code
        WHERE {
          ?course bsai:courseCode ?code ;
                  bsai:recommendedSemester ?semester .
          FILTER(?semester <= ?limit)
        }
        """
        return [
            str(row.code)
            for row in self.graph.query(
                query,
                initBindings={"limit": Literal(semester)},
            )
        ]

    def test_six_queries_and_rules_with_three_student_profiles(self):
        freshman = self._codes_through_semester(1)
        mid_degree = self._codes_through_semester(4)
        senior = self._codes_through_semester(5) + [
            "CS-412",
            "CS-413",
            "CS-414",
        ]
        profiles = {
            "freshman": freshman,
            "mid-degree": mid_degree,
            "senior": senior,
        }

        self.assertEqual(len(freshman), 5)
        self.assertEqual(len(mid_degree), 21)
        self.assertEqual(len(senior), 29)

        for name, completed in profiles.items():
            with self.subTest(student=name):
                q1 = run_q1(self.graph, "CS-421")
                q2 = run_q2(self.graph, completed, "Spring")
                q3 = run_q3(self.graph)
                q4 = run_q4(self.graph, completed)
                q5 = run_q5(self.graph, "CS-421", completed)
                q6 = run_q6(self.graph, "Spring")
                q1_codes = {str(row["code"]) for row in q1}
                q2_codes = {str(row["code"]) for row in q2}
                q6_codes = {str(row["courseCode"]) for row in q6}
                self.assertIn("CS-411", q1_codes)
                self.assertIn("CS-101", q1_codes)
                self.assertTrue(q2_codes)
                self.assertIn("CS-102", q6_codes)
                self.assertEqual(len(q3), 42)
                self.assertEqual(len(q4), 6)
                self.assertEqual(
                    [row["depth"] for row in q5],
                    sorted(row["depth"] for row in q5),
                )
                self.assertTrue(q6)

                results = [
                    r1_transitive_prerequisite_inference(self.graph, "CS-421"),
                    r2_direct_eligibility(
                        self.graph,
                        "CS-102",
                        completed,
                        "Spring",
                    ),
                    r3_missing_prerequisite_diagnosis(
                        self.graph,
                        "CS-421",
                        completed,
                    ),
                    r4_corequisite_satisfaction(
                        self.graph,
                        "CS-102",
                        completed,
                        ["CS-102L"],
                    ),
                    r5_credit_limit_and_senior_standing(
                        self.graph,
                        completed,
                        ["CS-481"],
                    ),
                    r6_degree_audit_and_plan(
                        self.graph,
                        completed,
                        ["Spring", "Fall"],
                    ),
                ]
                self.assertEqual(
                    [result.rule for result in results],
                    [f"R{i}" for i in range(1, 7)],
                )
                self.assertTrue(all(result.trace for result in results))
                self.assertEqual(results[0].decision, True)
                self.assertEqual(results[2].decision, False)
                self.assertEqual(results[3].decision, True)
                plan = results[5].facts[0]["multiSemesterPlan"]
                self.assertTrue(all(term["creditHours"] <= 18 for term in plan))

        self.assertTrue(r2_direct_eligibility(self.graph, "CS-102", freshman, "Spring").decision)
        self.assertIn(
            "CS-102",
            {
                str(row["code"])
                for row in run_q2(self.graph, freshman, "Spring")
            },
        )
        self.assertFalse(r2_direct_eligibility(self.graph, "CS-102", mid_degree, "Spring").decision)
        self.assertFalse(r2_direct_eligibility(self.graph, "CS-102", freshman, "Fall").decision)
        self.assertFalse(r5_credit_limit_and_senior_standing(self.graph, mid_degree, ["CS-481"]).decision)
        self.assertTrue(r5_credit_limit_and_senior_standing(self.graph, senior, ["CS-481"]).decision)
        self.assertTrue(
            r3_missing_prerequisite_diagnosis(
                self.graph,
                "CS-421",
                self._codes_through_semester(6),
            ).decision
        )
        self.assertFalse(
            r4_corequisite_satisfaction(self.graph, "CS-102", [], []).decision
        )
        self.assertFalse(
            r5_credit_limit_and_senior_standing(
                self.graph,
                freshman,
                ["CS-101", "MATH-101", "IT-101", "CS-102", "MATH-102"],
            ).decision
        )
        self.assertFalse(
            r5_credit_limit_and_senior_standing(
                self.graph,
                freshman,
                ["CS-101", "MATH-101", "IT-101", "CS-102", "MATH-102", "CS-203"],
                credit_limit=30,
            ).decision
        )


if __name__ == "__main__":
    unittest.main()
