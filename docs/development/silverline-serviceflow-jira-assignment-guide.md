# Silverline ServiceFlow — Jira Task Assignment Guide

| Document item | Details |
|---|---|
| Project | Silverline ServiceFlow: Integrated Repair, Field Service and Parts Accountability Management System |
| Module | CS304.3 – Advanced Database Management Systems |
| Project management | Jira Kanban |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, shadcn/ui |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2.x |
| Database | PostgreSQL 17 |
| Database environment | Docker Compose |
| Migrations | Alembic |
| Team size | Six members |
| User roles | Owner / Manager, Technician, Front Desk Staff |
| Document status | Proposed task baseline – review with the team before creating Jira issues |

---

## 1. Purpose of this guide

This document defines how the six-member team should divide, assign, track and complete the work for Silverline ServiceFlow using Jira Kanban. It provides a practical Jira backlog structure, clear ownership, task descriptions, subtasks, acceptance criteria and dependencies.

The intention is to let team members work in parallel without creating incompatible database changes, API contracts or frontend interfaces. Every feature should move through design, implementation, review, testing and integration before it is considered complete.

This guide deliberately does **not** assign calendar weeks or dates. The team leader should add due dates in Jira after confirming the actual project schedule and workload.

## 2. Confirmed project scope and operating model

Silverline ServiceFlow is an **internal staff-only service management system**. It is used by Silverline employees to record and track services requested by customers. Customers do not log in, create accounts or use a customer portal.

Front Desk Staff and other authorized employees record customer contact details as part of the service intake process. The `customer` entity remains in the database so the business can link service requests, devices and service history to the same customer over time. This is internal record keeping, not a customer self-registration feature.

### 2.1 Three application roles

| Role | Main responsibilities |
|---|---|
| **Owner / Manager** | View operational information, manage staff access, review service work, assign technicians, approve parts requests, oversee stock, view payments and reports. |
| **Technician** | View assigned work, record diagnosis and work performed, update permitted job statuses, request parts, record consumption and submit returns. Mobile repair and DTV/4G field technicians use the same role; skills and assignments distinguish their work. |
| **Front Desk Staff** | Record customer and device/contact information during service intake, create service requests, coordinate job information and record service payments where authorized. |

A Parts Controller is **not** a separate user role. Parts-related permissions belong to the Manager and Technician roles, with any receiving or recording duties assigned to an authorized employee according to the workflow agreed with Silverline.

### 2.2 Main business workflow

```mermaid
flowchart TD
    A[Customer contacts or visits Silverline] --> B[Front Desk records customer and service details]
    B --> C[Create Service Request]
    C --> D[Manager reviews request and creates or manages Job Card]
    D --> E[Manager assigns suitable Technician]
    E --> F[Technician reviews assigned work]
    F --> G[Diagnosis / Visit / Work Progress]
    G --> H{Are parts required?}
    H -- No --> K[Complete service work]
    H -- Yes --> I[Technician submits Parts Request]
    I --> J[Manager reviews and approves or rejects]
    J --> L[Authorized issue of parts to technician]
    L --> M[Technician records consumption and/or return]
    M --> N[Reconcile outstanding custody]
    N --> K
    K --> O[Record completion, outcome and relevant warranty]
    O --> P[Record service payment]
    P --> Q[Close job and retain service history]
```

The exact order of payment, customer approval, device handover and job closure must be confirmed with the owner. The workflow above is the recommended implementation baseline, not a claim that every operational detail has already been confirmed.

### 2.3 Scope boundaries

**Included:** internal staff authentication, customer/contact records, device records where relevant, service requests, job cards, diagnosis, status history, technician assignment, field appointments, parts accountability, warranty records, service payment records, reports, audit history and advanced PostgreSQL implementation.

**Not included:** customer login or self-registration, a customer self-service portal/mobile app, replacement of the full retail POS/accounting/payroll system, payment-gateway integration, supplier-platform integration, live GPS tracking, route optimization, AI-based diagnosis or automated technician assignment.

---

## 3. Team structure and ownership

Use one accountable owner for each Jira story. Other members may contribute or review, but the assignee is responsible for moving the story to completion and communicating blockers.

| Member             | Jira responsibility / role                   | Main ownership                                                                                                                                          |
| ------------------ | -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **M1 – Team Lead** | Team Lead, Database and Integration Lead     | Project standards, shared database baseline, Docker PostgreSQL, Alembic coordination, advanced database features, integration and delivery coordination |
| **M2 Gayathri**    | Frontend Developer                           | Next.js application, shared UI components, role-based dashboards, forms, tables and frontend/API integration                                            |
| **M3 Wishwa**      | Backend and Security Developer               | FastAPI foundation, authentication, authorization, common API standards, user/role APIs and shared backend infrastructure                               |
| **M4 Thilina**<br> | Service Management Developer                 | Internal service intake, customer/contact records, device records, service requests, job cards, diagnosis and job status lifecycle                      |
| **M5 Himashi**     | Technician and Scheduling Developer          | Technician profiles, skills, availability, assignments, appointments, visit outcomes, warranty and payment records                                      |
| **M6 Gagani**<br>  | Inventory and Parts Accountability Developer | Parts catalogue, stock locations, stock balances, parts requests, approvals, issues, consumption, returns and reconciliation                            |

### 3.1 Shared responsibilities

- M1 owns the **coordination** of the database baseline, but every backend developer must understand and use the approved schema.
- M2 owns shared frontend conventions and UI integration, but domain developers must provide clear field requirements and API contracts.
- M3 owns shared authentication and authorization infrastructure. Each domain developer remains responsible for enforcing authorization on their own endpoints by using the shared security dependencies.
- M4, M5 and M6 own their business modules and their module-level tests.
- Every developer writes tests for the features they implement and participates in integration testing.
- M1 coordinates integration and reviews cross-module database changes; M1 is not the only person responsible for testing the system.

---

## 4. Jira project and board setup

### 4.1 Recommended issue hierarchy

Use the following hierarchy in Jira:

```text
EPIC — a major system capability
  └── STORY — a user-visible or independently testable piece of functionality
        └── SUB-TASK — a specific implementation activity

BUG — a defect found during development or testing
SPIKE / TASK — research, technical setup, documentation or investigation
```

Use a **Story** when the work delivers a capability that can be demonstrated and accepted. Use **Sub-tasks** for implementation steps that belong to one story. Use a **Task** for infrastructure, documentation or technical work that is not naturally a user story. Use a **Bug** for incorrect existing behaviour.

### 4.2 Recommended Kanban columns

| Column | Meaning | Entry / exit guidance |
|---|---|---|
| **Backlog** | Ideas and work not yet ready to start | Refine the description, owner and dependencies before moving it to To Do. |
| **To Do** | Defined and ready for development | Has an assignee, acceptance criteria, dependencies and an agreed priority. |
| **In Progress** | Currently being implemented | The assignee is actively working on it and keeps Jira updated. |
| **Code Review** | Implementation is ready for peer review | Pull request is open, linked to the Jira issue and includes test evidence. |
| **Testing** | Review has passed and the feature is being verified | Acceptance criteria and relevant tests are being checked in an integrated environment. |
| **Done** | Accepted and integrated | All Definition of Done requirements are met; code is merged to the agreed integration branch. |

If the team's Jira configuration uses slightly different status names, map the same meanings to the available workflow statuses.

### 4.3 Labels and components

Suggested Jira components:

- `frontend`
- `backend`
- `database`
- `authentication`
- `service-management`
- `technician-scheduling`
- `inventory`
- `payments-warranty`
- `reporting`
- `testing`
- `documentation`
- `infrastructure`

Suggested labels:

- `needs-schema-review`
- `api-contract`
- `db-migration`
- `transaction-critical`
- `security`
- `integration`
- `adbms-evidence`
- `stakeholder-confirmation`

Use components for the part of the system affected and labels for additional context. Do not create a new label for every ticket.

### 4.4 Priority guidance

| Priority | Use when |
|---|---|
| **Highest** | Blocks the team or risks data integrity/security; must be resolved before dependent work proceeds. |
| **High** | Required for a core workflow or a major milestone. |
| **Medium** | Important supporting feature, but does not block the main workflow. |
| **Low** | UI polish, optional convenience or improvement that can follow core functionality. |

### 4.5 Issue title format

Use clear action-oriented titles. Examples:

- `[DB] Configure PostgreSQL Docker environment`
- `[AUTH] Implement staff login endpoint`
- `[SERVICE] Create internal service request`
- `[TECH] Implement technician-job assignment`
- `[PARTS] Approve a parts request`
- `[UI] Build technician assigned-jobs view`

Avoid vague titles such as `Work on backend`, `Database stuff` or `Finish frontend`.

---

## 5. Rules for writing and assigning Jira issues

Every Story or Task should contain:

1. **Summary:** one clear outcome.
2. **Description:** what needs to be built and why it is needed.
3. **Scope:** what is included and any important exclusions.
4. **Acceptance criteria:** observable conditions that must be satisfied before completion.
5. **Assignee:** one accountable member.
6. **Component and priority:** where the work belongs and how important it is.
7. **Dependencies:** issues that must be completed first, if any.
8. **Test evidence:** relevant unit, API, UI or database test results.

### 5.1 Story description template

Copy this template into Jira when creating a Story:

