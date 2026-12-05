"""Stable policy error codes for audit records and user-facing explanations."""

ERROR_CODES = {
    "E015": "Repository ownership could not be verified; the submission is waiting for another check.",
    "E016": "Organization authorization is required; the project will not be published automatically.",
    "E017": "Repository ownership changed during verification.",
    "E018": "Repository owner identity does not match the submitting GitHub user ID.",
    "E019": "Submission is not authorized by the repository owner.",
    "E020": "Repository identity changed while correcting an existing submission.",
    "issue_body_invalid_or_too_large": "The issue body is missing or exceeds the supported size limit.",
    "issue_form_headings_missing_extra_or_reordered": "The submission form is incomplete or its fields are out of order.",
    "required_field_empty": "A required submission field is empty.",
    "repository_url_must_be_canonical_github_url": "Use the canonical https://github.com/owner/repository URL.",
    "repository_owner_identity_unavailable": "The repository owner could not be verified.",
    "project_name_invalid": "The project name does not meet the published format and length rules.",
    "description_invalid": "The description must be one plain English sentence of 20–200 characters.",
    "category_not_allowed": "Choose one category from the published AIP taxonomy.",
    "topic_count_or_duplicates": "Choose between one and five different approved topics.",
    "topic_list_contains_empty_value": "Remove empty entries from the topic list.",
    "topic_not_allowed": "One or more topics are not in the published AIP taxonomy.",
    "agreement_missing": "Accept the submission rules in the form.",
    "repository_url_mismatch": "The submitted URL does not match the repository returned by GitHub.",
    "repository_not_public": "Only public GitHub repositories can be listed.",
    "repository_empty": "The repository must contain project files.",
    "repository_age_not_over_14_days": "The repository must be strictly more than 14 days old.",
    "repository_created_in_future": "GitHub returned an invalid future repository creation date.",
    "timestamp_missing_timezone": "The submission or repository timestamp could not be verified in UTC.",
    "duplicate_catalog_repository": "This repository already has a project listing in the AIP catalog.",
    "active_submission_exists": "This repository already has another active AIP submission.",
    "user_submission_cooldown_168h": "One new project submission per GitHub account is allowed every rolling 168 hours.",
    "repository_facts_unavailable": "GitHub project details could not be verified; the submission will be checked again.",
    "issue_changed_before_remote_action": "The issue changed during review; it will be checked again before any action.",
}


def describe(code: str) -> str:
    return ERROR_CODES.get(code, code)
