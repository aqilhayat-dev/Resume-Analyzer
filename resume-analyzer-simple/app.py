"""
Resume Analyzer - the screen (user interface).   Run it with:   streamlit run app.py

All the real work happens in analyzer.py. This file only shows things on screen.
Each page of the app is one function, so you can read them one at a time.
"""
from collections import Counter
from datetime import datetime

import pandas as pd
import streamlit as st

from analyzer import (EDUCATION_LEVELS, STRONG_MATCH, analyze_resume, candidates_table,
                      label, rank_candidates, split_skills, to_csv)
from records import delete_records, load_records, save_records

st.set_page_config(page_title="Resume Analyzer", page_icon="📄", layout="wide")

# Style: read style.css and give it to the page.
with open("style.css", encoding="utf-8") as css_file:
    st.markdown(f"<style>{css_file.read()}</style>", unsafe_allow_html=True)

# ----------------------------------------------------------------------------
# Memory: st.session_state keeps our data while the user moves between pages.
# ----------------------------------------------------------------------------
ss = st.session_state
ss.setdefault("job", None)            # the job requirements (a dictionary)
ss.setdefault("candidates", [])       # analyzed candidates, best first
ss.setdefault("failed", [])           # files that could not be read
ss.setdefault("total_files", 0)       # how many files were uploaded
ss.setdefault("analyzed_job", None)   # the job used for the last analysis
ss.setdefault("analyzed_at", "")      # when the last analysis ran
ss.setdefault("uploader_key", 0)      # changing this empties the file uploader

EDUCATION_OPTIONS = ["Not required"] + list(EDUCATION_LEVELS)


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def show_skills(skills):
    """Show a list of skills as small tags."""
    st.markdown(" ".join(f"`{s}`" for s in skills) if skills else "_None_")


def count_skills(candidates):
    """How many candidates have each skill? Returns a pandas Series."""
    counts = Counter(skill for c in candidates for skill in c["skills"])
    return pd.Series(counts, dtype=int).sort_values(ascending=False)


def clear_results():
    ss.candidates, ss.failed, ss.total_files = [], [], 0
    ss.analyzed_job, ss.analyzed_at = None, ""
    ss.uploader_key += 1


def clear_everything():
    clear_results()
    ss.job = None


def no_results_message():
    st.info("No results yet. Save a job (Job Requirements page), then upload resumes.")


# ----------------------------------------------------------------------------
# Page 1: Dashboard
# ----------------------------------------------------------------------------
def dashboard_page():
    st.title("Dashboard")
    if not ss.candidates:
        st.info("**How to start:**\n\n1. Open **Job Requirements** and save a job.\n"
                "2. Open **Upload Resumes**, add PDF files and click *Analyze*.\n"
                "3. Come back here to see the results.")
        return

    scores = [c["score"]["final"] for c in ss.candidates]
    best, worst = ss.candidates[0], ss.candidates[-1]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Resumes uploaded", ss.total_files)
    col2.metric("Candidates analyzed", len(ss.candidates))
    col3.metric("Average match", f"{sum(scores) / len(scores):.1f}%")
    col4.metric(f"Strong matches (≥{STRONG_MATCH}%)", sum(s >= STRONG_MATCH for s in scores))

    col5, col6 = st.columns(2)
    col5.metric("Best candidate", label(best), f"{best['score']['final']}%", delta_color="off")
    col6.metric("Lowest candidate", label(worst), f"{worst['score']['final']}%", delta_color="off")

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Most common skills")
        top_skills = count_skills(ss.candidates).head(10)
        if top_skills.empty:
            st.info("No skills were found in these resumes.")
        else:
            st.bar_chart(top_skills)
    with right:
        st.subheader("Last analysis")
        st.write(f"**Job:** {ss.analyzed_job['title']}")
        st.write(f"**Time:** {ss.analyzed_at}")
        if ss.failed:
            st.warning(f"{len(ss.failed)} file(s) could not be read (see the Upload Resumes page).")
        if ss.job != ss.analyzed_job:
            st.warning("The job changed after this analysis. Upload the resumes again to update the scores.")