```text
Summary:
[Clear action and outcome]

Description:
As a [system role or developer], I need [capability] so that [business value].

Scope:
- [Included behaviour]
- [Included behaviour]
- [Important exclusion or boundary]

Acceptance Criteria:
- Given [context], when [action], then [expected result].
- Given [context], when [action], then [expected result].
- Invalid or unauthorized operations are handled safely.
- Relevant tests are added and pass.

Dependencies:
- [Jira issue key or None]

Implementation notes:
- [API, table, screen, transaction or design notes]

Test evidence:
- [What must be demonstrated or attached]
```

### 5.2 How to link dependencies in Jira

Use Jira issue links rather than relying only on text comments:

- **blocks / is blocked by:** use when one issue cannot reasonably begin or finish until another is complete.
- **relates to:** use when two issues are connected but can proceed independently.
- **duplicates:** use when two tickets describe the same work.

Do not make the frontend wait for every backend endpoint to be finished. M2 can build the agreed UI using mock data while the API is being implemented, then connect the real endpoint when its contract is stable.

---

# 6. Jira backlog — epics and assignments

Create the following epics. Jira will generate its own issue keys; the short codes below are reference IDs for this guide only.

| Reference | Epic name | Primary owner | Supporting members |
|---|---|---|---|
| EP-01 | Project Foundation and Engineering Standards | M1 | M2, M3 |
| EP-02 | Staff Authentication and Authorization | M3 | M1, M2 |
| EP-03 | Frontend Application and Role-Based Interfaces | M2 | M3, M4, M5, M6 |
| EP-04 | Internal Service Intake and Job Management | M4 | M2, M3, M1 |
| EP-05 | Technician Management and Field Scheduling | M5 | M2, M3, M1 |
| EP-06 | Parts and Inventory Accountability | M6 | M1, M2, M3, M5 |
| EP-07 | Payments, Warranty and Service History | M5 | M2, M3, M4 |
| EP-08 | Advanced PostgreSQL Features and Data Integrity | M1 | M3, M4, M5, M6 |
| EP-09 | Reporting, Integration, Testing and Delivery | M1 (coordination) | All members |

The epics represent ownership areas, not isolated silos. A feature can require work from more than one member. Create separate frontend and backend stories where that makes ownership clearer, and link them as related or dependent issues.

---

# 7. Member 1 — Team Lead, Database and Integration Lead

**Primary ownership:** shared engineering foundation, database design implementation, advanced PostgreSQL requirements, cross-module integration and delivery coordination.

M1 should not implement every backend feature personally. The responsibility is to establish shared standards, own the database baseline and ensure the modules developed by M3–M6 integrate correctly.

## Epic EP-01 — Project Foundation and Engineering Standards

### M1-01 — Create the GitHub repository and collaboration workflow

**Description:** Create the central repository for the monorepo and define how all six members will collaborate. The repository must contain the agreed frontend, backend, database, documentation and infrastructure folders. Establish branch protections and pull-request rules so unreviewed code is not me.rged into the stable branch

**Sub-tasks:**
- Create the GitHub repository and add all team members.
- Create `main` and `develop` branches.
- Agree on feature branch naming, such as `feature/customer-intake` or `feature/parts-approval`.
- Add a pull-request template and issue reference convention.
- Protect `main` and require review before merging.
- Add a starter README describing the project and local setup.

**Acceptance criteria:**
- All six members can access the repository.
- The agreed monorepo structure exists.
- `main` is protected from direct pushes.
- Pull requests must reference the related Jira issue.
- The team can create a feature branch and merge an approved test pull request into `develop`.

**Dependencies:** None. This is an initial foundation task.

### M1-02 — Establish coding, naming and review standards

**Description:** Document shared conventions so that code from different members follows the same structure. Include Python, TypeScript, API, database and Git practices. Keep the standards practical and small enough for everyone to follow.

**Sub-tasks:**
- Define Python formatting, type-hinting and import conventions.
- Define TypeScript, React component and file naming conventions.
- Confirm API route versioning and JSON naming conventions.
- Confirm PostgreSQL table, column, constraint and index naming conventions.
- Define pull-request review and test expectations.
- Add the agreed standards to `docs/` and link them from the README.

**Acceptance criteria:**
- A team coding-standard document exists.
- All members review and agree to the conventions.
- New files and pull requests follow the agreed standards.

**Dependencies:** M1-01.

### M1-03 — Configure PostgreSQL with Docker Compose

**Description:** Provide a reproducible PostgreSQL development database using Docker Compose. Developers should be able to start the database without manually installing different PostgreSQL versions. Configure a persistent named volume and keep credentials outside source control.

**Sub-tasks:**
- Add a Docker Compose service using the agreed PostgreSQL version (PostgreSQL 17 in the current design baseline).
- Configure database name, application username and password through environment variables.
- Add `.env.example` with placeholder values only.
- Configure a named volume for persistent data.
- Add a health check and document start, stop and log commands.
- Confirm the database is reachable from a local FastAPI process.

**Acceptance criteria:**
- `docker compose up -d` starts PostgreSQL successfully.
- The database reports healthy and accepts a local connection.
- `docker compose down` does not delete the named database volume.
- Actual secrets are not committed to GitHub.
- Setup instructions work on another team member's computer.

**Dependencies:** M1-01.

### M1-04 — Finalize the shared relational schema baseline

**Description:** Convert the approved ER model into a consistent relational schema that all backend developers will follow. Resolve naming, data types, nullability, key relationships and any open decisions before multiple developers create conflicting models or migrations.

**Sub-tasks:**
- Review all entities and relationships with M3, M4, M5 and M6.
- Confirm table and column names, including use of `app_user` in PostgreSQL.
- Confirm UUID generation and timestamp conventions.
- Confirm nullable relationships, unique constraints and quantity precision.
- Confirm how customer/contact details are recorded internally during service intake.
- Confirm the role model: Manager, Technician and Front Desk Staff only.
- Record unresolved stakeholder questions rather than silently guessing.
- Publish the approved schema and data dictionary.

**Acceptance criteria:**
- All module developers have reviewed the schema.
- Every table has a defined primary key and required foreign keys.
- Entity names and column types are consistent with the database design document.
- The three application roles are documented.
- Open business decisions are clearly marked for stakeholder confirmation.

**Dependencies:** M1-02. Related to EP-04, EP-05, EP-06 and EP-07 design tasks.

### M1-05 — Establish database migration and seeding conventions

**Description:** Define how schema changes are created, reviewed and applied using Alembic. Since multiple developers will work on different modules, migrations must be coordinated to avoid multiple conflicting migration heads or undocumented manual database changes.

**Sub-tasks:**
- Define where Alembic configuration and migration files live.
- Agree that schema changes are delivered through reviewed migrations.
- Define how developers coordinate migration creation and merge order.
- Create initial baseline migration after the schema is approved.
- Create seed data for the three standard roles and safe development reference data.
- Document database reset and migration commands.

**Acceptance criteria:**
- A clean database can be created from the migration history.
- Migrations apply successfully in a new environment.
- Standard roles can be seeded without duplicates.
- No developer needs to manually create production schema objects outside version control.

**Dependencies:** M1-03 and M1-04; M3-01 backend foundation.

## Epic EP-08 — Advanced PostgreSQL Features and Data Integrity

### M1-06 — Implement database integrity constraints and indexes

**Description:** Implement database-level protections for relationships and frequently searched fields. Application validation improves usability, but the database must still reject invalid data if a request bypasses the frontend or an application bug occurs.

**Sub-tasks:**
- Add primary-key, foreign-key, unique and not-null constraints.
- Add check constraints for valid date ranges, non-negative quantities and valid numeric values where suitable.
- Add indexes for job number, status, customer/device references, technician schedules and stock movements based on actual query patterns.
- Review nullable foreign keys and deletion behaviour.
- Document why each important index or constraint exists.

**Acceptance criteria:**
- Invalid references are rejected by PostgreSQL.
- Negative quantities and invalid date ranges are rejected where prohibited.
- Unique business identifiers cannot be duplicated.
- Indexes are created through migrations and are documented.
- Integrity tests demonstrate the expected failures.

**Dependencies:** M1-04 and M1-05. Coordinate with M4, M5 and M6 before locking their table definitions.

### M1-07 — Implement job status history and audit logging

**Description:** Ensure important operational changes can be traced. Job status history records status transitions. Audit logs record selected sensitive actions such as approvals, stock operations, payment changes and administrative actions. Avoid storing passwords, tokens or other secrets in audit data.

**Sub-tasks:**
- Confirm which events require a `job_status_history` record.
- Implement a controlled status-transition operation or trigger.
- Define audit event names and the user responsible for each action.
- Implement audit insertion for agreed critical events.
- Capture appropriate before/after values using JSONB where suitable.
- Define retention and access rules for audit records.

**Acceptance criteria:**
- Every accepted job status transition produces a timestamped history record.
- The actor responsible for the transition is recorded.
- Agreed critical operations generate audit records.
- Audit records cannot be casually edited through ordinary application features.
- Secrets are excluded from audit payloads.

**Dependencies:** M1-04, M1-05 and the job workflow from M4. Parts/payment audit events depend on M6/M5 operations.

### M1-08 — Implement controlled database functions or procedures for critical operations

**Description:** Use PostgreSQL functions or procedures where database-side enforcement adds value and demonstrates advanced database management. Select operations that must be atomic, such as a parts issue or stock reconciliation. Coordinate with the owning backend developer so the same rule is not implemented inconsistently in several places.

**Sub-tasks:**
- Agree with M6 which inventory operation(s) will use a database function/procedure.
- Define parameters, result codes and expected failure behaviour.
- Implement transaction-safe database logic.
- Call the database operation through the FastAPI service layer.
- Document the division of responsibility between FastAPI validation and PostgreSQL enforcement.
- Add positive and negative SQL tests.

