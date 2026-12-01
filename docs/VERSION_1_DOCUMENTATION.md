# Indico Dashboard
## Version 1.0 – Project Completion and Technical Documentation

| Detail | Description |
|---|---|
| Project | CHPC Indico Dashboard |
| Version | 1.0 |
| Status | Complete |
| Technology | Python, Streamlit, Pandas, Indico API |
| Architecture | Modular application |

---

# 1. Project Overview

The Indico Dashboard is a web-based application developed to simplify the management of Coding Summer School (CSS) registrations and assessments.

The application integrates with the Indico API to retrieve registration information, maintain local participant records, process assessment results and provide role-based access to student information.

Version 1 establishes the core application architecture, participant management functionality, authentication system and Champion management capabilities.

The application supports two primary user roles:

- **Administrator:** Responsible for managing events, participants, assessments and Champion assignments.
- **Champion:** Responsible for accessing student information for their assigned institutions.

# 2. Project Structure

The application follows a modular structure, separating authentication, participant management and Champion functionality.

```text
indico_dashboard/
│
├── cssadmin_dashboard.py
├── CHANGELOG.md
├── requirements.txt
├── .env
│
├── authentication/
│   ├── __init__.py
│   ├── auth.py
│   ├── login_page.py
│   └── routing.py
│
├── participant_manager/
│   ├── __init__.py
│   ├── fetch_data.py
│   ├── indico_actions.py
│   ├── assessment_page.py
│   └── paths.py
│
├── champions/
│   ├── __init__.py
│   ├── access.py
│   ├── assignments.py
│   ├── dashboard.py
│   └── management.py
│
├── scripts/
│   └── manage_users.py
│
└── data/
    ├── .gitkeep
    ├── events.json
    ├── sync_status.json
    ├── champion_assignments.json
    └── event_<event_id>_form_<form_id>.csv
```

# 3. Application Modules

## 3.1 Main Application – `cssadmin_dashboard.py`

The main application entry point.

Responsibilities:

- Configure the Streamlit application.
- Authenticate users and apply role-based routing.
- Display navigation options based on user roles.
- Manage event selection.
- Load participant data.
- Render the relevant application pages.
- Provide administrative controls for event synchronisation.

## 3.2 Authentication – `authentication/`

Responsible for user identity and application access.

| File | Responsibility |
|---|---|
| `auth.py` | Authentication and user account handling |
| `login_page.py` | Login and logout interface |
| `routing.py` | Role-based application routing |

Supported roles:

- Admin
- Champion

## 3.3 Participant Management – `participant_manager/`

Responsible for communicating with Indico and managing participant registration information.

| File | Responsibility |
|---|---|
| `fetch_data.py` | Retrieve registrations and synchronise local CSV files |
| `indico_actions.py` | Perform registration actions, including bulk approval and rejection |
| `assessment_page.py` | Process assessment results |
| `paths.py` | Centralise application and data paths |

Implemented capabilities:

- Indico API integration.
- Event and registration form configuration.
- Participant data synchronisation.
- Incremental and full refresh.
- Local CSV storage.
- Preservation of locally maintained assessment information.
- Registration approval and rejection.
- Bulk participant actions.

## 3.4 Champion Management – `champions/`

Responsible for Champion-specific access, institution assignments and student information.

| File | Responsibility |
|---|---|
| `access.py` | Institution normalisation and student filtering |
| `assignments.py` | Store and retrieve event-specific Champion assignments |
| `dashboard.py` | Display assigned student information |
| `management.py` | Administrator interface for managing institution assignments |

Implemented capabilities:

- Assign multiple institutions to a Champion.
- Assign different institutions to the same Champion across different events.
- Restrict Champions to their assigned institutions.
- Display students according to their preferred designated location.
- Use University/Institute as the fallback when no preferred designated location is provided.
- Restrict Champion visibility to completed registrations.
- Export student information to CSV.

# 4. Role-Based Access Control

The application implements two primary roles.

## 4.1 Administrator

Administrators have access to:

- Participants
- Process assessment results
- Champions Dashboard
- Manage Champions

Administrative capabilities include:

- Add and remove events.
- Refresh participant data.
- Perform full data refreshes.
- Process assessments.
- Approve and reject registrations.
- Manage Champion institution assignments.
- View participant information across all institutions.

## 4.2 Champion

Champions have access to:

- Champions Dashboard

Champion capabilities include:

- View assigned institutions.
- View completed student registrations.
- Access relevant student contact information.
- Download student information for assigned institutions.

Champions cannot access administrative participant management or assessment processing pages.

# 5. Institution Assignment and Student Visibility

The Champion access system uses event-specific institution assignments.

A Champion can be assigned one or multiple institutions for an event.

The same Champion can have different institution assignments for different events.

## 5.1 Effective Institution Logic

The application determines which institution a student belongs to for Champion visibility using the following priority:

1. Preferred designated location.
2. University/Institute, when no preferred designated location is provided.

**Example:**

A student registered at University A selects University B as their preferred designated location.

- Champion assigned to University A will not see that student.
- Champion assigned to University B will see that student.

Institution matching includes the configured normalisation rules for:

- Sol Plaatjie University and Sol Plaatje University.
- CPUT and Cape Peninsula University of Technology.

# 6. Champion Dashboard Information

The Champion Dashboard focuses on information required for student coordination.

Information displayed includes:

- Student ID
- Student name
- Registration status
- Registration date
- Title
- Email address
- University/Institute
- Preferred designated location
- Degree
- Phone number
- Food requirements

The following internal assessment information is excluded from the Champion view:

- Years of Study
- Review Status
- Score

Only registrations with the status `complete` are displayed to Champions.

Administrators retain visibility of all registration statuses.

# 7. Data Storage

The application uses JSON and CSV files for local data persistence.

| File | Purpose |
|---|---|
| `events.json` | Stores configured Indico events and registration forms |
| `sync_status.json` | Stores event synchronisation information |
| `champion_assignments.json` | Stores event-specific Champion institution assignments |
| `event_<event_id>_form_<form_id>.csv` | Stores participant registration data and local assessment fields |

The application maintains local assessment information independently of Indico synchronisation.

The CSV files include registration information and locally maintained assessment fields such as Review Status and Score.

# 8. Application Data Flow

The main application follows this workflow:

1. User accesses the Streamlit application.
2. Authentication verifies the user.
3. Role-based routing determines available functionality.
4. The user selects an available event.
5. Participant data is loaded from the local CSV.
6. Administrators manage participants and assessments, or Champions access their assigned student information.
7. Administrators can synchronise updated registration information from Indico.

# 9. Version History

| Version | Completed functionality |
|---|---|
| v1.0.0 | Initial dashboard foundation |
| v1.0.2 | Shared authentication and role-based routing |
| v1.0.3 | Year-of-study assessment functionality |
| v1.0.4 | Modular Champion Dashboard and institution assignment functionality |
| v1.0.5 | Dedicated Champion management page |
| v1.0.6 | Completed-registration-only Champion view and additional student contact and dietary information |

# 10. Version 1 Completion

Version 1 establishes the foundation of the Indico Dashboard.

The application has moved beyond a basic participant listing interface into a modular registration management system with authentication, assessment processing and institution-based Champion access.

The main objectives of Version 1 were to:

- Integrate with Indico.
- Centralise participant registration management.
- Support assessment processing.
- Introduce role-based access.
- Implement institution-specific Champion visibility.
- Provide administrators with control over Champion assignments.
- Maintain a modular structure for future development.

**Version 1 is considered the baseline release for future development.**

# 11. Version 2 – Future Development

Version 2 will build on the existing architecture rather than replace the Version 1 foundation.

New functionality will be evaluated and introduced as separate features, with consideration for:

- Existing authentication and access controls.
- Existing Indico integration.
- Existing participant data structures.
- Existing assessment workflows.
- Existing Champion assignments.
- Data security and privacy.
- Maintainability and scalability.

New features will be documented and version-controlled independently.

---

**Project milestone: Indico Dashboard Version 1.0 – Complete**

**Next development phase: Indico Dashboard Version 2.0**