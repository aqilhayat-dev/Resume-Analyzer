"""
analyzer.py - the "brain" of the app. It has NO Streamlit code.

What it does, step by step:
    1. read_pdf()          PDF file  ->  plain text
    2. find_...() helpers  text      ->  name, email, phone, education, experience, projects
    3. find_skills()       text      ->  list of skills
    4. score_candidate()   skills etc + job  ->  match score (0-100)
    5. rank_candidates()   list of candidates  ->  sorted list with ranks
"""
import re
from datetime import date

import fitz  # PyMuPDF: reads PDF files
import pandas as pd

# ============================================================================
# 1. SETTINGS (change these to customise the app)
# ============================================================================

# Skills the app knows about.  Format:  "Skill name": ["other spellings"]
# To add a skill, just add one line here.
SKILLS = {
    "Python": [],
    "Java": [],
    "JavaScript": [],
    "C++": ["cpp"],
    "C": [],
    "NumPy": [],
    "Pandas": [],
    "Matplotlib": [],
    "Seaborn": [],
    "Excel": [],
    "React": ["React.js", "ReactJS"],
    "HTML": [],
    "CSS": [],
    "Tailwind CSS": ["Tailwind"],
    "FastAPI": ["Fast API"],
    "Django": [],
    "Flask": [],
    "SQL": [],
    "MySQL": [],
    "PostgreSQL": ["Postgres"],
    "MongoDB": ["Mongo DB"],
    "Git": [],
    "GitHub": [],
    "Docker": [],
    "Linux": [],
}

# These words are also normal English ("react to feedback", "excel at teamwork"),
# so we only count them when written with a capital letter.
CASE_SENSITIVE_SKILLS = ["C", "React", "Excel"]

# Education levels from lowest to highest.
EDUCATION_LEVELS = {"Diploma": 1, "Associate": 2, "Bachelor's": 3, "Master's": 4, "PhD": 5}

# How much each part of the score is worth (they do not need to add up to 100).
WEIGHTS = {"required": 70, "preferred": 15, "experience": 10, "education": 5}

STRONG_MATCH = 70  # a score at or above this counts as a "strong match"

# ============================================================================
# 2. READING A PDF
# ============================================================================


def read_pdf(file_bytes):
    """Return (text, error). If reading works, error is None. Otherwise text is ''."""
    try:
        pdf = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception:
        return "", "Corrupted file: this is not a valid PDF."

    if pdf.needs_pass:
        return "", "The PDF is password-protected."

    text = "\n".join(page.get_text() for page in pdf).strip()
    if len(text) < 30:
        return "", "No text found. This looks like a scanned PDF (OCR is not supported)."
    return text, None


# ============================================================================
# 3. FINDING INFORMATION IN THE TEXT
# ============================================================================

# Headings we recognise. A section runs from its heading to the next heading.
SECTION_HEADINGS = {
    "education": ["education", "academic background", "qualifications"],
    "experience": ["experience", "work experience", "professional experience",
                   "employment history", "work history", "internships"],
    "projects": ["projects", "personal projects", "academic projects", "key projects"],
    "skills": ["skills", "technical skills", "key skills", "core competencies"],
}
OTHER_HEADINGS = ["summary", "profile", "objective", "certifications", "achievements",
                  "awards", "languages", "interests", "references", "contact"]


def get_section(text, section_name):
    """Return the text under a heading, e.g. get_section(text, "education")."""
    all_headings = OTHER_HEADINGS + [h for names in SECTION_HEADINGS.values() for h in names]
    section_lines = []
    inside = False
    for line in text.splitlines():
        heading = re.sub(r"[^a-z ]", "", line.lower()).strip()  # "EDUCATION:" -> "education"
        if heading in all_headings:
            inside = heading in SECTION_HEADINGS[section_name]
        elif inside and line.strip():
            section_lines.append(line.strip())
    return "\n".join(section_lines)


def find_email(text):
    match = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
    return match.group(0).lower() if match else None


def find_phone(text):
    for match in re.finditer(r"\+?\(?\d[\d ().-]{7,}\d", text):
        digits = re.sub(r"\D", "", match.group(0))  # keep only the digits
        if 10 <= len(digits) <= 15:
            return match.group(0).strip()
    return None


NOT_NAMES = ["resume", "curriculum", "vitae", "profile", "summary", "contact", "education",
             "experience", "skills", "projects", "engineer", "developer", "analyst",
             "manager", "designer", "university", "college"]


def find_name(text):
    """The name is usually the first short line made of 2-4 capitalised words."""
    for line in text.splitlines()[:10]:
        line = line.strip()
        words = line.split()
        looks_like_name = (
            2 <= len(words) <= 4
            and all(re.fullmatch(r"[A-Za-z.'-]+", w) and w[0].isupper() for w in words)
            and not any(w.lower() in NOT_NAMES for w in words)
        )
        if looks_like_name:
            return line.title() if line.isupper() else line
    return None