**Acceptance criteria:**
- The selected operation executes atomically.
- Invalid quantities or invalid state transitions are rejected.
- A failure rolls back all related changes.
- The FastAPI layer handles database errors and returns safe API responses.
- SQL test evidence is available for the ADBMS demonstration.

**Dependencies:** M1-04, M1-05 and the relevant M6 workflow design. Do not duplicate a stored-procedure operation with a second conflicting stock-update path.

### M1-09 — Implement reporting views and materialized views

**Description:** Provide reusable database views for operational reporting. Use a normal view for information that must remain current. Use a materialized view only for a report where refresh timing and stored-result trade-offs are acceptable.

**Sub-tasks:**
- Define required operational reports with M2, M3, M4, M5 and M6.
- Create a view for open and overdue jobs if supported by agreed job dates/statuses.
- Create a view for technician workload.
- Create a view for parts balances by stock location.
- Create an appropriate service-performance or payment summary.
- Decide whether any expensive summary should be materialized and define its refresh process.

**Acceptance criteria:**
- Each view has a documented purpose and tested query.
- Report results can be reconciled against source records.
- Materialized views have a documented refresh strategy.
- Role-appropriate backend endpoints can retrieve permitted report data.

**Dependencies:** M4, M5 and M6 core data structures. Coordinate with M3 for reporting endpoints and M2 for dashboard needs.

### M1-10 — Test transaction isolation, locking and concurrent stock operations

**Description:** Demonstrate that simultaneous users cannot issue the same available stock or cause negative balances. Use suitable transaction isolation and row-level locking for shared inventory records. The exact implementation must be agreed with M6.

**Sub-tasks:**
- Identify concurrent operations that could conflict.
- Design a reproducible two-session or automated concurrency test.
- Implement the agreed locking/transaction strategy with M6.
- Test simultaneous issues against limited stock.
- Test simultaneous consumption/return updates against the same issue line.
- Record the results and explain the consistency guarantees.

**Acceptance criteria:**
- Concurrent issues cannot reduce stock below zero.
- Consumption and returns cannot exceed the outstanding issued quantity.
- Conflicting operations are safely serialized, rejected or retried according to the chosen strategy.
- Test evidence and explanation of the concurrency approach are documented.

**Dependencies:** M6 inventory transaction implementation and M1-06.

### M1-11 — Configure and test database backup and restoration

**Description:** Define a practical development/project backup process and demonstrate that a database backup can be restored into a separate test environment. A backup is not considered verified until restoration has been tested.

**Sub-tasks:**
- Choose an appropriate PostgreSQL backup method for the project environment.
- Document backup and restore commands.
- Create a backup of test data.
- Restore it into a separate database/container environment.
- Verify selected records and relationships after restoration.
- Document limitations and safe handling of backup files.

**Acceptance criteria:**
- A backup can be created successfully.
- The backup can be restored into a clean test environment.
- Selected records and relationships match the source.
- The process is documented and can be repeated by another member.

**Dependencies:** M1-03 and a working integrated database.

## Epic EP-09 — Integration, Testing and Delivery (coordination)

### M1-12 — Coordinate cross-module integration

**Description:** Coordinate the integration of frontend, backend and database modules. Confirm that the agreed API contracts, migrations, authentication dependencies and business workflows work together. Module owners still fix and test their own code; M1 manages integration readiness and blockers.

**Sub-tasks:**
- Maintain an integration checklist and identify module dependencies.
- Review API contract changes before they affect other modules.
- Coordinate migration merge order and resolve migration conflicts.
- Ensure each feature has a linked pull request and test evidence.
- Run integrated workflows with the relevant members.
- Track integration defects as Jira Bugs and assign them to the owning member.

**Acceptance criteria:**
- Core workflows operate across Next.js, FastAPI and PostgreSQL.
- No unresolved migration conflicts remain.
- Critical defects have owners and Jira issues.
- Integration evidence is attached or linked in Jira.

**Dependencies:** All core module stories.

### M1-13 — Coordinate final technical documentation and demonstration

**Description:** Ensure the team can explain and demonstrate the architecture, database design, business workflows and advanced database features. Gather the evidence produced by each module owner rather than writing undocumented claims on their behalf.

**Sub-tasks:**
- Collect final architecture and database diagrams.
- Collect API and setup documentation.
- Collect test evidence from each member.
- Prepare the demonstration workflow and test accounts.
- Ensure synthetic test records are labelled as synthetic.
- Record known limitations and stakeholder decisions still outstanding.

**Acceptance criteria:**
- A new developer can follow the setup documentation.
- Required diagrams and technical documents are available.
- The demonstration covers the main business workflows and ADBMS features.
- Results shown in the presentation are supported by the running system or test evidence.

**Dependencies:** Core implementation, testing and deployment tasks.

---

# 8. Member 2 — Frontend Developer

**Primary ownership:** all Next.js user interfaces and frontend behaviour. M2 should build a consistent application shell and role-specific views. The frontend is for staff only; do not build customer login, customer self-registration or a public customer portal.

## Epic EP-03 — Frontend Application and Role-Based Interfaces

### M2-01 — Initialize the Next.js frontend application

**Description:** Create the frontend application using Next.js App Router, React and TypeScript. Configure the agreed styling and component libraries, project aliases, linting and environment variables. Keep frontend code separate from the FastAPI backend.

**Sub-tasks:**
- Create the Next.js application with TypeScript and App Router.
- Configure Tailwind CSS and the agreed shadcn/ui components.
- Create the agreed folders for routes, components, features, services, hooks and types.
- Configure frontend environment variables for the API base URL.
- Add a basic application shell and error/loading conventions.
- Document how to install and run the frontend locally.

**Acceptance criteria:**
- The frontend starts locally using the documented command.
- A shared layout renders without errors.
- TypeScript and lint checks pass.
- API base URL is configurable through environment variables.
- No database credentials are included in frontend configuration.

**Dependencies:** M1-01 and M1-02.

### M2-02 — Build the shared application layout and navigation

**Description:** Create the common authenticated layout used by all staff roles. It should include navigation, page title area, user menu and responsive behaviour. Menu items must be role-aware, but backend authorization remains the actual security control.

**Sub-tasks:**
- Build the sidebar/top navigation and shared page layout.
- Build reusable buttons, form fields, tables, dialogs and status indicators.
- Add loading, empty, error and success states.
- Add user identity and logout controls.
- Make the layout responsive for desktop and smaller screens.

**Acceptance criteria:**
- Shared layout is reused across protected pages.
- Navigation is readable and works on supported screen sizes.
- Reusable components follow the agreed visual style.
- Empty, loading and error states are available for data-driven pages.

**Dependencies:** M2-01. Authentication integration depends on M3-03 and M3-04.

### M2-03 — Implement the staff login interface and session handling

**Description:** Build the login page and frontend handling for the staff authentication flow. It must communicate with FastAPI and handle successful login, invalid credentials, expired sessions and logout. It must not support customer login.

**Sub-tasks:**
- Build the staff login form.
- Connect the form to the agreed login API contract.
- Handle authentication success and error messages.
- Implement the agreed secure token/session handling approach.
- Protect authenticated routes and handle logout.
- Add a safe expired-session experience.

**Acceptance criteria:**
- Valid staff credentials allow access to the application.
- Invalid credentials show a safe error message.
- Unauthenticated users cannot access protected pages.
- Logout clears the active session according to the agreed approach.
- No customer account or customer login option appears.

**Dependencies:** M2-01 and M3-03/M3-04. Agree token handling with M3 before implementation.

### M2-04 — Build role-based dashboards

**Description:** Build the Manager, Technician and Front Desk dashboards using role-appropriate information. Use real API data when available and agreed mock data during parallel frontend development.

**Sub-tasks:**
- Create the Manager dashboard with pending jobs, work allocation, parts approvals and service summaries.
- Create the Technician dashboard with assigned jobs, appointments and outstanding parts custody.
- Create the Front Desk dashboard with service intake shortcuts and request/job lookup.
- Add role-aware navigation and dashboard cards.
- Define empty, loading and error states.

**Acceptance criteria:**
- Each of the three roles sees the correct dashboard.
- Dashboard data is loaded through documented backend APIs.
- No role sees navigation for operations it is not allowed to perform.
- Dashboard values can be traced to source records or documented API fields.

**Dependencies:** M2-02 and the relevant endpoints from M3–M6. Can begin with mock data.

### M2-05 — Build internal customer and device information screens

**Description:** Build staff-only screens for finding and recording customer/contact details and device information as part of service intake. These screens are internal operational records, not a customer registration portal.

**Sub-tasks:**
- Build customer search and customer detail views.
- Build the customer/contact details section inside the service intake form.
- Build device lookup and device detail sections where applicable.
- Support selecting an existing customer and recording a new customer record during an internal service intake.
- Display linked service history where the API provides it.

**Acceptance criteria:**
- Only authenticated staff can use these screens.
- Staff can find an existing customer using the agreed search fields.
- Staff can record customer/contact details as part of service intake.
- A customer is not required to create an account or access the system.
- Device information can be captured where relevant and can be absent for service types that do not use a device record.

**Dependencies:** M2-02 and M4 customer/device API contracts.

### M2-06 — Build service request and job management screens

**Description:** Build the user interfaces for recording service requests, viewing job cards and tracking service progress. The front desk records the request; authorized staff can view and coordinate job information; technicians see their assigned work through the technician interface.

