# University Course Prerequisite and Degree Planning System

An ontology-backed degree planner for a BS Artificial Intelligence curriculum.
The included curriculum is a realistic project sample, not an official NUST
course listing. Course facts and prerequisite relationships are sourced from
[`kb/bsai_curriculum.csv`](kb/bsai_curriculum.csv) and generated into RDF using
the `http://nust.edu.pk/bsai#` namespace.

## Architecture

```text
kb/bsai_curriculum.csv
          |
          v
kb/build_ontology.py -----> kb/university_kb.ttl / kb/university_kb.owl
                                      |
                                      v
backend/kb_loader.py -- OWL-RL closure
          |
          +--> backend/sparql_queries.py (Q1-Q6)
          +--> backend/reasoning_engine.py (R1-R6, traces)
          +--> backend/study_planner.py (topological semester plan and audit)
                       |                         |
                       v                         v
                backend/api.py <---------- frontend/app.py
          |
          +--> tests/ and demo/
```

The planner reads prerequisites, offerings, credits, categories, and standing
requirements from the RDF graph. SPARQL queries retrieve those facts; the
reasoning engine applies eligibility, corequisite, credit-limit, and degree
audit rules and returns traces. The study planner topologically orders the
prerequisite graph and validates schedules through those rules. The default
term load is 18 credit hours, capped at 21.

## Setup

Python 3.10 or later is required. Create and activate a virtual environment,
then install dependencies and build the knowledge base.

### Windows PowerShell

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python kb\build_ontology.py
```

### Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python kb/build_ontology.py
```

## Run the application

Start the API in one terminal:

```bash
uvicorn backend.api:app --reload
```

Start the Streamlit interface in another terminal:

```bash
streamlit run frontend/app.py
```

The API provides:

- `GET /courses`
- `POST /check-eligibility`
- `POST /study-plan`
- `GET /prereq-chain/{course_code}`
- `GET /sparql-demo`

## Tests, evaluation, and demo

Run the pytest suite:

```bash
pytest -q
```

Generate the scenario table, CSV results, and overall inference accuracy:

```bash
python tests/generate_eval_report.py
```

The report uses the cases in [`tests/test_cases.json`](tests/test_cases.json)
and saves [`tests/evaluation_results.csv`](tests/evaluation_results.csv).

Run the interactive-terminal-style KRR walkthrough:

```bash
python demo/krr_demo.py
```

Use `--triples 12` to change how many stored ontology triples are shown.

## Viva demo steps

1. Build the knowledge base and show the course individuals and inferred
   prerequisite triples with `python demo/krr_demo.py`.
2. Walk through SPARQL Q1-Q6: prerequisite chain, eligibility, bottlenecks,
   degree audit, blocking chain, and offered courses/corequisites.
3. Show R1-R6 decisions and traces, especially a missing prerequisite and
   FYP-I's 90-credit-hour standing requirement.
4. Open the Streamlit app and demonstrate the Eligibility Checker, Study Plan
   & Degree Audit, Prerequisite Explorer, and SPARQL & Rules Inspector tabs.
5. Run `pytest -q` and the evaluation report to show the scenario results and
   accuracy summary.