# ----------------------------------------------------------------------------
# Page 2: Job Requirements
# ----------------------------------------------------------------------------
def job_page():
    st.title("Job Requirements")
    st.caption("Describe the job. Every resume will be scored against it.")

    # Start with the saved job, or with empty values if there is none yet.
    job = ss.job or {"title": "", "required_skills": [], "preferred_skills": [],
                     "min_experience": None, "required_education": None}

    # A form sends all its fields together when the button is pressed.
    with st.form("job_form"):
        title = st.text_input("Job title *", value=job["title"], placeholder="e.g. Python Developer")
        required = st.text_area("Required skills * (separate with commas)",
                                value=", ".join(job["required_skills"]),
                                placeholder="Python, NumPy, Pandas, FastAPI, SQL")
        preferred = st.text_area("Preferred skills (optional, separate with commas)",
                                 value=", ".join(job["preferred_skills"]),
                                 placeholder="React, Git, REST APIs")
        col1, col2 = st.columns(2)
        min_experience = col1.number_input("Minimum years of experience (0 = not required)",
                                           min_value=0.0, max_value=50.0, step=0.5,
                                           value=job["min_experience"] or 0.0)
        education = col2.selectbox("Minimum education", EDUCATION_OPTIONS,
                                   index=EDUCATION_OPTIONS.index(job["required_education"] or "Not required"))
        saved = st.form_submit_button("Save job requirements", type="primary")

    if saved:
        new_job = {
            "title": title.strip(),
            "required_skills": split_skills(required),
            "preferred_skills": split_skills(preferred),
            "min_experience": min_experience or None,
            "required_education": None if education == "Not required" else education,
        }
        # Check the input and show every problem we find.
        problems = []
        if not new_job["title"]:
            problems.append("Enter a job title.")
        if not new_job["required_skills"]:
            problems.append("Add at least one required skill.")
        both = {s.lower() for s in new_job["required_skills"]} & {s.lower() for s in new_job["preferred_skills"]}
        if both:
            problems.append("These skills are in both lists: " + ", ".join(sorted(both)))

        if problems:
            for problem in problems:
                st.error(problem)
        else:
            ss.job = new_job
            st.success(f"Saved **{new_job['title']}**. Now open the *Upload Resumes* page.")
            st.write("**Required:** " + ", ".join(new_job["required_skills"]))
            st.write("**Preferred:** " + (", ".join(new_job["preferred_skills"]) or "none"))


# ----------------------------------------------------------------------------
# Page 3: Upload Resumes
# ----------------------------------------------------------------------------
def upload_page():
    st.title("Upload Resumes")
    if not ss.job:
        st.warning("Save the job requirements first (Job Requirements page).")
        return

    st.write(f"Analyzing for **{ss.job['title']}**  ·  required skills: {', '.join(ss.job['required_skills'])}")
    files = st.file_uploader("Drag and drop PDF resumes here", type=["pdf"],
                             accept_multiple_files=True, key=f"uploader_{ss.uploader_key}")

    if st.button("Analyze", type="primary", disabled=not files):
        candidates, failed = [], []
        progress = st.progress(0.0, text="Starting...")
        for number, file in enumerate(files, start=1):
            progress.progress((number - 1) / len(files), text=f"Analyzing {file.name} ({number}/{len(files)})")
            candidate, error = analyze_resume(file.name, file.getvalue(), ss.job)
            if candidate:
                candidates.append(candidate)
            else:
                failed.append({"File": file.name, "Problem": error})
        progress.progress(1.0, text="Done")

        ss.candidates = rank_candidates(candidates)
        ss.failed = failed
        ss.total_files = len(files)
        ss.analyzed_job = ss.job
        ss.analyzed_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        if ss.candidates:  # keep a copy in records.csv for the Saved Records page
            save_records(candidates_table(ss.candidates), ss.job["title"], ss.analyzed_at)

    if ss.analyzed_at:
        st.divider()
        if ss.candidates:
            st.success(f"{len(ss.candidates)} of {ss.total_files} resume(s) analyzed at {ss.analyzed_at}. "
                       "Open the **Candidate Ranking** page to see the results.")
        else:
            st.error("None of the files could be analyzed.")
        if ss.failed:
            st.warning(f"{len(ss.failed)} file(s) could not be analyzed:")
            st.dataframe(pd.DataFrame(ss.failed), hide_index=True)