**Sub-tasks:**
- Build service request intake form.
- Build request list with search and filters.
- Build service request detail view.
- Build job card list and job details.
- Display estimate, diagnosis, notes and current status fields supported by the API.
- Display job status history as a timeline.
- Add role-appropriate actions for permitted status updates.

**Acceptance criteria:**
- Staff can submit a valid service request through the form.
- Request and job details display the data returned by FastAPI.
- Status history is displayed in chronological order.
- Actions not permitted for the current role are hidden or disabled, and the backend still enforces authorization.
- Validation errors from the API are shown clearly.

**Dependencies:** M2-02 and M4 API contracts; technician views also depend on M5 endpoints.

### M2-07 — Build technician assignment and appointment screens

**Description:** Build the Manager interface for assigning technicians and scheduling field visits, plus the Technician interface for viewing assignments and appointment details.

**Sub-tasks:**
- Build technician list and profile summary views.
- Build technician availability and skill views.
- Build job assignment form.
- Build appointment scheduling form and appointment list.
- Build technician assigned-work list.
- Display scheduling conflicts returned by the backend.

**Acceptance criteria:**
- Manager can view available technician information returned by the API.
- Manager can submit an assignment and appointment request.
- Scheduling conflicts are clearly displayed.
- Technician can see only authorized/assigned work according to the API response.
- No automatic assignment or GPS tracking is implied.

**Dependencies:** M2-02 and M5 API contracts.

### M2-08 — Build parts request, approval and custody screens

**Description:** Build the frontend for the parts accountability workflow. Technicians need to submit requests and record consumption/returns. Managers need to review requests, approve or reject quantities, arrange issue operations and review outstanding custody.

**Sub-tasks:**
- Build parts catalogue and stock-by-location views.
- Build technician parts request form with multiple request lines.
- Build Manager approval/rejection screen.
- Build parts issue details view.
- Build consumption recording form.
- Build return form including item condition.
- Build technician custody/reconciliation view.
- Display stock movement history.

**Acceptance criteria:**
- Technician can submit a parts request against an eligible job.
- Manager can review and process requests according to permissions.
- Issued, consumed, returned and outstanding quantities are clearly distinguished.
- The UI does not allow users to bypass server-side quantity checks.
- Stock movement history is visible to authorized staff.

**Dependencies:** M2-02 and M6 API contracts; manager authorization depends on M3.

### M2-09 — Build payment, warranty and service-history screens

**Description:** Build staff interfaces for viewing and recording service-related payments and warranty information. This is not a full accounting system or payment gateway integration.

**Sub-tasks:**
- Build payment entry form and payment history.
- Build payment status and balance display based on backend data.
- Build warranty creation and detail views.
- Build service history view linked to the customer, device and service job where applicable.

**Acceptance criteria:**
- Authorized staff can record a service payment through the API.
- Payment history displays amounts, method, status and recorded time.
- Warranty records display the agreed coverage information.
- Historical service records can be found without creating a customer login.
- The interface does not imply online payment-gateway support.

**Dependencies:** M2-02 and M5 API contracts; service-history data depends on M4.

### M2-10 — Build reports and search/filter interfaces

**Description:** Build the report pages and shared search/filter controls needed by staff. Reports should use backend-provided data and database views where appropriate.

**Sub-tasks:**
- Build open/pending/overdue job report view.
- Build technician workload report view.
- Build parts movement and outstanding custody report view.
- Build service income/payment summary view.
- Add date/status/technician filters where supported.
- Add pagination and empty/error states.

**Acceptance criteria:**
- Report pages load data through documented endpoints.
- Filters return the correct data set.
- Report visibility follows role permissions.
- Values match the underlying records for the test data.

**Dependencies:** M1-09, M3 reporting endpoints and the relevant service/inventory/payment modules.

---

# 9. Member 3 — Backend and Security Developer

**Primary ownership:** FastAPI foundation, common backend conventions, staff authentication, role-based authorization, user management and shared API infrastructure.

M3 owns the authentication framework and shared backend patterns. M4, M5 and M6 should implement their own domain endpoints using the shared patterns and security dependencies rather than creating separate authentication systems.

## Epic EP-02 — Staff Authentication and Authorization

### M3-01 — Initialize the FastAPI backend project

**Description:** Create the Python backend application and define a maintainable module structure for API routers, schemas, models, services, repositories and core configuration. Add dependency management, type hints and basic quality checks.

**Sub-tasks:**
- Create the backend project and virtual environment/dependency configuration.
- Create the FastAPI application entry point.
- Create versioned API router structure under `/api/v1`.
- Configure settings using environment variables.
- Add structured logging and common exception handling.
- Add health-check endpoint.
- Document local run and test commands.

**Acceptance criteria:**
- FastAPI starts using documented commands.
- `/health` or the agreed health endpoint returns a successful status.
- OpenAPI documentation is available in development.
- Secrets are loaded from environment variables, not hard-coded.
- Project structure follows the agreed conventions.

**Dependencies:** M1-01 and M1-02.

### M3-02 — Configure shared database connection and SQLAlchemy integration

**Description:** Connect FastAPI to the Docker PostgreSQL database using SQLAlchemy 2.x. Provide reusable database session/dependency handling and ensure sessions are closed or rolled back correctly after errors.

**Sub-tasks:**
- Configure SQLAlchemy engine and session factory.
- Configure connection settings through environment variables.
- Add reusable request-scoped database dependency.
- Add connection test and error handling.
- Coordinate with M1 on Alembic configuration.
- Document how developers run the backend against the shared local database.

**Acceptance criteria:**
- FastAPI successfully connects to the Docker PostgreSQL database.
- A test endpoint or test confirms database connectivity.
- Database sessions are closed correctly.
- Failed transactions are rolled back.
- No credentials are committed to the repository.

**Dependencies:** M1-03 and M3-01.

### M3-03 — Implement staff account authentication

**Description:** Implement secure authentication for the three internal staff roles only. Staff accounts are created or managed by authorized internal processes; the application must not expose customer signup or customer login.

**Sub-tasks:**
- Implement password hashing using a suitable password-hashing library.
- Implement staff login endpoint.
- Issue access tokens using the agreed JWT configuration.
- Define token expiry and signing-secret configuration.
- Implement current-user retrieval.
- Implement logout/session invalidation approach appropriate to the chosen token design.
- Add safe authentication error responses.

**Acceptance criteria:**
- A valid active staff account can authenticate.
- Invalid credentials do not reveal whether a username or password was wrong.
- Passwords are stored only as secure hashes.
- Tokens are signed and expire according to configuration.
- Inactive users cannot authenticate.
- No public customer registration or customer login endpoint exists.

**Dependencies:** M3-01, M3-02, M1-04 and M1-05.

### M3-04 — Implement role-based authorization for the three roles

**Description:** Implement reusable authorization dependencies for Manager, Technician and Front Desk Staff. Domain endpoints must declare which roles or permissions are allowed. Frontend visibility is not a substitute for backend authorization.

**Sub-tasks:**
- Seed or load the three standard roles.
- Implement current-user and role-check dependencies.
- Define endpoint authorization rules with M2, M4, M5 and M6.
- Protect Manager-only actions such as parts approval and technician assignment.
- Protect Technician actions such as diagnosis, parts requests and consumption recording.
- Protect Front Desk actions such as service intake and authorized payment recording.
- Add tests for allowed and denied access.

**Acceptance criteria:**
- Only the three agreed roles are used in the application baseline.
- Unauthorized requests return the correct HTTP status without performing the operation.
- Each module uses the shared authorization mechanism.
- Role permissions are documented and tested.
- The parts function does not create a separate Parts Controller role.

**Dependencies:** M3-03 and the approved permission matrix. M4/M5/M6 stories need this dependency for protected endpoints.

### M3-05 — Implement user and role administration APIs

**Description:** Provide Manager-authorized APIs to create, activate/deactivate and review staff accounts and assign the three approved roles. Avoid storing unnecessary personal data.

**Sub-tasks:**
- Create staff user endpoint/schema.
- Create user list and detail endpoints.
- Implement account activation/deactivation.
- Implement role assignment and validation.
- Prevent unauthorized role administration.
- Add tests for duplicate usernames/emails and invalid role assignments.

**Acceptance criteria:**
- Authorized Manager can create and manage staff accounts.
- A user can only receive valid configured roles.
- Duplicate unique login identifiers are rejected.
- Inactive accounts cannot access protected functions.
- The system does not create customer user accounts.

**Dependencies:** M3-03, M3-04 and M1-04/M1-05.

### M3-06 — Define shared API response, pagination and error conventions

**Description:** Establish consistent API behaviour so the frontend can handle responses across every module. Document how validation errors, not-found cases, authorization errors and unexpected server errors are represented.

**Sub-tasks:**
- Define success response conventions.
- Define validation and business-rule error format.
- Define pagination and sorting parameters.
- Define filtering conventions for list endpoints.
- Define API versioning and deprecation expectations.
- Publish examples for frontend and domain developers.

**Acceptance criteria:**
- API conventions are documented with examples.
- Shared code or patterns are available for consistent errors and pagination.
- M4, M5 and M6 use the agreed conventions.
- Sensitive internal exception details are not returned to clients.

**Dependencies:** M3-01.

### M3-07 — Implement dashboard and reporting API foundation

**Description:** Provide backend endpoints that return role-appropriate dashboard/report data from service, technician, parts and payment modules. Coordinate with M1 on database views and with M2 on the exact data required by the UI.