# Words that show a degree (checked in lowercase text) ...
DEGREE_WORDS = {
    "PhD": ["phd", "ph.d", "doctorate"],
    "Master's": ["master of", "master's", "master’s", "masters", "master in"],
    "Bachelor's": ["bachelor"],
    "Associate": ["associate degree", "associate of"],
    "Diploma": ["diploma"],
}
# ... and short forms such as "BSc" (checked exactly, dots removed).
DEGREE_SHORT_FORMS = {
    "PhD": ["PhD"],
    "Master's": ["MSc", "MS", "MTech", "MBA", "MCA"],
    "Bachelor's": ["BSc", "BS", "BTech", "BE", "BCA", "BBA", "BA"],
}


def find_education(text):
    """Return the highest degree as {"level", "rank", "detail"}, or None."""
    section = get_section(text, "education")
    lines = (section or text).splitlines()
    best = None  # the highest degree found so far
    for line in lines:
        words_in_line = line.lower()
        short_forms = [w.replace(".", "") for w in re.findall(r"[A-Za-z.]+", line)] if section else []
        for level, rank in EDUCATION_LEVELS.items():
            found_word = any(word in words_in_line for word in DEGREE_WORDS.get(level, []))
            found_short = any(s in short_forms for s in DEGREE_SHORT_FORMS.get(level, []))
            if (found_word or found_short) and (best is None or rank > best["rank"]):
                best = {"level": level, "rank": rank, "detail": line}
    return best


def find_experience_years(text):
    """Return years of experience (a number), or None if we cannot tell.

    Two ways to find it, and we keep the bigger answer:
      a) the resume says it:        "5+ years of experience"
      b) we add up date ranges:     "Jan 2019 - Present"
    """
    # a) stated in the text
    stated = [int(n) for n in re.findall(r"(\d{1,2})\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:\w+\s+){0,2}experience",
                                         text, re.I)]

    # b) date ranges inside the Experience section.
    # We collect every year worked in a set, so overlapping jobs are not counted twice.
    years_worked = set()
    date_range = r"((?:19|20)\d{2})\s*(?:-|–|—|to)\s*(?:[A-Za-z]{3,9}\.?\s+)?((?:19|20)\d{2}|present|current|now)"
    for start, end in re.findall(date_range, get_section(text, "experience"), re.I):
        end_year = int(end) if end.isdigit() else date.today().year
        years_worked.update(range(int(start), end_year))  # 2019-2022 -> 2019, 2020, 2021

    years = max(stated + [len(years_worked)])
    return years if years > 0 else None


def find_projects(text):
    """Return the lines written under the Projects heading (max 10)."""
    lines = get_section(text, "projects").splitlines()
    return [line.strip(" -•*–") for line in lines][:10]


# ============================================================================
# 4. FINDING SKILLS
# ============================================================================


def make_skill_pattern(skill, other_spellings=()):
    """Build a search pattern for one skill.

    The pattern checks the characters around the skill, so "Java" is NOT found
    inside "JavaScript", and "SQL" is NOT found inside "MySQL".
    """
    names = sorted([skill, *other_spellings], key=len, reverse=True)
    body = "|".join(re.escape(name) for name in names)
    flags = 0 if skill in CASE_SENSITIVE_SKILLS else re.IGNORECASE
    return re.compile(rf"(?<![A-Za-z0-9+#])(?:{body})(?![A-Za-z+#])", flags)


SKILL_PATTERNS = {skill: make_skill_pattern(skill, others) for skill, others in SKILLS.items()}

# Lets us turn "numpy" or "postgres" into the proper name "NumPy" / "PostgreSQL".
PROPER_NAME = {}
for _skill, _others in SKILLS.items():
    for _name in [_skill, *_others]:
        PROPER_NAME[_name.lower()] = _skill


def split_skills(raw_text):
    """Turn "python, numpy; SQL" into ["Python", "NumPy", "SQL"] (no duplicates)."""
    skills = []
    for part in re.split(r"[,;\n]", raw_text or ""):
        part = part.strip()
        skill = PROPER_NAME.get(part.lower(), part)
        if skill and skill.lower() not in [s.lower() for s in skills]:
            skills.append(skill)
    return skills


def find_skills(text, job_skills=()):
    """Return every known skill found in the text.

    job_skills are the skills typed by the recruiter. We search for them too,
    so a skill that is not in SKILLS (like "Kubernetes") can still be matched.
    """
    found = [skill for skill, pattern in SKILL_PATTERNS.items() if pattern.search(text)]
    for skill in job_skills:
        if skill not in SKILL_PATTERNS and make_skill_pattern(skill).search(text):
            found.append(skill)
    return found


# ============================================================================
# 5. SCORING
# ============================================================================


def percent(part, total):
    """part/total as a percentage, or None when there is nothing to measure."""
    return part / total * 100 if total else None


