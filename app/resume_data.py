"""What a resume contains, the wizard steps, the templates, and form parsing."""
import base64

TEMPLATES = [
    {"id": "classic", "name": "Classic", "desc": "Timeless serif layout that suits every role."},
    {"id": "modern", "name": "Modern", "desc": "Navy sidebar with photo, contacts and skills."},
    {"id": "minimal", "name": "Minimal", "desc": "Clean single column with lots of white space."},
    {"id": "professional", "name": "Professional", "desc": "Two columns, sharp headings, easy to scan."},
    {"id": "creative", "name": "Creative", "desc": "Bold colour header that gets noticed."},
]
TEMPLATE_IDS = [t["id"] for t in TEMPLATES]

STEPS = [
    ("personal", "Personal details"),
    ("summary", "Summary"),
    ("education", "Education"),
    ("experience", "Experience"),
    ("projects", "Projects"),
    ("skills", "Skills & languages"),
    ("certificates", "Certificates"),
    ("finish", "Choose template"),
]
STEP_IDS = [s for s, _ in STEPS]

PERSONAL_FIELDS = ["full_name", "job_title", "email", "phone", "location", "website", "linkedin"]

# Repeating sections: the field names of one entry
LIST_FIELDS = {
    "education": ["degree", "school", "location", "start", "end", "details"],
    "experience": ["role", "company", "location", "start", "end", "details"],
    "projects": ["name", "link", "tech", "details"],
    "certificates": ["name", "issuer", "year"],
}

MAX_PHOTO_BYTES = 2 * 1024 * 1024
_IMAGE_MAGIC = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"RIFF": "image/webp",
}


def empty_resume():
    return {
        "personal": {f: "" for f in PERSONAL_FIELDS} | {"photo": ""},
        "summary": "",
        "education": [],
        "experience": [],
        "projects": [],
        "skills": [],
        "languages": [],
        "certificates": [],
        "achievements": "",
    }


def split_items(text):
    """'Python, SQL\\nDocker' -> ['Python', 'SQL', 'Docker'] (no duplicates, order kept)."""
    items = []
    for chunk in (text or "").replace("\n", ",").split(","):
        chunk = chunk.strip()
        if chunk and chunk.lower() not in (i.lower() for i in items):
            items.append(chunk[:60])
    return items[:40]


def parse_list(form, section):
    """Every entry block repeats the same input names, so getlist() lines them up."""
    fields = LIST_FIELDS[section]
    columns = [form.getlist(f) for f in fields]
    entries = []
    for values in zip(*columns):
        entry = {f: (v or "").strip() for f, v in zip(fields, values)}
        if any(entry.values()):
            entries.append(entry)
    return entries[:20]


def read_photo(file_storage):
    """Uploaded photo -> data URI stored with the resume. Returns (uri, error)."""
    raw = file_storage.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        return None, "Photo is too big, please use one under 2 MB."
    for magic, mime in _IMAGE_MAGIC.items():
        if raw.startswith(magic) and (mime != "image/webp" or raw[8:12] == b"WEBP"):
            return f"data:{mime};base64," + base64.b64encode(raw).decode(), None
    return None, "Photo must be a JPG, PNG or WebP image."


def apply_step(step, form, files, data):
    """Copy one wizard step's form into the resume dict. Returns an error or None."""
    if step == "personal":
        for f in PERSONAL_FIELDS:
            data["personal"][f] = form.get(f, "").strip()[:200]
        if form.get("remove_photo"):
            data["personal"]["photo"] = ""
        upload = files.get("photo")
        if upload and upload.filename:
            uri, error = read_photo(upload)
            if error:
                return error
            data["personal"]["photo"] = uri
        if not data["personal"]["full_name"]:
            return "Please enter your full name."
    elif step == "summary":
        data["summary"] = form.get("summary", "").strip()[:2000]
    elif step in ("education", "experience", "projects"):
        data[step] = parse_list(form, step)
    elif step == "skills":
        data["skills"] = split_items(form.get("skills"))
        data["languages"] = split_items(form.get("languages"))
    elif step == "certificates":
        data["certificates"] = parse_list(form, "certificates")
        data["achievements"] = form.get("achievements", "").strip()[:2000]
    return None


SAMPLE_RESUME = {
    "personal": {
        "full_name": "Emily Williams",
        "job_title": "Digital Marketing Project Manager",
        "email": "emily.williams@example.com",
        "phone": "+1 555 0142",
        "location": "Austin, TX",
        "website": "emilywilliams.example.com",
        "linkedin": "linkedin.com/in/emily-williams",
        "photo": "",
    },
    "summary": (
        "Project manager with 6 years of experience running data-driven marketing "
        "campaigns. Led cross-functional teams of up to 12 people and grew qualified "
        "leads by 48% through clear planning, A/B testing and tight budgets."
    ),
    "education": [
        {"degree": "MBA, Marketing", "school": "University of Texas", "location": "Austin, TX",
         "start": "2016", "end": "2018", "details": "Graduated with distinction"},
        {"degree": "B.A. Communication", "school": "Texas State University", "location": "San Marcos, TX",
         "start": "2012", "end": "2016", "details": "GPA 3.8 / 4.0"},
    ],
    "experience": [
        {"role": "Digital Marketing Project Manager", "company": "Brightwave Media", "location": "Austin, TX",
         "start": "2021", "end": "Present",
         "details": "Run 20+ multi-channel campaigns a year with budgets up to $400k\n"
                    "Cut campaign launch time by 30% with a shared planning board\n"
                    "Report weekly KPIs to leadership using Looker dashboards"},
        {"role": "Marketing Coordinator", "company": "Northpeak Studio", "location": "Dallas, TX",
         "start": "2018", "end": "2021",
         "details": "Managed the content calendar for 4 brands\n"
                    "Grew newsletter subscribers from 8k to 31k"},
    ],
    "projects": [
        {"name": "Lead Scoring Dashboard", "link": "github.com/emily/leads", "tech": "SQL, Looker",
         "details": "Scored inbound leads so sales could focus on the top 20%"},
    ],
    "skills": ["Project Management", "SEO & SEM", "Google Analytics", "A/B Testing",
               "Content Strategy", "Jira", "Budgeting", "Team Leadership"],
    "languages": ["English", "Spanish", "French"],
    "certificates": [
        {"name": "PMP Certification", "issuer": "PMI", "year": "2022"},
        {"name": "Google Ads Search", "issuer": "Google", "year": "2021"},
    ],
    "achievements": "Marketing Team Lead of the Year 2023\nSpeaker at Austin Digital Summit 2022",
}