**Sub-tasks:**
- Agree dashboard metrics and filters with M2 and M1.
- Implement Manager dashboard endpoint.
- Implement Technician dashboard endpoint for assigned work and relevant custody.
- Implement Front Desk dashboard endpoint for current service intake and tracking.
- Add pagination/date filters for report endpoints where appropriate.
- Apply role-based data visibility.

**Acceptance criteria:**
- Each dashboard endpoint returns only data permitted for the current role.
- Metrics are derived from source records or approved views.
- Empty states and date ranges are handled.
- Results are tested against known sample data.

**Dependencies:** M3-04, M1-09 and sufficient data from M4/M5/M6.

---

# 10. Member 4 — Service Management Developer

**Primary ownership:** internal service intake and the service-job lifecycle. Customer and device information is captured by staff only when needed for a service record. There is no separate customer self-registration workflow.

## Epic EP-04 — Internal Service Intake and Job Management

### M4-01 — Implement internal customer/contact record management

**Description:** Implement the customer record operations needed by staff when they receive a service request. The goal is to identify the customer and retain contact/service history. This is an internal record-management capability, not a customer-facing registration or account feature.

**Sub-tasks:**
- Implement customer model/repository using the approved schema.
- Implement staff-only customer lookup by agreed identifiers such as phone or name.
- Implement create/update customer contact details as part of service intake.
- Define duplicate detection behaviour and how staff select an existing customer.
- Implement customer detail and service-history lookup endpoint.
- Add validation and tests.

**Acceptance criteria:**
- Authorized staff can find an existing customer.
- Authorized staff can record customer details while handling a service request.
- The system avoids creating an unnecessary duplicate when an existing record is selected.
- Customer records are not associated with login credentials.
- Customer data can be linked to multiple service requests over time.

**Dependencies:** M1-04/M1-05, M3-02, M3-04 and M3-06.

### M4-02 — Implement device information management

**Description:** Implement staff-only device information capture and lookup for service types involving a customer device, such as a mobile-phone repair. Some field services may not require a device record, so the relationship must remain optional where the approved schema specifies it.

**Sub-tasks:**
- Implement device model/repository and schemas.
- Link a device to its customer.
- Capture device type, brand, model and serial/IMEI where appropriate.
- Implement device search and customer-device lookup.
- Validate serial/IMEI uniqueness according to the agreed business rule.
- Add tests for customers with multiple devices and optional device cases.

**Acceptance criteria:**
- Staff can record and find a customer's device.
- A customer can have multiple devices.
- A service request can omit a device when the service type does not require one.
- Device ownership references are valid.
- Sensitive device identifiers are displayed only to authorized staff.

**Dependencies:** M4-01 and M1-04/M1-05.

### M4-03 — Implement service request intake API

**Description:** Implement the internal workflow for Front Desk Staff or another authorized employee to record a customer service request. Capture the service category, request channel, reported issue, customer/contact reference and relevant device or service location details. This endpoint is not a public customer submission form.

**Sub-tasks:**
- Define request schema and validation rules.
- Implement request creation endpoint.
- Generate a unique human-readable request number.
- Link the request to an existing or newly recorded internal customer entry.
- Link an optional device when appropriate.
- Capture the staff user who registered the request.
- Implement request list, detail and status lookup endpoints.

**Acceptance criteria:**
- An authorized staff user can create a request.
- Every request has a unique request number.
- Customer/contact details are linked to the request.
- Device linkage is optional where appropriate.
- The registering staff user and request timestamp are recorded.
- Invalid references or missing mandatory details are rejected.

**Dependencies:** M4-01, M4-02, M3-04, M3-06 and M1-04/M1-05.

### M4-04 — Implement service request review and job-card creation

**Description:** Implement the transition from an incoming service request to one or more operational service jobs. A job card captures the work to be performed, job type, priority, estimated/final cost fields and lifecycle status according to the agreed workflow.

**Sub-tasks:**
- Confirm with Silverline whether one request can generate multiple jobs.
- Implement job creation from a service request.
- Generate a unique job number.
- Capture job type, service mode and priority.
- Capture estimate and target completion information where available.
- Link the creating staff user.
- Implement request/job detail retrieval.

**Acceptance criteria:**
- An authorized user can create a job from a valid service request.
- Every job has a unique job number.
- A job references its source request.
- Required job information is validated.
- The request can be traced to its resulting job or jobs.
- No retail POS or unrelated sales workflow is introduced.

**Dependencies:** M4-03 and approved job workflow decisions.

### M4-05 — Implement diagnosis and work-performed records

**Description:** Allow an assigned technician to record diagnosis findings, recommended actions, work performed and relevant notes. The record must identify the technician and service job. It records technician findings; it does not automatically diagnose faults using AI.

**Sub-tasks:**
- Implement diagnosis model and schemas.
- Implement create/list diagnosis endpoints.
- Validate technician/job relationship and permissions.
- Store diagnosis timestamps and notes.
- Support multiple diagnosis records where the workflow requires progress updates or separate findings.
- Add tests for invalid technician/job references.

**Acceptance criteria:**
- Authorized technician can record diagnosis for eligible work.
- Each diagnosis is linked to the correct job and technician.
- Findings and work notes can be retrieved by authorized staff.
- Unauthorized users cannot submit a diagnosis as another technician.
- The system does not claim automated fault diagnosis.

**Dependencies:** M4-04, M5 technician profile/assignment model, M3-04 and M1-04/M1-05.

### M4-06 — Implement job status transition and status-history workflow

**Description:** Implement allowed job status changes and ensure each accepted transition is traceable. Agree a status lifecycle with Silverline and M5 before coding so that assignment, diagnosis, parts waiting, work in progress and completion states are consistent.

**Sub-tasks:**
- Propose and confirm the job status list and allowed transitions.
- Implement status update service/endpoint.
- Validate the user's permission to make each transition.
- Record previous status, new status, actor, note and timestamp.
- Coordinate with M1 on trigger or database-side history enforcement.
- Add tests for valid and invalid transitions.

**Acceptance criteria:**
- Only allowed status transitions are accepted.
- Every accepted transition produces a status-history record.
- The actor and timestamp are stored.
- Invalid transitions are rejected without partially updating the job.
- Current status and status history remain consistent.

**Dependencies:** M4-04, M1-07, M3-04 and the agreed job workflow.

### M4-07 — Implement service completion and handover recording

**Description:** Provide the controlled workflow to record that service work is complete, capture the outcome and record relevant handover information. The final closure conditions must account for any outstanding parts custody or other required operational steps.

**Sub-tasks:**
- Confirm completion and handover requirements with Silverline.
- Implement completion outcome fields and endpoint.
- Validate that required diagnosis/work details are present.
- Coordinate with M6 to prevent closure when parts reconciliation is mandatory and outstanding.
- Coordinate with M5 for payment and warranty status requirements.
- Add completion tests.

**Acceptance criteria:**
- Only authorized users can complete or close a job.
- Required completion details are recorded.
- A job cannot be closed while mandatory unresolved workflow conditions remain.
- Completion time and responsible user are traceable.
- The job remains searchable in service history after completion.

**Dependencies:** M4-05, M4-06, M6 reconciliation workflow and M5 payment/warranty decisions.

### M4-08 — Implement service request/job search and history endpoints

**Description:** Provide staff with a way to search operational records and understand previous service work. Search should support agreed identifiers such as request number, job number, customer name/phone, device identifier and status, with authorization applied consistently.

**Sub-tasks:**
- Implement paginated service request list.
- Implement paginated job list.
- Add filters for status, type, date range and assigned technician where available.
- Implement customer/device-linked service history endpoint.
- Add indexes in coordination with M1 based on observed queries.
- Add API tests for filtering and authorization.

**Acceptance criteria:**
- Authorized staff can find requests and jobs using agreed search fields.
- Pagination and filters return correct results.
- Customer/device history displays linked past services.
- Users cannot retrieve records outside their permissions.

**Dependencies:** M4-01 through M4-06, M1-06 and M3-06.

---

# 11. Member 5 — Technician and Scheduling Developer

**Primary ownership:** technician profiles, skills, availability, assignment, field appointments, visit outcomes, payment records and warranty records. This module supports both in-store and off-site service jobs. It does not implement GPS tracking or automatic route optimization.

## Epic EP-05 — Technician Management and Field Scheduling

### M5-01 — Implement technician profile management

**Description:** Implement the technician profile linked to an internal staff user account. The profile contains technician-specific employment information, while login credentials and role membership remain in the shared user/security module.

**Sub-tasks:**
- Implement technician model/repository and schemas.
- Link technician profile to `app_user`.
- Generate/validate unique employee code.
- Implement profile create/update and list/detail endpoints.
- Implement employment status handling.
- Add tests for duplicate profiles and invalid user references.

**Acceptance criteria:**
- An authorized Manager can create and update technician profiles.
- A technician profile links to a valid staff user.
- A staff user cannot accidentally receive duplicate technician profiles.
- Employment status is stored and can be used when assigning work.

**Dependencies:** M1-04/M1-05 and M3-05.

### M5-02 — Implement technician skills management

**Description:** Maintain a reusable skill catalogue and associate one or more skills with a technician. This distinguishes mobile repair skills from DTV/4G field-service skills without creating separate application roles.

**Sub-tasks:**
- Implement skill catalogue APIs.
- Implement technician-skill association APIs.
- Store proficiency level where agreed.
- Add Manager authorization for skill administration.
- Add tests for duplicate and invalid associations.

**Acceptance criteria:**
- Skills can be created and maintained by authorized users.
- A technician can have multiple skills.
- The same skill can be associated with multiple technicians.
- Skills are available to the assignment workflow for suitability checks.