def score_candidate(candidate, job):
    """Compare one candidate with the job and return all scores.

    Each part gets a score from 0 to 100:
        required   = required skills found / required skills asked
        preferred  = preferred skills found / preferred skills asked
        experience = candidate years / required years (max 100)
        education  = 100 if the degree level is high enough, else 0

    A part is SKIPPED (score None) when the job does not ask for it, or when the
    resume does not show it. The remaining weights are then re-balanced, so a
    missing detail never counts as a failure.
    """
    have = [s.lower() for s in candidate["skills"]]
    matched_required = [s for s in job["required_skills"] if s.lower() in have]
    matched_preferred = [s for s in job["preferred_skills"] if s.lower() in have]
    wanted = [s.lower() for s in job["required_skills"] + job["preferred_skills"]]

    scores = {
        "required": percent(len(matched_required), len(job["required_skills"])),
        "preferred": percent(len(matched_preferred), len(job["preferred_skills"])),
        "experience": None,
        "education": None,
    }
    if job["min_experience"] and candidate["experience_years"] is not None:
        scores["experience"] = min(candidate["experience_years"] / job["min_experience"], 1) * 100
    if job["required_education"] and candidate["education"]:
        enough = candidate["education"]["rank"] >= EDUCATION_LEVELS[job["required_education"]]
        scores["education"] = 100 if enough else 0

    # Weighted average of the parts that apply.
    used = {part: score for part, score in scores.items() if score is not None}
    total_weight = sum(WEIGHTS[part] for part in used)
    final = sum(score * WEIGHTS[part] for part, score in used.items()) / total_weight if used else 0

    return {
        "final": round(final, 1),
        "required": round(scores["required"] or 0, 1),
        "scores": {part: None if s is None else round(s, 1) for part, s in scores.items()},
        "weights_used": {part: WEIGHTS[part] / total_weight * 100 for part in used},
        "matched_required": matched_required,
        "missing_required": [s for s in job["required_skills"] if s.lower() not in have],
        "matched_preferred": matched_preferred,
        "additional": [s for s in candidate["skills"] if s.lower() not in wanted],
    }


# ============================================================================
# 6. PUTTING IT ALL TOGETHER
# ============================================================================


def analyze_resume(file_name, file_bytes, job):
    """Analyze one PDF. Returns (candidate, None) or (None, error_message)."""
    text, error = read_pdf(file_bytes)
    if error:
        return None, error
    return analyze_text(file_name, text, job), None


def analyze_text(file_name, text, job):
    """Analyze resume text and return a candidate dictionary."""
    name = find_name(text)

    # Hide the email and name before looking for skills (avoids false matches).
    skill_text = re.sub(r"[\w.+-]+@[\w.-]+", " ", text)
    if name:
        skill_text = skill_text.replace(name, " ")

    candidate = {
        "file_name": file_name,
        "name": name,
        "email": find_email(text),
        "phone": find_phone(text),
        "education": find_education(text),
        "experience_years": find_experience_years(text),
        "skills": find_skills(skill_text, job["required_skills"] + job["preferred_skills"]),
        "projects": find_projects(text),
    }
    candidate["score"] = score_candidate(candidate, job)
    return candidate


def label(candidate):
    """Name to show on screen."""
    return candidate["name"] or f"Unknown ({candidate['file_name']})"


def rank_candidates(candidates):
    """Sort best-first and give each candidate its place in the list: 1, 2, 3 ...
    (If scores are equal, the one with more required skills goes first, then A-Z.)"""
    ranked = sorted(candidates, key=lambda c: (-c["score"]["final"], -c["score"]["required"], label(c)))
    for position, c in enumerate(ranked, start=1):
        c["rank"] = position
    return ranked


# ============================================================================
# 7. TABLE AND CSV (for the screen and for downloading)
# ============================================================================


def candidates_table(candidates):
    """Turn the candidates into a pandas table (one row per candidate)."""
    rows = []
    for c in candidates:
        s = c["score"]
        rows.append({
            "Rank": c["rank"],
            "Candidate": label(c),
            "Match %": s["final"],
            "Required %": s["scores"]["required"],
            "Experience (yrs)": c["experience_years"],
            "Education": c["education"]["level"] if c["education"] else None,
            "Email": c["email"],
            "Phone": c["phone"],
            "Matched Skills": ", ".join(s["matched_required"] + s["matched_preferred"]),
            "Missing Skills": ", ".join(s["missing_required"]),
            "File": c["file_name"],
        })
    return pd.DataFrame(rows)


def to_csv(table):
    """Make CSV bytes. Text starting with = + - @ could run as a formula in Excel,
    so we put a ' in front of it to keep it harmless."""
    def make_safe(value):
        if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
            return "'" + value
        return value

    return table.map(make_safe).to_csv(index=False).encode("utf-8-sig")
