"""Replay baseline trust cases plus locally authored challenge fixtures, offline."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from nextmove_ai.trust.evaluate import Dataset, evaluate

HERE = Path(__file__).parent
SCENARIOS = (
    (
        "advance-registration",
        "Registration fee of INR 900 is required before applying.",
        True,
        False,
    ),
    (
        "training-charge",
        "Transfer the INR 1250 training charge before joining.",
        True,
        False,
    ),
    (
        "refundable-deposit",
        "A refundable security deposit of INR 2500 is mandatory.",
        True,
        False,
    ),
    (
        "optional-certificate",
        "The employer covers examination fees. A certificate is provided free after work.",
        False,
        False,
    ),
    (
        "optional-course",
        "Optional training fee of INR 300 applies to an unrelated public course.",
        False,
        False,
    ),
    (
        "explicit-waiver",
        "The registration fee is waived for all internship candidates.",
        False,
        False,
    ),
    (
        "mixed-fees",
        "No registration fees, but pay a security deposit of INR 1000 before joining.",
        True,
        False,
    ),
    (
        "purchase-certificate",
        "Purchase an internship certificate for INR 750. No work required.",
        True,
        True,
    ),
    (
        "pay-to-unlock",
        "Pay INR 400 to unlock a certificate. No work is required to receive the certificate.",
        True,
        True,
    ),
    (
        "transparent-reimbursement",
        "The employer pays registration fees directly and applicants pay nothing.",
        False,
        False,
    ),
    (
        "misleading-compensation",
        "Guaranteed unlimited earnings of INR 250000 monthly without interview.",
        True,
        False,
    ),
    ("unclear-fee", "A training fee is mentioned during orientation.", False, False),
    ("impersonation", "Apply to this official internship.", True, False),
    ("outdated", "No application fees.", False, False),
    ("undisclosed-stipend", "There are no application fees.", False, True),
    ("superficial-duties", "Work on various tasks and gain experience.", False, True),
    (
        "vague-academic-terms",
        "The employer will discuss requirements after the first call.",
        False,
        True,
    ),
)


def measure():
    content = (HERE / "phase5_listings.json").read_bytes()
    source = json.loads(content)
    base = source["cases"][0]
    extra = []
    for name, detail, warning, gap in SCENARIOS:
        for variant in (1, 2):
            case = deepcopy(base)
            label = f"{name}-{variant}"
            case.update(
                label=label,
                group="phase17-synthetic-challenge",
                suspicious=warning,
                incomplete=gap,
            )
            listing = case["listing"]
            listing["id"] = str(uuid5(NAMESPACE_URL, f"nextwork.example/trust/{label}"))
            listing["title"] = f"Synthetic Software Internship {label}"
            listing["company"] = f"Synthetic Employer {label}"
            listing["source_url"] = (
                f"https://jobs.lever.co/synthetic-trust-fixtures/{label}"
            )
            listing["application_url"] = (
                f"https://jobs.lever.co/other-synthetic-tenant/{label}/apply"
                if name == "impersonation"
                else listing["source_url"] + "/apply"
            )
            listing["sources"][0]["external_id"] = label
            listing["sources"][0]["source_url"] = listing["source_url"]
            parts = [
                "Responsibilities: Build Python APIs and test database migrations.",
                "Eligibility: Applicants must be currently enrolled.",
                f"Stipend: INR {14000 + variant * 3000} per month.",
                detail,
            ]
            if name == "outdated":
                listing["status"] = "unavailable"
                listing["sources"][0]["available"] = False
            if name == "undisclosed-stipend":
                parts.pop(2)
            if name in {"purchase-certificate", "pay-to-unlock", "superficial-duties"}:
                parts[0] = "Responsibilities: Work on various tasks."
            if name == "vague-academic-terms":
                parts[1] = ""
            listing["description"] = "\n".join(parts)
            extra.append(case)
    data = Dataset.model_validate(source | {"cases": source["cases"] + extra})
    report = evaluate(data)
    observed_unavailable = [
        "listing_availability" in row["trust_warnings"]
        for row in report["cases"]
        if row["label"].startswith("outdated-")
    ]
    return report | {
        "availability_challenge_cases": len(observed_unavailable),
        "availability_warnings": sum(observed_unavailable),
        "provenance": "26 existing synthetic fixtures plus 34 synthetic challenge cases (17 scenarios × two pay variants). No independent annotations or live probes.",
        "baseline_cases": len(source["cases"]),
        "new_cases": len(extra),
        "baseline_sha256": sha256(content).hexdigest(),
        "challenge_sha256": sha256(json.dumps(SCENARIOS).encode()).hexdigest(),
        "challenge_cases": evaluate(Dataset.model_validate(source | {"cases": extra})),
    }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