**Dependencies:** M5-01 and M3-04.

### M5-03 — Implement technician availability management

**Description:** Record technicians' regular availability windows and effective dates. Availability data will be used to help detect scheduling problems; it should not be represented as live GPS or real-time presence.

**Sub-tasks:**
- Implement availability create/update/list endpoints.
- Validate day-of-week and time ranges.
- Support effective-from and effective-to dates.
- Define behaviour for unavailable days and overlapping availability records.
- Add tests for valid and invalid time windows.

**Acceptance criteria:**
- Authorized users can record technician availability.
- Invalid time ranges and dates are rejected.
- Availability can be retrieved for a requested date/time window.
- The data is suitable for appointment-conflict validation.

**Dependencies:** M5-01 and M1-06.

### M5-04 — Implement job assignment workflow

**Description:** Allow the Manager to assign one or more suitable technicians to a service job. Assignment records must preserve who assigned the technician, when it happened, the technician's role on the job and the assignment status.

**Sub-tasks:**
- Implement assignment create/list/update endpoints.
- Validate job and technician references.
- Check that the technician is active.
- Use skills and availability to warn about or prevent unsuitable assignments according to agreed rules.
- Record the assigning user and timestamps.
- Support assignment cancellation or replacement without deleting history.

**Acceptance criteria:**
- Only authorized Manager users can assign technicians.
- A job can support multiple technicians if the business confirms that need.
- Assignment history is retained.
- Inactive technicians cannot receive new assignments.
- Invalid job/technician references are rejected.

**Dependencies:** M5-01, M5-02, M5-03, M4-04 and M3-04.

### M5-05 — Implement field-service appointment scheduling

**Description:** Record planned customer-site visits with a technician, service job, start/end time and visit status. Validate scheduling conflicts using the agreed rules and technician availability. This is manual scheduling, not automated route optimization.

**Sub-tasks:**
- Implement appointment create/update/list endpoints.
- Validate appointment time range.
- Check technician availability.
- Check overlapping active appointments for the same technician.
- Record the staff user who scheduled the appointment.
- Support rescheduling and cancellation with history or audit trace.

**Acceptance criteria:**
- Authorized Manager can schedule a field appointment.
- End time must be after start time.
- Conflicting appointments for the same technician are prevented or handled according to the confirmed rule.
- The appointment references a valid job and technician.
- Rescheduled/cancelled appointments remain traceable.

**Dependencies:** M5-03, M5-04, M4-04, M1-06 and M3-04.

### M5-06 — Implement technician assigned-work and visit-outcome APIs

**Description:** Provide technicians with their assigned job list and allow them to record field visit outcomes or work updates. Data access must be restricted to the technician's authorized assignments unless a Manager has broader access.

**Sub-tasks:**
- Implement assigned-job list endpoint.
- Implement appointment detail endpoint for assigned technician.
- Implement visit start/end or outcome recording if confirmed by Silverline.
- Record notes and actual visit times where required.
- Connect job progress changes to M4's status lifecycle.
- Add authorization and data-scope tests.

**Acceptance criteria:**
- A technician can view their authorized assigned work.
- A technician cannot access another technician's restricted records without permission.
- Visit outcome and actual times are saved when required.
- Job status changes use the shared status-transition rules.

**Dependencies:** M5-04, M5-05, M4-06 and M3-04.

## Epic EP-07 — Payments, Warranty and Service History

### M5-07 — Implement service payment recording

**Description:** Implement internal recording of payments received for service jobs. This is a service-payment record, not a full accounting module or external payment gateway. Confirm partial-payment, refund and payment-status rules with Silverline before finalizing the schema and API behaviour.

**Sub-tasks:**
- Confirm supported payment methods and payment statuses.
- Implement payment create/list/detail endpoints.
- Link each payment to a service job and the staff user who recorded it.
- Validate positive amount and allowed method/status values.
- Support multiple payment records per job if confirmed.
- Add tests for invalid amounts and unauthorized users.

**Acceptance criteria:**
- Authorized staff can record a service payment.
- Payment amount, method, status, timestamp and recording user are retained.
- A payment references a valid job.
- Payment data can be retrieved for job history and reports.
- No payment gateway or complete accounting ledger is introduced.

**Dependencies:** M4-04, M3-04 and M1-04/M1-05. Confirm payment rules with Silverline.

### M5-08 — Implement warranty record management

**Description:** Record warranty coverage associated with a device, service job or both according to the agreed warranty policy. Store coverage dates, terms and status so staff can check relevant service history.

**Sub-tasks:**
- Confirm warranty types and coverage rules.
- Implement warranty create/update/list endpoints.
- Validate start and end dates.
- Link warranty to device or service job as supported by the approved schema.
- Add warranty lookup for service intake/history.
- Add tests for invalid dates and references.

**Acceptance criteria:**
- Authorized staff can record and retrieve warranty details.
- Warranty references are valid.
- Invalid date ranges are rejected.
- Warranty status and coverage can be displayed in service history.

**Dependencies:** M4-01/M4-02/M4-04, M1-04/M1-05 and M3-04. Confirm warranty policy with Silverline.

---

# 12. Member 6 — Inventory and Parts Accountability Developer

**Primary ownership:** complete traceability of shop-owned parts from shop stock to technician custody, consumption, return, damage and reconciliation. This is a central project feature and must be implemented transactionally.

## Epic EP-06 — Parts and Inventory Accountability

### M6-01 — Implement parts catalogue management

**Description:** Create and maintain the parts catalogue used by service jobs. A part should have a unique SKU/code, name, description, unit of measure, reorder level and active status. This is service-parts inventory, not the full retail product catalogue or POS system.

**Sub-tasks:**
- Implement part model/repository and schemas.
- Implement create/update/list/detail APIs.
- Validate unique SKU and required fields.
- Add search and active/inactive filtering.
- Confirm quantity unit and decimal precision rules.

**Acceptance criteria:**
- Authorized Manager can maintain the parts catalogue.
- SKU values are unique.
- Inactive parts cannot be selected for new requests/issues unless an approved exception exists.
- Part details can be retrieved by the service and inventory workflows.

**Dependencies:** M1-04/M1-05, M3-02 and M3-04.

### M6-02 — Implement stock locations and stock balance management

**Description:** Represent the shop stock location and controlled technician-custody locations. Maintain a current balance for each part/location combination. The balance must be updated together with its corresponding stock movement; it must not be treated as an untraceable editable number.

**Sub-tasks:**
- Implement stock-location APIs and types.
- Create the shop stock location.
- Create or associate technician-custody locations according to the chosen model.
- Implement stock balance lookup by part and location.
- Define opening-stock entry/adjustment workflow with Manager authorization.
- Coordinate stock balance update strategy with M1.

**Acceptance criteria:**
- A part can have balances in multiple locations.
- Technician custody can be identified separately from shop stock.
- Opening stock or adjustments are recorded with a reason and responsible user.
- Balances can be reconciled against the movement ledger.
- Direct untraceable stock edits are not exposed to ordinary users.

**Dependencies:** M6-01, M1-04/M1-05 and M3-04.

### M6-03 — Implement parts request creation with multiple request items

**Description:** Allow a technician to request one or more parts against a specific assigned service job. Keep a request header and separate request-item lines so one request can contain multiple part types and quantities.

**Sub-tasks:**
- Implement parts request header endpoint.
- Implement request item validation and persistence.
- Link request to job and requesting technician.
- Validate that the technician is authorized for the job.
- Validate positive requested quantities.
- Implement request list/detail and status retrieval.

**Acceptance criteria:**
- An authorized technician can submit a parts request for an eligible job.
- One request can contain multiple part lines.
- Every request is linked to a job and technician.
- Invalid part references and non-positive quantities are rejected.
- Request status and timestamps are retained.

**Dependencies:** M6-01, M4-04, M5-04, M3-04 and M1-04/M1-05.

### M6-04 — Implement Manager parts request approval and rejection

**Description:** Allow the Manager to review each request and approve, partially approve or reject quantities according to the confirmed business process. The system must retain who reviewed the request, when it was reviewed and any review note.

**Sub-tasks:**
- Implement request review endpoint.
- Enforce Manager-only authorization.
- Validate approved quantity does not exceed requested quantity.
- Support item-level approval/rejection where appropriate.
- Record reviewer, timestamp and review note.
- Prevent inappropriate repeated or conflicting decisions.

**Acceptance criteria:**
- Only an authorized Manager can approve or reject a parts request.
- Approved quantity cannot exceed requested quantity.
- Review identity and timestamp are recorded.
- Rejected or partially approved items cannot be issued beyond their approved quantities.
- The request state accurately reflects its item decisions.

**Dependencies:** M6-03, M3-04 and M1-06.

### M6-05 — Implement parts issue from shop stock to technician custody

**Description:** Implement the controlled issue of approved parts from a source location, normally shop stock, to a technician-custody location for a specific job. An issue can be partial and must be linked to approved request items. Updating the balance and writing the stock movement must occur in one transaction.

**Sub-tasks:**
- Implement issue header and item endpoints/services.
- Validate issue quantity against remaining approved quantity.
- Validate available source-location balance.
- Decrease source balance and increase destination balance atomically.
- Write stock movement entries for each issued part line.
- Record issuing user, receiving technician and timestamps.
- Implement rollback and error handling.

**Acceptance criteria:**
- Only authorized approved quantities can be issued.
- Insufficient stock prevents the issue.
- Source and destination balances update atomically.
- A stock movement is recorded for every issued line.
- If any part of a multi-line issue fails, the complete operation follows the agreed atomicity rule and does not leave partial inconsistent balances.
- Issue history identifies the job, technician and issuing user.

