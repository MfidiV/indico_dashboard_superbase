
# Changelog

All notable changes to this project will be documented in this file.

The project follows Semantic Versioning (MAJOR.MINOR.PATCH).
## [2.3.0] - 2026-12-02

### Added
- Added Coordinator as a third user role alongside Admin and Champion.
- Added Coordinator access to the Participants page.
- Added Coordinator access to assessment result review.
- Added Coordinator access to the Champions Dashboard across all institutions.
- Added Coordinator access to Champion institution assignment management.
- Added Coordinator permission to add and remove events.
- Added Coordinator permission to refresh and fully refresh Indico participant data.

### Changed
- Updated authentication role validation to support Coordinator accounts.
- Updated dashboard navigation to provide staff-level access to Coordinators.
- Preserved the Manage Champions radio-button submenu.
- Coordinators see Champion Assignments but not Champion Accounts.

### Security
- Restricted assessment approval and rejection decisions to Admin accounts.
- Restricted bulk Indico approval and rejection actions to Admin accounts.
- Restricted Champion password and MFA administration to Admin accounts.
- Preserved Champion event and institution restrictions.

## [2.2.0] - 2026-12-02

### Added
- Added structured audit logging with rotating flat-file storage outside the project directory.
- Added logging support for successful and failed authentication events.
- Added administrative Champion password reset audit logging.
- Added administrative Champion MFA reset audit logging.
- Added individual user account creation audit logging.


## [2.1.0] - 2026-12-02

### Added
- Added Manage Champions navigation submenu.
- Added Champion Assignments submenu for existing institution assignment functionality.
- Added Champion Accounts administration page.
- Added Champion temporary password reset functionality.
- Added Champion MFA reset functionality.

### Changed
- Renamed Manage Champions page to Champion Assignments.


## [2.0.0] - 2026-12-01

### Added
- Replaced PBKDF2 password hashing with scrypt.
- Mandatory TOTP MFA for Admin and Champion accounts.
- Authenticator QR-code enrollment and verification.
- Fernet encryption for stored TOTP secrets.
- TOTP replay protection and clock-drift tolerance.
- Account lockout after five failed attempts for five minutes.
- Forced password changes for temporary accounts.
- Thirty-minute idle session timeout.
- Password changes requiring the current password and TOTP.
- CLI bulk account creation and password reset.
- Optional MFA clearing during password reset.

### Security
- Atomic user database writes.
- Restrictive permissions on user database and MFA encryption key.
- MFA verification enforced before dashboard access.

### Compatibility
- Version 2 uses a new scrypt-based user record format.
- Existing Version 1 PBKDF2 user records are not migrated.

## [1.0.6] - 2026-11-26

### Changed
- Restricted Champion Dashboard to participants with complete registration status.
- Applied completed-registration filtering to Champion dashboard metrics, charts, tables and exports.
- Preserved full participant visibility for administrators.
## [1.0.5] - 2026-11-26

### Added
- Dedicated Manage Champions page for administrators.
- View existing Champion institution assignments per event.
- Assign multiple institutions to individual Champions.
- Update or remove event-specific Champion assignments.

### Changed
- Moved Champion assignment management out of the sidebar.
- Added Manage Champions to administrator navigation.
- Kept Champion Dashboard access and filtering separate from assignment management.
## [1.0.4] - 2026-11-25

### Added
- Added modular Champion Dashboard functionality.
- Added event-specific Champion institution assignments.
- Added Preferred designated location with University/Institute fallback.
- Restricted Champion access to assigned events and institutions.
- Added administrator interface for managing Champion assignments.
- Added full student registration data display and CSV export.

## [1.0.3] - 2026-11-25

### Added
- Added year-of-study assessment filtering.
- Automatically reject undergraduate students in their 1st and 2nd years.
- Automatically approve undergraduate students in their 3rd year and above.
- Treat completed studies as year 6.
- Send missing or unrecognised undergraduate study years for manual review.
- Persist assessment scores and review status in participant CSV files.

## [1.0.2] - 2026-11-23

### Added
- Separated login and logout functionality into login_page.py.
- Added role-based authentication and dashboard routing.
- Added a separate Champion Dashboard placeholder.
- Restricted the champion interface from accessing the admin dashboard.

## [1.0.1] - 2026-11-23

### Added
- Added Degree to assessment review tables.
- Added undergraduate student identification.
- Added an Under Review assessment category for undergraduate students who pass.
- Added persistent assessment scores and review status to participant records.

### Changed

- Postgraduate students who pass are approved.
- Students who fail are rejected regardless of degree.
- Undergraduate students who pass are excluded from automatic approval and rejection.
- Participant synchronisation preserves locally maintained assessment information.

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
