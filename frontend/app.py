from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st


API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT = 60


def api_request(method: str, path: str, payload: dict | None = None):
    try:
        response = requests.request(
            method,
            f"{API_BASE_URL}{path}",
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        st.error(f"API request failed: {error}")
        return None


st.set_page_config(page_title="BSAI Degree Planner", layout="wide")
st.title("BS Artificial Intelligence Degree Planner")
st.caption("Ontology-backed eligibility reasoning, curriculum audit, and study planning.")

catalog = api_request("GET", "/courses") or []
course_codes = [course["code"] for course in catalog]

eligibility_tab, plan_tab, prerequisite_tab, inspector_tab = st.tabs(
    [
        "Eligibility Checker",
        "Study Plan & Degree Audit",
        "Prerequisite Explorer",
        "SPARQL & Rules Inspector",
    ]
)

with eligibility_tab:
    st.subheader("Check course eligibility")
    if course_codes:
        col1, col2 = st.columns(2)
        with col1:
            target_course = st.selectbox("Course", course_codes, key="eligibility_course")
            completed = st.multiselect(
                "Completed courses",
                course_codes,
                key="eligibility_completed",
            )
        with col2:
            target_semester = st.selectbox(
                "Target semester",
                ["Fall", "Spring"],
                key="eligibility_semester",
            )
            planned = st.multiselect(
                "Courses planned in the same semester",
                course_codes,
                default=[target_course],
                key="eligibility_planned",
            )
        max_credits = st.number_input(
            "Semester credit-hour limit",
            min_value=0,
            max_value=21,
            value=18,
            step=1,
            key="eligibility_limit",
        )
        if st.button("Check eligibility", type="primary"):
            result = api_request(
                "POST",
                "/check-eligibility",
                {
                    "course_code": target_course,
                    "completed_courses": completed,
                    "target_semester": target_semester,
                    "planned_courses": planned,
                    "max_credits": max_credits,
                },
            )
            if result is not None:
                if result["eligible"]:
                    st.success("The planned course set is eligible.")
                else:
                    st.warning("One or more eligibility, corequisite, or load checks failed.")
                with st.expander("Reasoning trace", expanded=True):
                    for line in result["reasoning_trace"]:
                        st.write(f"- {line}")
    else:
        st.info("The course catalog is unavailable until the API is running.")

with plan_tab:
    st.subheader("Plan remaining courses")
    if course_codes:
        completed_for_plan = st.multiselect(
            "Completed courses",
            course_codes,
            key="plan_completed",
        )
        col1, col2 = st.columns(2)
        with col1:
            start_semester = st.selectbox(
                "Starting semester",
                ["Fall", "Spring"],
                key="plan_start",
            )
        with col2:
            plan_limit = st.number_input(
                "Credit-hour limit (21-hour hard cap)",
                min_value=0,
                max_value=21,
                value=18,
                step=1,
                key="plan_limit",
            )
        if st.button("Generate study plan", type="primary"):
            result = api_request(
                "POST",
                "/study-plan",
                {
                    "completed_courses": completed_for_plan,
                    "start_semester": start_semester,
                    "max_credits": plan_limit,
                },
            )
            if result is not None:
                progress = result["progress"]
                st.metric(
                    "Credit-hour progress",
                    f"{progress['completedCreditHours']} / "
                    f"{progress['requiredCreditHours']} CH",
                )
                for category in result["audit"]:
                    required = int(category["requiredCredits"])
                    completed_hours = int(category["completedCredits"])
                    st.write(
                        f"{category['categoryName']}: "
                        f"{completed_hours} / {required} CH"
                    )
                    st.progress(
                        min(completed_hours / required, 1.0) if required else 1.0
                    )

                schedule_rows = [
                    {
                        "Term": f"{term['semester']} {term['sequence']}",
                        "Course": course["code"],
                        "Title": course["title"],
                        "Credits": course["credits"],
                        "Category": course["category"],
                    }
                    for term in result["schedule"]
                    for course in term["courses"]
                ]
                st.subheader("Semester schedule")
                st.dataframe(pd.DataFrame(schedule_rows), use_container_width=True)
                if result["unplannedCourses"]:
                    st.warning(
                        f"{len(result['unplannedCourses'])} courses could not be scheduled."
                    )
                    st.dataframe(
                        pd.DataFrame(result["unplannedCourses"]),
                        use_container_width=True,
                    )
                else:
                    st.success("All remaining catalog courses are scheduled.")
    else:
        st.info("The course catalog is unavailable until the API is running.")

with prerequisite_tab:
    st.subheader("Explore prerequisite chains and bottlenecks")
    if course_codes:
        target = st.selectbox("Target course", course_codes, key="prerequisite_target")
        if st.button("Explore prerequisites and bottlenecks"):
            chain = api_request("GET", f"/prereq-chain/{target}")
            demo = api_request("GET", "/sparql-demo")
            if chain is not None:
                prerequisites = chain["prerequisites"]
                st.write(f"Prerequisites for **{target}**")
                st.dataframe(pd.DataFrame(prerequisites), use_container_width=True)
                with st.expander("Inference trace"):
                    for line in chain["inference"]["trace"]:
                        st.write(f"- {line}")
            if demo is not None:
                bottlenecks = demo["queries"]["Q3"]["results"]
                chart_rows = [
                    {
                        "Course": row["code"],
                        "Downstream dependents": int(row["dependentCount"]),
                    }
                    for row in bottlenecks
                ]
                st.write("Most connected prerequisite bottlenecks")
                st.bar_chart(
                    pd.DataFrame(chart_rows).set_index("Course"),
                    use_container_width=True,
                )
    else:
        st.info("The course catalog is unavailable until the API is running.")

with inspector_tab:
    st.subheader("Inspect reusable SPARQL queries and reasoning rules")
    if st.button("Run Q1–Q6 against the knowledge base"):
        demo = api_request("GET", "/sparql-demo")
        if demo is not None:
            for name, result in demo["queries"].items():
                with st.expander(f"{name} — {len(result['results'])} result rows"):
                    st.code(result["query"], language="sparql")
                    st.dataframe(
                        pd.DataFrame(result["results"]),
                        use_container_width=True,
                    )
            st.subheader("Rules R1–R6")
            for name, description in demo["rules"].items():
                st.write(f"**{name}:** {description}")
