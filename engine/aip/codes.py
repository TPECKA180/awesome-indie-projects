"""Stable policy error codes for audit records and user-facing explanations."""

ERROR_CODES = {
    "E015": "Repository ownership could not be verified; the submission is waiting for another check.",
    "E016": "Organization authorization is required; the project will not be published automatically.",
    "E017": "Repository ownership changed during verification.",
    "E018": "Repository owner identity does not match the submitting GitHub user ID.",
    "E019": "Submission is not authorized by the repository owner.",
    "E020": "Repository identity changed while correcting an existing submission.",
}


def describe(code: str) -> str:
    return ERROR_CODES.get(code, code)
