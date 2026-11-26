# Resume Analyzer (simple version)

Upload PDF resumes, enter a job's requirements, and the app finds each candidate's
name, contact details, skills, education and experience, then scores and ranks them.
No machine learning: it only uses keyword and pattern matching.

## Run it

Needs Python 3.10 or newer. Open a terminal inside this folder:

```bash
python -m venv venv
venv\Scripts\activate            # Windows
source venv/bin/activate         # macOS / Linux

pip install -r requirements.txt
streamlit run app.py
```

The app opens at http://localhost:8501

## Try it in 2 minutes

1. **Job Requirements**: title `Python Developer`, required `Python, NumPy, Pandas, FastAPI, SQL`,
   preferred `React, Git, REST APIs`, experience `3`, education `Bachelor's`. Click **Save**.
2. **Upload Resumes**: drop in all PDFs from `sample_resumes/` and click **Analyze**.
3. Look at **Candidate Ranking**, **Analytics** and **Candidate Details**.

Expected: 5 candidates analyzed, 3 files rejected (corrupted, scanned, password-protected).
Alice Johnson is first, Carol White is last.

## The files

| File | What it does |
|---|---|
| `app.py` | The screens. One function per page. |
| `style.css` | Colors and looks. Edit it to change the style. |
| `records.py` | Saves every analysis to `records.csv` (the Saved Records page reads it). |
| `analyzer.py` | The logic: read PDF, find information, find skills, score, rank. |
| `tests/test_analyzer.py` | Automatic checks. Run: `python -m unittest discover -s tests -v` |
| `sample_resumes/` | Example PDFs to try. |

## How the score works

Each part gets 0-100, then the parts are combined with weights:

| Part | Score | Weight |
|---|---|---|
| Required skills | skills found / skills asked | 70 |
| Preferred skills | skills found / skills asked | 15 |
| Experience | candidate years / required years (max 100) | 10 |
| Education | 100 if degree level is high enough, else 0 | 5 |

If the job does not ask for a part, or the resume does not show it, that part is
**skipped** and the other weights are re-balanced. A missing detail is never a penalty.

## Easy things to change (all in `analyzer.py`)

* **Add a skill:** add one line to `SKILLS`, e.g. `"Redis": [],`
* **Change score weights:** edit `WEIGHTS`
* **Change what counts as a "strong match":** edit `STRONG_MATCH`

## Limits

* Skills are found by keyword, so skills that are only implied are missed.
* Experience is counted in whole years from date ranges (like `2019 - 2022`) or from text like "5 years of experience".
* Scanned PDFs (pictures of text) cannot be read, because OCR is not included.
* The name is the first name-like line at the top of the resume, so unusual layouts may fail.
  Missing details show as "Not found"; the app never guesses.
* After changing the job, upload the resumes again to re-score them.

## Problems?

* `ModuleNotFoundError: fitz` → run `pip install pymupdf`
* Run `streamlit run app.py` from inside this folder.
