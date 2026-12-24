"""Starting data for the mock systems. Every person and record is fictional."""

HIRES = [
    # employee_id, name, job_code, title, department, level, manager, start, state, mode, type
    (
        "H-10482",
        "Jordan Lee",
        "FIN-RA2",
        "Revenue Accountant II",
        "Finance",
        "II",
        "Dana Brooks",
        "2027-03-01",
        "CA",
        "Hybrid",
        "Regular",
    ),
    (
        "H-10495",
        "Alex Chen",
        "ENG-SE2",
        "Software Engineer II",
        "Engineering",
        "II",
        "Luis Ortega",
        "2027-03-01",
        "WA",
        "Remote",
        "Regular",
    ),
    (
        "H-10501",
        "Casey Morgan",
        "OPS-X9",
        "Operations Specialist",
        "Operations",
        "I",
        "Robin Patel",
        "2027-03-01",
        "CA",
        "On site",
        "Regular",
    ),
]

# employee_id, entitlement, receipt_id, active_on. Jordan has no Ledger reports.
# Alex has no Development environment and no ticket.
ASSIGNMENTS = [
    ("H-10482", "Email", "IAM-901", "2027-03-01"),
    ("H-10482", "Learning portal", "IAM-902", "2027-03-01"),
    ("H-10482", "Close checklist", "IAM-903", "2027-03-01"),
    ("H-10495", "Email", "IAM-911", "2027-03-01"),
    ("H-10495", "Learning portal", "IAM-912", "2027-03-01"),
    ("H-10495", "Issue tracker", "IAM-913", "2027-03-01"),
    ("H-10495", "Documentation site", "IAM-914", "2027-03-01"),
    ("H-10501", "Email", "IAM-916", "2027-03-01"),
    ("H-10501", "Learning portal", "IAM-917", "2027-03-01"),
]

INVENTORY_IDS = {"H-10482": "INV-71", "H-10495": "INV-72", "H-10501": "INV-73"}

_EVERYONE = [
    ("Security awareness", "2027-03-12"),
    ("Data privacy", "2027-03-12"),
    ("Company and product overview", "2027-05-28"),
]
_CALIFORNIA = [("California harassment prevention", "2027-05-28")]

COURSES = {
    "H-10482": [
        ("Financial controls essentials", "2027-03-05"),
        ("Segregation of duties", "2027-03-05"),
        *_EVERYONE,
        *_CALIFORNIA,
    ],
    "H-10495": [("Secure coding", "2027-03-05"), ("Change management", "2027-03-05"), *_EVERYONE],
    "H-10501": [*_EVERYONE, *_CALIFORNIA],
}


def video_url(course: str) -> str:
    """Where the course video plays. The page address uses the course name in lower case with hyphens."""
    return "/#courses/" + "-".join(course.lower().split())


TICKETS = [
    (
        "IT-2041",
        "H-10482",
        "Set up day-one access for Jordan Lee (H-10482)",
        "Done",
        "Access set up for Jordan. Closing this ticket.",
    ),
]