**Dependencies:** M6-02, M6-04, M5-01, M4-04, M1-08 and M3-04.

### M6-06 — Implement parts consumption recording

**Description:** Allow a technician to record the quantity of each issued part consumed during the related job. Consumption must reduce technician custody and create a stock movement. A technician cannot consume more than the outstanding quantity issued to them for that job.

**Sub-tasks:**
- Implement consumption endpoint and schema.
- Validate technician, job and issue-item relationship.
- Calculate outstanding issued quantity.
- Reduce technician custody balance atomically.
- Write consumption and stock movement records.
- Record the user and timestamp.
- Add positive, negative and boundary tests.

**Acceptance criteria:**
- Consumption is linked to a valid issue line and service job.
- Consumed quantity is positive and does not exceed outstanding custody.
- Technician custody balance is reduced correctly.
- Stock movement history records the consumption.
- Invalid or concurrent over-consumption is prevented.

**Dependencies:** M6-05, M1-08, M1-10 and M3-04.

### M6-07 — Implement unused and damaged parts returns

**Description:** Allow a technician to return unused or damaged items to an authorized receiving location. Record the quantity and condition of each returned item. Returned stock must be handled according to item condition; damaged parts must not automatically become available usable stock.

**Sub-tasks:**
- Implement return header and return item endpoints.
- Validate return quantity against outstanding custody.
- Record item condition such as usable or damaged according to the agreed catalogue.
- Update technician custody and destination balances according to condition.
- Write stock movement records.
- Record receiving user and timestamp.
- Add tests for over-return and damaged-item handling.

**Acceptance criteria:**
- A return references a valid original issue item.
- Returned quantity does not exceed outstanding custody.
- Item condition is recorded.
- Usable and damaged quantities are treated according to the approved stock policy.
- Custody and stock movement records update atomically.
- Return history identifies who returned and received the items.

**Dependencies:** M6-05, M6-06, M1-08, M1-10 and M3-04.

### M6-08 — Implement outstanding custody and parts reconciliation

**Description:** Provide a reliable calculation of the parts still held by each technician for each issued item. The basic quantity calculation is issued quantity minus consumed quantity minus returned quantity. Reconciliation must identify unresolved custody and must not silently erase discrepancies.

**Sub-tasks:**
- Implement outstanding quantity query/service.
- Implement technician custody report.
- Identify issues with outstanding quantities.
- Define how damaged, lost or adjusted quantities are handled after stakeholder confirmation.
- Prevent job closure if reconciliation is a mandatory closure condition and unresolved custody remains.
- Coordinate the rule with M4 job completion.

**Acceptance criteria:**
- Outstanding quantity is calculated from issue, consumption and return records.
- The displayed custody quantity can be traced to source transactions.
- Outstanding quantities remain visible until reconciled.
- Negative outstanding quantities cannot occur.
- Any loss/damage adjustment follows an approved, auditable process.

**Dependencies:** M6-05, M6-06, M6-07, M4-07 and M1-09.

### M6-09 — Implement stock movement history and inventory reports

**Description:** Provide a complete chronological record of parts receipts/opening balances, issues, consumption, returns and authorized adjustments. The stock movement ledger is the traceability source; current balances are derived/maintained consistently with it.

**Sub-tasks:**
- Implement stock movement list/detail API.
- Filter by part, location, technician, job, movement type and date range.
- Provide stock-by-location report.
- Provide technician outstanding-custody report.
- Provide low-stock/reorder-level report if required.
- Coordinate indexes and views with M1.

**Acceptance criteria:**
- Every relevant inventory transaction can be traced.
- Movement records identify the part, quantity, movement type, related job/location and responsible user where applicable.
- Reports reconcile with stock balances.
- Authorized staff can filter movement history.
- Movement history cannot be modified through ordinary CRUD screens.

**Dependencies:** M6-02 through M6-08, M1-06 and M1-09.

---

# 13. Cross-member integration stories

These stories should be created in EP-09 and assigned to the member best placed to coordinate the work. M1 coordinates the integration board, but each module owner must contribute and fix their own defects.

### INT-01 — Integrate staff authentication across the application

**Primary assignee:** M3. **Supporting:** M2, M1.

**Description:** Connect Next.js login/session handling to FastAPI authentication and ensure every protected page and API endpoint uses the shared identity and authorization model.

**Acceptance criteria:**
- Staff can log in and access role-appropriate pages.
- Direct API calls without valid authentication are rejected.
- Manager, Technician and Front Desk permissions are tested.
- No customer-facing authentication exists.

**Dependencies:** M2-03, M3-03 and M3-04.

### INT-02 — Integrate the internal service intake workflow

**Primary assignee:** M4. **Supporting:** M2, M3, M1.

**Description:** Verify that Front Desk Staff can record customer/contact and relevant device details, submit a service request and retrieve the created request through the Next.js interface and FastAPI backend.

**Acceptance criteria:**
- The user can complete the intake process from the frontend.
- Data is saved in the correct PostgreSQL records.
- Request number and creation information are returned.
- Invalid entries produce clear errors and do not create partial records.

**Dependencies:** M2-05, M2-06, M4-01, M4-02 and M4-03.

### INT-03 — Integrate job assignment and technician work tracking

**Primary assignee:** M5. **Supporting:** M2, M3, M4.

**Description:** Verify that a Manager can assign a technician to a job, that the assigned Technician can see the work, and that the Technician can record progress through the agreed workflow.

**Acceptance criteria:**
- Manager assignment is persisted.
- Technician work list shows the correct assignment.
- Unauthorized technicians cannot access restricted job information.
- Progress updates appear in job status history.

**Dependencies:** M4-04, M4-06, M5-04, M5-06, M2-06 and M2-07.

### INT-04 — Integrate end-to-end parts accountability

**Primary assignee:** M6. **Supporting:** M1, M2, M3, M4, M5.

**Description:** Demonstrate the complete parts lifecycle from a technician request to Manager approval, issue, consumption, return and reconciliation. Verify that every balance change is supported by a stock movement and transaction.

**Acceptance criteria:**
- A parts request is linked to a service job and technician.
- Manager can approve/reject quantities.
- Authorized issue updates shop and technician balances atomically.
- Consumption and return update custody correctly.
- Outstanding quantities reconcile with the issue history.
- Concurrent attempts cannot create negative stock or over-consumption.

**Dependencies:** M6-03 through M6-09 and M1-08/M1-10.

### INT-05 — Integrate payment, warranty and job closure

**Primary assignee:** M5. **Supporting:** M2, M3, M4, M6.

**Description:** Verify that service payment and warranty information can be recorded and retrieved in the context of a job, and that job closure respects the confirmed service and parts reconciliation conditions.

**Acceptance criteria:**
- Payment is linked to the correct job and recording user.
- Warranty details are linked to the appropriate device/job.
- Relevant information appears in service history.
- Job closure follows the approved completion and reconciliation rules.

**Dependencies:** M4-07, M5-07, M5-08 and M6-08.

### INT-06 — Complete integrated role and workflow testing

**Primary assignee:** M1 (coordination). **Supporting:** all members.

**Description:** Run end-to-end scenarios for each role and the main service workflows. Record defects as Jira Bugs, assign them to the module owner and retest after fixes.

**Acceptance criteria:**
- Manager, Technician and Front Desk scenarios pass.
- Service intake-to-completion scenario passes.
- Parts request-to-reconciliation scenario passes.
- Payment and warranty scenarios pass according to confirmed rules.
- Critical/major defects are fixed or explicitly documented as accepted limitations.

**Dependencies:** INT-01 through INT-05.

### INT-07 — Prepare final deployment and technical handover

**Primary assignee:** M1. **Supporting:** M2, M3, M6.

**Description:** Prepare the agreed deployment or demonstration environment and ensure another team member can set it up using the repository instructions. Include database migrations, environment configuration, sample data and backup/restore instructions.

**Acceptance criteria:**
- A clean environment can be prepared using documented steps.
- Frontend and backend can connect to the database.
- Migrations and role seed data apply successfully.
- Secrets are not stored in source control.
- Test data is synthetic and identified as such.
- Backup/restore instructions are available.

**Dependencies:** M1-03, M1-05, M1-11, M2-01, M3-01 and all required integrated features.

---

# 14. Work sequence and dependency flow

The team should not wait for one member to complete every task before anyone else starts. Use the following dependency flow to organize the Kanban board.

```mermaid
flowchart TD
    A[Agree scope, role permissions and business rules] --> B[Repository, coding standards and Docker PostgreSQL]
    B --> C[Approve relational schema and migration conventions]
    C --> D[FastAPI foundation and Next.js foundation]
    D --> E[Authentication, authorization and shared API conventions]
    E --> F[Internal service intake and job lifecycle]
    E --> G[Technician profiles, skills and availability]
    F --> H[Job assignment and field appointments]
    G --> H
    H --> I[Parts request and approval]
    I --> J[Parts issue, consumption and return]
    J --> K[Stock reconciliation and inventory reporting]
    F --> L[Payment, warranty and service history]
    K --> M[Job completion and closure checks]
    L --> M
    M --> N[Integrated dashboards and reports]
    N --> O[End-to-end, security, concurrency and recovery testing]
    O --> P[Documentation and final demonstration]
```

### 14.1 What can be developed in parallel?