# ----------------------------------------------------------------------------
# Page 4: Candidate Ranking
# ----------------------------------------------------------------------------
def ranking_page():
    st.title("Candidate Ranking")
    if not ss.candidates:
        no_results_message()
        return
    if ss.job != ss.analyzed_job:
        st.warning("The job changed after this analysis, so these scores may be out of date. "
                   "Upload the resumes again to update them.")

    table = candidates_table(ss.candidates)

    # Filter (to search old candidates, use the Saved Records page)
    min_score = st.slider("Minimum match %", 0, 100, 0, step=5)
    table = table[table["Match %"] >= min_score]

    if table.empty:
        st.info("No candidates match these filters.")
        return

    st.dataframe(table, hide_index=True, column_config={
        "Match %": st.column_config.ProgressColumn("Match %", min_value=0, max_value=100, format="%.1f"),
    })
    st.caption("An empty cell means the information was not found in the resume.")
    st.download_button("Download as CSV", data=to_csv(table), file_name="candidate_ranking.csv", mime="text/csv")


# ----------------------------------------------------------------------------
# Page 5: Analytics (charts)
# ----------------------------------------------------------------------------
def analytics_page():
    st.title("Analytics")
    if not ss.candidates:
        no_results_message()
        return

    job = ss.analyzed_job
    table = candidates_table(ss.candidates)
    job_skills = job["required_skills"] + job["preferred_skills"]

    left, right = st.columns(2)
    with left:
        st.subheader("Match score of each candidate")
        st.bar_chart(table.set_index("Candidate")["Match %"])
    with right:
        st.subheader("How many candidates have each skill")
        top_skills = count_skills(ss.candidates)
        if top_skills.empty:
            st.info("No skills found.")
        else:
            st.bar_chart(top_skills)

    left, right = st.columns(2)
    with left:
        st.subheader("Skill gap: % of candidates missing each skill")
        missing = {}
        for skill in job_skills:
            without_skill = [c for c in ss.candidates if skill.lower() not in [s.lower() for s in c["skills"]]]
            missing[skill] = len(without_skill) / len(ss.candidates) * 100
        st.bar_chart(pd.Series(missing))
    with right:
        st.subheader("Match score groups")
        groups = pd.cut(table["Match %"], bins=[-1, 20, 40, 60, 80, 100],
                        labels=["0-20", "21-40", "41-60", "61-80", "81-100"])
        group_counts = groups.value_counts().sort_index()
        group_counts.index = group_counts.index.astype(str)  # chart labels must be plain text
        st.bar_chart(group_counts)

    st.subheader("Required skills: who has what?")
    coverage = {}
    for c in ss.candidates:
        have = [s.lower() for s in c["skills"]]
        coverage[label(c)] = {skill: "✔" if skill.lower() in have else "✘" for skill in job["required_skills"]}
    st.dataframe(pd.DataFrame(coverage).T)


