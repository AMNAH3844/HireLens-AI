# HireLens-AI

A multi-agent hiring assistant. **A human approves every important step; the AI only prepares and explains.**

| Phase | Agent | What it does | Status |
|---|---|---|---|
| 1 | **Scout-agent1** | HR writes a rough JD, Scout polishes it. HR uploads resumes; Scout scores each against the JD (with evidence) and builds a candidate profile. HR reviews and **finalises** profiles. | Built |
| 2 | Echo-agent2 | Screening call with consent, for finalised profiles only. | Next |
| 3 | Cal-agent3 | Interview slots + invitation email, sent only after HR approval. | After that |

## Quick start

```bash
# 1. (recommended) a fresh virtual environment
python -m venv .venv
.venv\Scripts\activate            # Windows      |  source .venv/bin/activate   (Mac/Linux)

# 2. install
pip install -r requirements-dev.txt

# 3. configure (optional - works without any key)
copy .env.example .env             # Windows      |  cp .env.example .env

# 4. run the tests, then the app (always from the project root)
pytest
streamlit run ui/Home.py
```

**Demo login (prototype only):** `hr@hirelens.demo` / `hirelens-demo` (change in `.env`).
Use only **synthetic** resumes. Generate samples with `python scripts/generate_synthetic_resumes.py`
(they appear in `data/synthetic_resumes/`; a rough JD is in `data/job_descriptions/sample_rough_jd.txt`).

## Scoring engines

Set `LLM_PROVIDER` in `.env`:

* `offline` (default) - free, deterministic rule-based engine. It really reads the resume (skills in context, years of
  experience, education) but is less nuanced than an AI model.
* `azure` - Azure OpenAI. Fill `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `CHAT_DEPLOYMENT` (the *deployment name*).
  If the model call fails, Scout falls back to the offline engine and tells the recruiter.

Never commit `.env`. Resumes sent to Azure leave your machine - use synthetic data until privacy review is done.

## How scoring stays honest

* The total score is computed **in code** from criterion scores and the rubric weights, not by the model.
* Evidence quotes are checked against the resume text; unverifiable quotes are removed and the criterion becomes "uncertain".
* "Uncertain" criteria are **excluded** from the total (missing data is not treated as a missing skill) and flagged.
* Skills only listed in a comma list count half; repeated keywords add nothing.
* Resume text is untrusted: prompt-injection phrases are flagged for HR and never obeyed; contact details returned by the
  model must literally appear in the resume.
* Nothing moves past "Scored - HR Review" without a human with the Recruiter/Admin role (enforced in `workflow/transitions.py`).
* Audit log records who/what/when; it never stores names, emails or phone numbers.

## Layout

```
ui/            Streamlit app (Home, Job descriptions, Resume review, Pipeline, Audit log)
agents/        scoring (Scout), common (LLM client, prompt guard)
app/services/  parsing, JD writer, candidate/requisition/user services, audit + approval
workflow/      candidate states and allowed transitions (the approval gates)
db/            SQLAlchemy models; SQLite by default (hirelens.db)
tests/         unit + database integration tests
```

## Limitations (known)

* Offline engine: relevance of "experience" is total years, not years in the specific field; addresses are only read when labelled.
* Scanned/image PDFs and password-protected files go to *Needs manual review* (no OCR yet).
* Resumes are scored one after another (no background queue); batch timings have not been measured yet.
* Single demo HR user; role-based access exists in the rules but there is no user-management screen yet.