| Workstream | Can start when | Can proceed alongside |
|---|---|---|
| Frontend shell and reusable components (M2) | Repository and frontend conventions are ready | FastAPI foundation and schema review |
| FastAPI foundation/security (M3) | Repository and backend conventions are ready | Frontend shell and domain workflow analysis |
| Service module design/API work (M4) | Schema baseline and API conventions are agreed | Technician and inventory design |
| Technician module design/API work (M5) | Schema baseline and API conventions are agreed | Service and inventory design |
| Inventory module design/API work (M6) | Schema baseline and stock rules are agreed | Service and technician design |
| Advanced database implementation (M1) | Schema and relevant business rules are approved | Domain feature implementation, with coordination |
| Frontend-to-API integration (M2 with module owners) | API contract is stable; mock data can be used before then | Backend implementation |

### 14.2 Integration checkpoints

Do not wait until all modules are complete before integrating. Integrate at these natural points:

1. **Foundation integration:** Next.js, FastAPI and PostgreSQL can communicate in the development environment.
2. **Authentication integration:** all three staff roles can log in and protected routes/endpoints enforce permissions.
3. **Service integration:** Front Desk intake creates a service request; a job can be created and viewed.
4. **Technician integration:** Manager assigns work; Technician sees and updates permitted work.
5. **Parts integration:** request, approval, issue, consumption, return and reconciliation work end to end.
6. **Completion integration:** payment, warranty, completion and service history work together.
7. **Reporting integration:** dashboards and reports match database records.

---

# 15. Definition of Ready (DoR)

A Jira Story is ready to move from Backlog to To Do only when:

- The business purpose is understood.
- The description explains the expected outcome.
- Acceptance criteria are written and testable.
- An accountable assignee is selected.
- Relevant API/database/UI dependencies are identified.
- Required business rules have been confirmed or are explicitly marked as open questions.
- The story is small enough to review and complete as one coherent outcome.
- Required designs or API contracts are available, or the story explicitly includes producing them.

If the team does not know what the system should do, create a short analysis/clarification task rather than asking a developer to guess.

# 16. Definition of Done (DoD)

A Jira Story can move to Done only when all applicable conditions are met:

- The implementation satisfies every acceptance criterion.
- Code follows the agreed project conventions.
- Relevant unit, API, UI or database tests have been added and pass.
- Authorization and invalid-input behaviour have been tested where applicable.
- Database changes are delivered through reviewed Alembic migrations.
- API contracts and technical documentation are updated where necessary.
- The pull request is reviewed and merged into the agreed integration branch.
- The feature has been verified in the integrated development environment.
- No known critical defect remains open for that story.
- The Jira issue contains a pull-request link and test evidence.

A task is not Done merely because code has been written or pushed to a branch.

---

# 17. Pull-request and database collaboration rules

Because all modules share one PostgreSQL database, schema coordination is essential.

1. Every schema change must be discussed with M1 and the affected module owners before implementation.
2. Database changes must be committed as Alembic migrations; do not rely on undocumented manual changes.
3. Do not let multiple developers independently create migrations against the same starting revision without coordinating the merge order.
4. Every pull request must reference a Jira issue and explain the change.
5. A reviewer should check API compatibility, permission checks, data integrity and tests—not only code formatting.
6. Inventory operations that change more than one balance/ledger record must use a transaction.
7. Do not update stock quantities without a corresponding movement record and audit trail as required by the approved design.
8. Never commit `.env` files containing real secrets, passwords, tokens or production data.
9. Do not use actual customer information in test fixtures or screenshots unless Silverline has explicitly authorized it. Use synthetic data for development and demonstrations.

---

# 18. Business decisions to confirm before related development is marked Ready

The proposal and initial ER model provide a starting point, but the following operational details should be validated with Silverline. Create Jira clarification tasks and link them to the affected stories.

| Decision | Why it matters | Relevant members |
|---|---|---|
| Is a customer record reused by phone number, or can staff create separate records for the same person? | Affects customer matching and duplicate handling. | M4, M1 |
| Is a device mandatory for every service request? | Mobile repair normally needs a device; DTV/4G field service may not. | M4, M1 |
| Can one service request generate multiple jobs? | Affects request/job cardinality and job creation. | M4, M1 |
| What are the exact job statuses and allowed transitions? | Prevents inconsistent workflow states and status history. | M4, M5, M1 |
| Can multiple technicians be assigned to one job? | Affects assignment and scheduling rules. | M5, M4 |
| Are appointments required only for field services? | Defines scheduling scope. | M5 |
| Who receives parts returned by technicians? | Determines the authorized receiving workflow. | M6, Manager |
| Can parts be issued in multiple batches against one approved request? | Affects issue-line and outstanding-quantity calculations. | M6, M1 |
| How should lost or damaged parts be recorded and approved? | Prevents unexplained stock/custody differences. | M6, Manager |
| Are parts counted only in whole units or can some use fractional quantities? | Determines numeric precision and validation. | M6, Manager |
| Can a job have partial payments or multiple payment records? | Affects payment status and balance calculations. | M5, Front Desk, Manager |
| What payment methods and payment statuses are used? | Determines allowed values and reports. | M5, Front Desk, Manager |
| What warranty types and coverage periods are recorded? | Determines warranty validation and lookup. | M5, Manager |
| Must parts be fully reconciled before a job can be closed? | Determines the job completion gate. | M4, M6, Manager |
| Which reports does the Manager need to review regularly? | Determines dashboard metrics, views and indexes. | M1, M2, M3, Manager |

Do not silently invent an operational answer for an unresolved decision. Record the stakeholder answer in the relevant Jira issue and update the requirements/database documentation if the decision changes the design.

---

# 19. Team leader's Jira operating routine

M1 should keep the board useful and current without creating unnecessary administration.

### Before a story is assigned

- Check that the story belongs to the correct epic.
- Confirm one accountable assignee.
- Review description and acceptance criteria.
- Identify dependencies and link the related issues.
- Confirm priority and component.

### While work is in progress

- Ask each member to update the issue when the implementation state changes.
- Move work to Code Review only when a pull request is ready.
- Move work to Testing only after review passes.
- Record blockers in Jira and link the issue that is blocking progress.
- Limit excessive parallel work; encourage each member to finish and integrate a story before starting many more.

### During team reviews

Review completed work against acceptance criteria, not only against verbal progress reports. Demonstrate the working feature, inspect test evidence and record follow-up defects as separate Jira Bugs.

### Suggested short stand-up questions

1. What Jira issue did you move forward or complete?
2. What issue are you working on next?
3. Is any dependency, decision or technical problem blocking you?

Keep meeting notes and link relevant decisions to Jira issues so that important implementation choices are not lost in chat messages.

---

# 20. Suggested first backlog to create

Create the initial Jira tickets in the following order. This is a dependency-based sequence, not a calendar schedule.

| Order | Jira issue title | Assignee | Priority | Main dependency |
|---:|---|---|---|---|
| 1 | Create GitHub repository and collaboration workflow | M1 | Highest | None |
| 2 | Establish coding, naming and review standards | M1 | High | Repository |
| 3 | Configure PostgreSQL with Docker Compose | M1 | Highest | Repository |
| 4 | Finalize shared relational schema baseline | M1 | Highest | ER diagram and stakeholder review |
| 5 | Initialize Next.js frontend application | M2 | High | Repository and frontend standards |
| 6 | Initialize FastAPI backend project | M3 | High | Repository and backend standards |
| 7 | Configure SQLAlchemy database connection | M3 | High | Docker PostgreSQL and FastAPI foundation |
| 8 | Establish Alembic migration conventions and baseline | M1/M3 | Highest | Approved schema and database connection |
| 9 | Implement staff account authentication | M3 | High | Backend foundation and schema |
| 10 | Implement role-based authorization | M3 | High | Authentication and agreed permission matrix |
| 11 | Build shared application layout and navigation | M2 | High | Next.js foundation |
| 12 | Define service intake and job status rules | M4 | High | Stakeholder confirmation |
| 13 | Define technician scheduling and assignment rules | M5 | High | Stakeholder confirmation |
| 14 | Define parts request, issue and reconciliation rules | M6 | Highest | Stakeholder confirmation and schema review |
| 15 | Build first integrated internal service-intake workflow | M4 (coordination) | High | Auth, customer/device and request APIs plus frontend |

The later stories in Sections 7–13 should then be added to the backlog with their dependencies. Keep the backlog refined, rather than moving every future story into In Progress.

---

## 21. Final responsibility summary

| Member | What this member must deliver |
|---|---|
| **M1 – Team Lead** | A consistent project workflow, shared database baseline, Docker PostgreSQL setup, migration coordination, advanced PostgreSQL implementation, integrated delivery and technical documentation. |
| **M2 – Frontend** | A complete internal Next.js application with Manager, Technician and Front Desk interfaces, shared components and working API integration. |
| **M3 – Backend/Security** | A secure FastAPI foundation, staff authentication, three-role authorization, user administration, API conventions and reporting API foundation. |
| **M4 – Service Management** | Internal customer/contact and device capture, service request intake, job cards, diagnosis, status history, completion and service search. |
| **M5 – Technician/Scheduling** | Technician profiles, skills, availability, assignments, field appointments, visit outcomes, payment records and warranty records. |
| **M6 – Inventory/Parts** | Parts catalogue, shop/technician stock locations, requests, approvals, issues, consumption, returns, stock movements and reconciliation. |

**The central team rule:** Each member owns their module, but the system is delivered as one integrated product. Agree on the database schema and API contracts, implement in small vertical slices, review every pull request, and verify every feature against its acceptance criteria before marking it Done.