# ----------------------------------------------------------------------------
# Page 6: Candidate Details
# ----------------------------------------------------------------------------
def details_page():
    st.title("Candidate Details")
    if not ss.candidates:
        no_results_message()
        return

    # The selectbox gives us the position (0, 1, 2 ...) of the chosen candidate.
    def option_text(position):
        candidate = ss.candidates[position]
        return f"#{candidate['rank']}  {label(candidate)}  ({candidate['score']['final']}%)"

    position = st.selectbox("Choose a candidate", range(len(ss.candidates)), format_func=option_text)
    c = ss.candidates[position]
    s = c["score"]

    st.header(label(c))
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Match", f"{s['final']}%")
    col2.metric("Rank", f"#{c['rank']} of {len(ss.candidates)}")
    col3.metric("Experience", f"{c['experience_years']} yrs" if c["experience_years"] else "Not found")
    col4.metric("Education", c["education"]["level"] if c["education"] else "Not found")

    left, right = st.columns(2)
    with left:
        st.subheader("Contact & background")
        st.write(f"**Email:** {c['email'] or 'Not found'}")
        st.write(f"**Phone:** {c['phone'] or 'Not found'}")
        st.write(f"**Education:** {c['education']['detail'] if c['education'] else 'Not found'}")
        st.write(f"**File:** {c['file_name']}")
    with right:
        st.subheader("Score breakdown")
        rows = []
        for part in ["required", "preferred", "experience", "education"]:
            score = s["scores"][part]
            rows.append({"Part": part.capitalize(),
                         "Score %": "Not used" if score is None else score,
                         "Weight %": round(s["weights_used"].get(part, 0), 1)})
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption("A part is 'Not used' when the job does not ask for it or the resume does not show it. "
                   "The other weights are then adjusted, so missing details never count against a candidate.")

    st.subheader("Skills")
    col1, col2, col3 = st.columns(3)
    col1.markdown("**Matched skills**")
    with col1:
        show_skills(s["matched_required"] + s["matched_preferred"])
    col2.markdown("**Missing required skills**")
    with col2:
        show_skills(s["missing_required"])
    col3.markdown("**Other skills**")
    with col3:
        show_skills(s["additional"])

    st.subheader("Projects")
    if c["projects"]:
        for line in c["projects"]:
            st.write("• " + line)
    else:
        st.info("No Projects section found in this resume.")


# ----------------------------------------------------------------------------
# Page 7: Saved Records (history of all analyses, with search)
# ----------------------------------------------------------------------------
def records_page():
    st.title("Saved Records")
    st.caption("Every analysis is saved in records.csv, so you can search all past candidates here.")
    records = load_records()
    if records.empty:
        st.info("No saved records yet. Analyze some resumes first.")
        return

    col1, col2 = st.columns(2)
    search = col1.text_input("Search by name, skill or email")
    jobs = ["All jobs"] + sorted(records["Job"].dropna().unique())
    job_filter = col2.selectbox("Job", jobs)

    if search:
        # look in every column as text, ignore capital letters
        text = records.astype(str).agg(" ".join, axis=1)
        records = records[text.str.contains(search, case=False, regex=False)]
    if job_filter != "All jobs":
        records = records[records["Job"] == job_filter]

    if records.empty:
        st.info("Nothing matches your search.")
        return
    # Rank = place in the list shown here (best match first): 1, 2, 3 ...
    records = records.sort_values("Match %", ascending=False).reset_index(drop=True)
    records["Rank"] = records.index + 1
    st.dataframe(records, hide_index=True, column_config={
        "Match %": st.column_config.ProgressColumn("Match %", min_value=0, max_value=100, format="%.1f"),
    })
    st.download_button("Download as CSV", data=to_csv(records), file_name="saved_records.csv", mime="text/csv")
    st.button("Delete all saved records", on_click=delete_records)


# ----------------------------------------------------------------------------
# Sidebar menu: shows the page the user picked
# ----------------------------------------------------------------------------
PAGES = {
    "Dashboard": dashboard_page,
    "Job Requirements": job_page,
    "Upload Resumes": upload_page,
    "Candidate Ranking": ranking_page,
    "Analytics": analytics_page,
    "Candidate Details": details_page,
    "Saved Records": records_page,
}

st.sidebar.title("📄 Resume Analyzer")
chosen_page = st.sidebar.radio("Go to", list(PAGES), label_visibility="collapsed")
st.sidebar.divider()
st.sidebar.caption(f"**Job:** {ss.job['title'] if ss.job else 'not set'}")
st.sidebar.caption(f"**Candidates analyzed:** {len(ss.candidates)}")
st.sidebar.button("Clear results", on_click=clear_results, help="Removes candidates but keeps the job.")
st.sidebar.button("Clear everything", on_click=clear_everything, help="Removes candidates and the job.")
st.sidebar.caption("PDF files are never saved. Only the results are saved, in records.csv.")

PAGES[chosen_page]()  # run the chosen page
