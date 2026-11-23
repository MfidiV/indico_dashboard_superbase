
# Changelog

All notable changes to this project will be documented in this file.

The project follows Semantic Versioning (MAJOR.MINOR.PATCH).

## [1.0.0] - 2026-11-23

### Added
- Streamlit-based Indico participant management dashboard.
- User authentication with administrator and user roles.
- Event registration and participant synchronisation from Indico.
- Participant listing, filtering and management.
- Bulk participant approval and rejection.
- Assessment results processing using Excel files.
- Automatic assessment evaluation using a fixed pass mark of 23.
- Participant matching using email addresses.
- Review categories for approval, rejection, already processed, unmatched and invalid results.
- Confirmation step before applying assessment decisions to Indico.
- Processing feedback and reporting of failed operations.
- CSV participant data export.
- Separate assessment processing page for administrators.

### Security
- Restricted assessment processing to administrators.
- Excluded environment files, user data and participant records from Git tracking.

### Notes
- Assessment decisions are reviewed before being applied to Indico.
- Participants not included in the assessment file are left unchanged.
- Indico may send notification emails when participant statuses are updated.
