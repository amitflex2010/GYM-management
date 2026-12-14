# GymFlow -- End-to-End Product Development Roadmap

**Product:** GymFlow -- Intelligent, Multi-Tenant Gym Management SaaS\
**Planning level:** Product and sprint roadmap (no implementation code)\
**Delivery approach:** Incremental, sprint-by-sprint development with
validation at the end of each work package.

------------------------------------------------------------------------

## 1. Product Vision

GymFlow is a multi-tenant SaaS platform that helps gyms manage members,
memberships, payments, attendance, trainers, classes and fitness
programs. Once the core operational workflows are stable, the platform
will add AI-assisted experiences and workflow automation.

The product should support multiple gyms (tenants), with each gym
managing one or more branches while keeping its business data isolated
from other gyms.

### Product goals

-   Provide a reliable end-to-end platform for day-to-day gym
    operations.
-   Support multiple gym businesses on a shared SaaS platform.
-   Give gym owners and staff role-appropriate access to operational
    features.
-   Give members a self-service portal for their membership and fitness
    activity.
-   Provide useful operational and financial reporting.
-   Add AI assistance and automation without making core business
    workflows dependent on AI.
-   Establish a foundation that can evolve without prematurely splitting
    the application into microservices.

## 2. Users and Roles

  -----------------------------------------------------------------------
  Role                                Main responsibilities
  ----------------------------------- -----------------------------------
  Super Admin                         Operates the GymFlow SaaS platform;
                                      manages tenants and platform-level
                                      configuration.

  Gym Owner                           Manages the gym business, branches,
                                      staff, plans, finances and reports.

  Gym Admin                           Manages day-to-day gym operations
                                      within assigned permissions.

  Receptionist                        Handles member registration,
                                      check-in, membership enquiries and
                                      payment collection where permitted.

  Trainer                             Views assigned members, workout
                                      plans, schedules and progress.

  Member                              Views their profile, membership,
                                      attendance, invoices, classes and
                                      workout information.
  -----------------------------------------------------------------------

Access must be permission-based. A user may have different permissions
in different branches, subject to the product's authorization model.

## 3. Functional Scope

### Core modules

1.  Tenant and branch management
2.  Authentication, user management and role-based access control
3.  Gym configuration and master data
4.  Member management
5.  Membership plans and subscriptions
6.  Payments, invoices and billing
7.  Attendance and check-in
8.  Trainer and staff management
9.  Group classes and scheduling
10. Workout plans and progress tracking
11. Reports and analytics
12. Gym Admin Portal
13. Member Portal

### Later enhancements

-   Lead and prospect management
-   Inventory and equipment management
-   Nutrition and diet plans
-   Referrals, loyalty and rewards
-   WhatsApp and other communication integrations
-   QR-code, RFID and turnstile integrations
-   Wearable and fitness-device integrations
-   AI gym assistant and operational insights

These enhancements should be prioritized after the core product is
validated; they are not prerequisites for the first usable release.

## 4. Architecture and Technology Direction

  Area                          Selected direction
  ----------------------------- --------------------------------------------------
  Architecture                  Modular monolith initially
  Backend                       Python, FastAPI
  Frontend                      React + TypeScript
  Database                      PostgreSQL
  ORM and migrations            SQLAlchemy and Alembic
  Local development             Docker Compose
  API style                     Versioned REST APIs
  Testing                       Automated unit, integration and end-to-end tests
  AI orchestration (later)      LangGraph
  AI tool integration (later)   MCP server
  Workflow automation (later)   n8n

### Multi-tenancy principles

-   Design for multiple tenants from the beginning.
-   Use a shared database and shared schema initially.
-   Tenant-owned business records must be associated with a tenant.
-   Branch-scoped records must also be associated with the relevant
    branch where applicable.
-   Enforce tenant and branch authorization in the backend; never trust
    a tenant identifier supplied by the browser as proof of access.
-   Use tenant-aware relationships and constraints to prevent
    cross-tenant references.
-   Consider PostgreSQL Row-Level Security as an additional defense
    after the application-level model is established.

### Architectural principles

-   Keep business modules separated by clear boundaries.
-   Keep API, business logic and persistence responsibilities distinct.
-   Make core business operations work without AI services.
-   Use asynchronous processing for work that should not block
    user-facing requests.
-   Introduce external integrations through controlled interfaces.
-   Avoid microservices until scale, team ownership or deployment needs
    justify them.

## 5. Release Strategy

  ------------------------------------------------------------------------
  Release                                    Sprints Outcome
  --------------------- ---------------------------- ---------------------
  Release 1 -- Gym Core                         1--7 Tenant foundation,
                                                     secure access,
                                                     configuration,
                                                     members, memberships,
                                                     payments and
                                                     attendance.

  Release 2 -- Gym                             8--10 Staff and trainer
  Operations                                         operations, classes,
                                                     workout plans and
                                                     progress tracking.

  Release 3 --                                11--13 MCP tools, AI
  Intelligent Gym                                    assistant and
                                                     workflow automation.

  Release 4 -- Complete                       14--16 Admin and member
  Application                                        portals, integrated
                                                     validation and
                                                     release readiness.
  ------------------------------------------------------------------------

The release labels describe planned capability milestones. A release
should be considered complete only after its acceptance criteria and
regression checks pass.

------------------------------------------------------------------------

# 6. Sprint-by-Sprint Roadmap

## Sprint 1 -- Project Foundation and Architecture

**Objective:** Establish the development foundation and a runnable
application skeleton.

### Work packages

-   **SP1.1 -- Repository and project structure**
    -   Establish the repository and agreed folder structure.
    -   Add project overview, contribution guidance and development
        conventions.
    -   Add environment-variable examples and secret-handling
        conventions.
-   **SP1.2 -- Backend foundation**
    -   Establish the FastAPI application structure.
    -   Define configuration management, API versioning and dependency
        conventions.
    -   Establish standard response and error-handling conventions.
-   **SP1.3 -- Database foundation**
    -   Connect PostgreSQL.
    -   Establish SQLAlchemy and Alembic conventions.
    -   Define the initial database model conventions.
-   **SP1.4 -- Tenant and branch foundation**
    -   Define tenant and branch entities and their relationship.
    -   Add initial migrations and database constraints.
-   **SP1.5 -- Local environment**
    -   Run database, backend and frontend through Docker Compose.
    -   Add health and readiness checks.
    -   Establish request correlation and application logging.
-   **SP1.6 -- Validation and documentation**
    -   Add initial automated tests.
    -   Validate clean startup, database connectivity and data
        persistence.
    -   Document local setup and architecture decisions.

### Sprint deliverables

-   Runnable backend, frontend and database environment.
-   Initial tenant and branch schema.
-   Database migration workflow.
-   Health/readiness endpoints and basic automated tests.
-   Architecture and setup documentation.

### Acceptance criteria

-   A developer can start the application using the documented local
    workflow.
-   Backend can connect to PostgreSQL.
-   Migrations can be applied successfully.
-   Tenant and branch constraints behave as designed.
-   Health checks distinguish application liveness from database
    readiness.
-   Automated foundation tests pass.

**Dependency:** None. This is the starting sprint.

------------------------------------------------------------------------

## Sprint 2 -- Multi-Tenancy, Authentication and Authorization

**Objective:** Establish secure user access and tenant isolation.

### Work packages

-   **SP2.1 -- Tenant lifecycle**
    -   Define tenant creation, activation, suspension and deactivation
        workflows.
    -   Define tenant status rules and lifecycle constraints.
-   **SP2.2 -- User identity**
    -   Define user accounts and credential lifecycle.
    -   Implement sign-in, sign-out and token/session handling.
    -   Define password reset and password change workflows.
-   **SP2.3 -- Role and permission model**
    -   Establish platform-level and tenant-level roles.
    -   Define permissions for each product role.
    -   Support user-to-tenant and, where required, user-to-branch
        assignments.
-   **SP2.4 -- Authorization enforcement**
    -   Enforce permissions on protected APIs.
    -   Resolve the authenticated user's tenant and branch access on the
        server.
    -   Prevent cross-tenant and unauthorized branch access.
-   **SP2.5 -- User administration**
    -   Support inviting or creating gym users.
    -   Support role assignment, activation and deactivation.
-   **SP2.6 -- Security validation**
    -   Test invalid credentials, expired sessions/tokens and
        insufficient permissions.
    -   Test cross-tenant access attempts and branch boundary cases.

### Sprint deliverables

-   Tenant lifecycle foundation.
-   Authentication and authorization services.
-   Role and permission definitions.
-   Tenant- and branch-scoped user access.
-   Security-focused automated tests.

### Acceptance criteria

-   Users can authenticate and access only permitted functions.
-   Tenant context is derived and validated by the backend.
-   Users cannot read or modify another tenant's data.
-   Branch-scoped users cannot access unauthorized branches.
-   Suspended or inactive accounts/tenants are handled according to
    defined policy.

**Dependency:** Sprint 1.

------------------------------------------------------------------------

## Sprint 3 -- Gym Configuration and Master Data

**Objective:** Allow each gym to configure its business and branches.

### Work packages

-   **SP3.1 -- Gym profile**
    -   Manage gym name, contact information, address, logo and business
        details.
    -   Configure timezone, currency and regional preferences.
-   **SP3.2 -- Branch management**
    -   Create, update, activate and deactivate branches.
    -   Manage branch contact details and operating information.
-   **SP3.3 -- Operating configuration**
    -   Configure opening hours, weekly schedules and holidays.
    -   Define basic check-in and membership operating policies.
-   **SP3.4 -- Master data**
    -   Establish configurable categories and reference data needed by
        later modules.
    -   Define status values and common lookup conventions.
-   **SP3.5 -- Configuration access**
    -   Restrict configuration changes to authorized roles.
    -   Ensure settings are tenant- and branch-scoped as appropriate.
-   **SP3.6 -- Validation**
    -   Test configuration lifecycle, permissions and tenant boundaries.

### Sprint deliverables

-   Gym profile management.
-   Branch configuration.
-   Operating hours and basic gym settings.
-   Foundational master data.

### Acceptance criteria

-   An authorized gym user can configure their gym and branches.
-   A tenant cannot access another tenant's configuration.
-   Branch-level settings are applied consistently.
-   Configuration validation and permissions are covered by tests.

**Dependency:** Sprint 2.

------------------------------------------------------------------------

## Sprint 4 -- Member Management

**Objective:** Support the complete member registration and profile
lifecycle.

### Work packages

-   **SP4.1 -- Member registration**
    -   Create members with required identity and contact information.
    -   Associate members with the correct tenant and home branch.
    -   Define unique-member identifiers and duplicate detection rules.
-   **SP4.2 -- Member profile**
    -   View and update member details.
    -   Manage profile photo and relevant documents where required.
    -   Maintain emergency contact and other agreed profile fields.
-   **SP4.3 -- Member lifecycle**
    -   Define prospect, active, inactive and archived states as
        appropriate.
    -   Support member activation, suspension and deactivation.
    -   Define safe archival and retention behavior.
-   **SP4.4 -- Member search and listing**
    -   Search, filter, sort and paginate members.
    -   Support lookup by member number, name, phone or email as
        permitted.
-   **SP4.5 -- Member activity history**
    -   Provide a consolidated view of membership and operational
        history as available.
-   **SP4.6 -- Validation**
    -   Test duplicate handling, field validation, permissions and
        tenant isolation.

### Sprint deliverables

-   Member registration and profile management.
-   Member lifecycle management.
-   Member listing, search and filters.
-   Initial member activity view.

### Acceptance criteria

-   Authorized staff can register and maintain members.
-   Duplicate detection follows agreed business rules.
-   Member records remain isolated by tenant.
-   Member lifecycle changes are auditable.
-   Search and pagination work for realistic data volumes.

**Dependency:** Sprints 2 and 3.

------------------------------------------------------------------------

## Sprint 5 -- Membership Plans and Subscription Management

**Objective:** Manage membership products, subscriptions, renewals and
expiry.

### Work packages

-   **SP5.1 -- Membership plan configuration**
    -   Create plans with name, duration, price and applicable benefits.
    -   Support plan status and availability.
    -   Define branch applicability and other plan restrictions.
-   **SP5.2 -- Subscription purchase/assignment**
    -   Assign a plan to a member.
    -   Capture start date, end date, price and applicable commercial
        terms.
    -   Define initial, renewal and upgrade/downgrade rules.
-   **SP5.3 -- Subscription lifecycle**
    -   Support scheduled, active, expired, cancelled and suspended
        states as appropriate.
    -   Define pause/freeze rules and permitted extensions.
    -   Prevent invalid state transitions.
-   **SP5.4 -- Renewals and expiry**
    -   Identify upcoming expiries and overdue renewals.
    -   Define renewal workflow and history.
    -   Establish scheduled processing requirements for future
        automation.
-   **SP5.5 -- Member membership view**
    -   Show current and previous memberships.
    -   Show validity, remaining period and applicable benefits.
-   **SP5.6 -- Validation**
    -   Test date boundaries, state transitions, renewals and plan
        changes.

### Sprint deliverables

-   Membership plan management.
-   Member subscription assignment.
-   Subscription lifecycle and renewal history.
-   Expiry visibility.

### Acceptance criteria

-   Plans can be configured and assigned to members.
-   Subscription dates and states follow consistent business rules.
-   Renewals and extensions preserve historical records.
-   Expired or suspended memberships are correctly identified.
-   Tenant and branch restrictions are enforced.

**Dependency:** Sprint 4.

------------------------------------------------------------------------

## Sprint 6 -- Payments, Billing and Invoices

**Objective:** Track money collected and amounts due against memberships
and other agreed charges.

### Work packages

-   **SP6.1 -- Payment records**
    -   Record payments against members and relevant business
        transactions.
    -   Support agreed payment methods and payment references.
    -   Define partial, full and advance payment handling.
-   **SP6.2 -- Invoice generation**
    -   Generate invoices for membership purchases and renewals.
    -   Define invoice numbering and status lifecycle.
    -   Store invoice line items and tax/discount details where
        applicable.
-   **SP6.3 -- Outstanding balances**
    -   Calculate paid, partially paid and due amounts.
    -   Provide member-level outstanding balance visibility.
-   **SP6.4 -- Refunds and adjustments**
    -   Define refund, cancellation and credit/adjustment workflows.
    -   Preserve an auditable financial history.
-   **SP6.5 -- Payment gateway readiness**
    -   Define the integration boundary for a future payment gateway.
    -   Keep manual/offline payment recording available.
-   **SP6.6 -- Financial reporting**
    -   Provide basic collection, dues and payment summaries.
-   **SP6.7 -- Validation**
    -   Test partial payments, duplicate payment references, invoice
        totals, refunds and tenant boundaries.

### Sprint deliverables

-   Payment recording.
-   Invoice and billing history.
-   Outstanding balance tracking.
-   Basic financial summaries.

### Acceptance criteria

-   Payments are linked to the correct member and business transaction.
-   Invoice totals and outstanding balances are consistent.
-   Refunds and adjustments preserve an audit trail.
-   Financial data is tenant-isolated and permission-protected.
-   Financial calculations are covered by automated tests.

**Dependency:** Sprint 5.

------------------------------------------------------------------------

## Sprint 7 -- Attendance and Check-In

**Objective:** Record and review member visits and enforce membership
eligibility rules.

### Work packages

-   **SP7.1 -- Check-in workflow**
    -   Support staff-assisted member check-in.
    -   Search or identify a member quickly.
    -   Validate membership status and applicable access rules.
-   **SP7.2 -- Check-out and visit records**
    -   Define whether check-out is required.
    -   Record visit duration where check-out is supported.
    -   Handle missed or duplicate check-ins.
-   **SP7.3 -- Attendance history**
    -   View member attendance history.
    -   Filter attendance by branch and date.
-   **SP7.4 -- Attendance dashboard**
    -   Show daily attendance and basic usage summaries.
    -   Provide current-day operational visibility.
-   **SP7.5 -- Device integration readiness**
    -   Define extension points for QR, RFID and turnstile integrations.
    -   Keep device integrations outside the core check-in business
        rules.
-   **SP7.6 -- Validation**
    -   Test expired, suspended and valid memberships.
    -   Test duplicate visits, branch restrictions and concurrent
        check-ins.

### Sprint deliverables

-   Staff-assisted check-in.
-   Attendance records and history.
-   Daily attendance view.
-   Device integration design boundary.

### Acceptance criteria

-   Eligible members can be checked in.
-   Ineligible members are handled according to gym policy.
-   Attendance records are associated with the correct tenant and
    branch.
-   Duplicate and concurrent check-in behavior is defined and tested.
-   Attendance reports reconcile with stored visit records.

**Dependency:** Sprints 4 and 5. Release 1 -- Gym Core can be evaluated
after this sprint.

------------------------------------------------------------------------

## Sprint 8 -- Trainer and Staff Management

**Objective:** Manage gym staff and trainer assignments.

### Work packages

-   **SP8.1 -- Staff profiles**
    -   Manage staff details, role and employment/engagement status.
    -   Associate staff with tenant and permitted branches.
-   **SP8.2 -- Trainer profiles**
    -   Maintain trainer specialization, skills and profile information.
    -   Define trainer availability.
-   **SP8.3 -- Member assignments**
    -   Assign trainers to members.
    -   Support reassignment and assignment history.
-   **SP8.4 -- Staff scheduling**
    -   Capture working days, shifts or availability where required.
    -   Identify scheduling conflicts.
-   **SP8.5 -- Access and permissions**
    -   Apply staff and trainer role permissions.
    -   Limit access to assigned members and relevant operational data.
-   **SP8.6 -- Validation**
    -   Test assignments, availability conflicts and access boundaries.

### Sprint deliverables

-   Staff and trainer profiles.
-   Trainer-to-member assignments.
-   Basic availability and scheduling.
-   Role-aware access.

### Acceptance criteria

-   Authorized users can manage staff and trainer profiles.
-   Members can be assigned to trainers with an auditable history.
-   Scheduling conflicts are identified according to agreed rules.
-   Trainers see only the data they are permitted to access.

**Dependency:** Sprints 2, 3 and 4.

------------------------------------------------------------------------

## Sprint 9 -- Group Classes and Scheduling

**Objective:** Manage group fitness classes, schedules and member
bookings.

### Work packages

-   **SP9.1 -- Class types**
    -   Configure class categories, descriptions and default durations.
-   **SP9.2 -- Class scheduling**
    -   Create class sessions with trainer, branch, room/location and
        capacity.
    -   Support recurring schedules where required.
-   **SP9.3 -- Member booking**
    -   Allow staff to book members into sessions.
    -   Define member booking and cancellation rules.
-   **SP9.4 -- Capacity and waitlist**
    -   Prevent overbooking.
    -   Define waitlist behavior and promotion rules.
-   **SP9.5 -- Attendance**
    -   Record class attendance separately from general gym visits where
        needed.
-   **SP9.6 -- Validation**
    -   Test capacity limits, cancellations, waitlists, schedule
        conflicts and membership eligibility.

### Sprint deliverables

-   Class configuration and schedules.
-   Member booking and cancellation.
-   Capacity and waitlist handling.
-   Class attendance.

### Acceptance criteria

-   Authorized staff can schedule classes and assign trainers.
-   Members cannot exceed permitted booking limits.
-   Capacity and waitlist rules are enforced consistently.
-   Class attendance is traceable to the member and session.

**Dependency:** Sprints 5 and 8.

------------------------------------------------------------------------

## Sprint 10 -- Workout Plans and Progress Tracking

**Objective:** Support trainer-led workout planning and member progress
tracking.

### Work packages

-   **SP10.1 -- Exercise library**
    -   Create and maintain exercise definitions and categories.
    -   Store instructions and media references where required.
-   **SP10.2 -- Workout plans**
    -   Create workout plans and organize them into days or sessions.
    -   Define exercises, sets, repetitions, duration and other relevant
        parameters.
-   **SP10.3 -- Member assignment**
    -   Assign plans to members.
    -   Support plan updates and version/history visibility.
-   **SP10.4 -- Workout activity**
    -   Record completed workouts and member feedback.
    -   Capture progress measurements agreed for the product.
-   **SP10.5 -- Progress view**
    -   Show workout completion and progress trends.
    -   Provide trainer visibility into assigned members' progress.
-   **SP10.6 -- Validation**
    -   Test plan assignment, updates, completion records and member
        access boundaries.

### Sprint deliverables

-   Exercise library.
-   Workout plan creation and assignment.
-   Workout completion records.
-   Basic member progress tracking.

### Acceptance criteria

-   Trainers can create and assign workout plans.
-   Members can view their current plans and record completion where
    enabled.
-   Historical plans and progress are retained according to product
    rules.
-   Member and trainer access is appropriately restricted.

**Dependency:** Sprint 8. Release 2 -- Gym Operations can be evaluated
after this sprint.

------------------------------------------------------------------------

## Sprint 11 -- Gym MCP Server

**Objective:** Expose approved GymFlow business capabilities as
controlled tools for AI agents and other authorized clients.

### Work packages

-   **SP11.1 -- Tool and capability inventory**
    -   Identify safe, useful business operations for AI access.
    -   Define read-only tools separately from write/action tools.
-   **SP11.2 -- MCP server foundation**
    -   Establish the MCP server and its connection to GymFlow services.
    -   Define authentication and tenant-context propagation.
-   **SP11.3 -- Read tools**
    -   Provide approved tools for member lookup, membership status,
        attendance summaries, class schedules and other selected
        queries.
-   **SP11.4 -- Action tools**
    -   Add selected operations such as creating a booking or recording
        an approved request only after permission and confirmation rules
        are defined.
-   **SP11.5 -- Validation and safety**
    -   Enforce tenant and user permissions for every tool call.
    -   Validate inputs and outputs.
    -   Add audit logging and tests for unauthorized and cross-tenant
        requests.

### Sprint deliverables

-   GymFlow MCP server.
-   Documented tool catalogue.
-   Authenticated access to approved business capabilities.
-   Tool-level authorization and audit coverage.

### Acceptance criteria

-   MCP tools use the same business rules and authorization boundaries
    as the application.
-   Tool calls cannot bypass tenant isolation.
-   Write operations have explicit authorization and confirmation rules.
-   Tool behavior is tested independently of an AI model.

**Dependency:** Core business APIs from Sprints 2--10.

------------------------------------------------------------------------

## Sprint 12 -- LangGraph Gym AI Assistant

**Objective:** Introduce an AI assistant that can answer gym-related
questions and support selected workflows using approved GymFlow tools.

### Work packages

-   **SP12.1 -- Assistant use cases**
    -   Define user-specific use cases for owners, receptionists,
        trainers and members.
    -   Separate informational questions from actions that change
        business data.
-   **SP12.2 -- LangGraph foundation**
    -   Establish agent workflow, state handling and tool routing.
    -   Define model configuration and error/fallback behavior.
-   **SP12.3 -- Read-only assistant**
    -   Answer questions using authorized GymFlow data.
    -   Provide context-aware member, membership, attendance and
        schedule information.
-   **SP12.4 -- Action workflows**
    -   Support selected actions through MCP tools.
    -   Require confirmation for consequential actions such as bookings
        or changes to records.
-   **SP12.5 -- Conversation context**
    -   Maintain appropriate conversation state.
    -   Ensure user and tenant context cannot leak across sessions.
-   **SP12.6 -- Evaluation**
    -   Test answer quality, tool selection, permission handling and
        failure recovery.
    -   Define a test set for common and adversarial requests.

### Sprint deliverables

-   LangGraph-based Gym AI assistant.
-   Read-only question-answering workflows.
-   Selected confirmed action workflows.
-   Evaluation and safety test set.

### Acceptance criteria

-   The assistant answers only from data the current user is authorized
    to access.
-   It does not invent business records or claim an action succeeded
    unless the tool confirms it.
-   Consequential actions require the defined confirmation.
-   Tool failures and ambiguous requests are handled safely.
-   Conversation state is isolated by user and tenant.

**Dependency:** Sprint 11 and stable core business workflows.

------------------------------------------------------------------------

## Sprint 13 -- n8n Automation and Notifications

**Objective:** Automate repetitive gym workflows and deliver timely
notifications.

### Work packages

-   **SP13.1 -- Automation inventory**
    -   Prioritize expiry reminders, payment reminders, class reminders
        and follow-up tasks.
    -   Define triggers, schedules and business ownership.
-   **SP13.2 -- Event and integration approach**
    -   Define how GymFlow events or scheduled jobs trigger workflows.
    -   Establish secure service-to-service communication.
-   **SP13.3 -- n8n workflows**
    -   Build selected workflows for membership expiry and renewal
        reminders.
    -   Build payment-due reminders.
    -   Build class and appointment notifications where applicable.
-   **SP13.4 -- Notification channels**
    -   Establish email notifications.
    -   Define integration boundaries for WhatsApp/SMS providers.
    -   Track delivery status where supported.
-   **SP13.5 -- Reliability**
    -   Handle retries, duplicate events and failed deliveries.
    -   Provide visibility into workflow execution.
-   **SP13.6 -- Validation**
    -   Test schedules, tenant-specific configuration, retries and
        duplicate prevention.

### Sprint deliverables

-   n8n integration.
-   Initial automation workflows.
-   Email notification capability and channel integration boundaries.
-   Workflow execution visibility.

### Acceptance criteria

-   Automations execute only for the correct tenant and intended
    recipients.
-   Repeated triggers do not create uncontrolled duplicate
    notifications.
-   Failures can be identified and retried safely.
-   Business-critical operations remain functional if the automation
    platform is unavailable.

**Dependency:** Stable workflows and events from Sprints 5--9; MCP/AI
integration is not required for ordinary deterministic automations.

------------------------------------------------------------------------

## Sprint 14 -- Gym Admin Portal

**Objective:** Deliver the primary web application for gym owners and
staff.

### Work packages

-   **SP14.1 -- Application shell**
    -   Build navigation, layouts, responsive structure and shared UI
        components.
    -   Apply role- and permission-aware navigation.
-   **SP14.2 -- Authentication experience**
    -   Build sign-in, sign-out and session handling.
    -   Handle unauthorized and expired sessions.
-   **SP14.3 -- Gym configuration screens**
    -   Build gym profile, branch, operating hours and master-data
        screens.
-   **SP14.4 -- Member operations screens**
    -   Build member listing, registration, profile and lifecycle
        screens.
-   **SP14.5 -- Membership and finance screens**
    -   Build plans, subscriptions, renewals, invoices, payments and
        dues screens.
-   **SP14.6 -- Operations screens**
    -   Build attendance, trainer, staff, class and workout screens.
-   **SP14.7 -- Dashboard and reports**
    -   Build operational summaries and initial reporting views.
-   **SP14.8 -- UX validation**
    -   Validate role-specific journeys, responsive behavior,
        loading/error states and accessibility basics.

### Sprint deliverables

-   Gym Admin Portal integrated with backend APIs.
-   Role-aware navigation and screens.
-   Operational dashboards and reports.
-   Validated end-to-end admin workflows.

### Acceptance criteria

-   Authorized gym users can complete their core tasks through the
    portal.
-   The UI does not expose unauthorized tenant or branch data.
-   Forms, validation, loading and error states are consistent.
-   Core workflows are tested through browser-level or integration
    tests.

**Dependency:** Sprints 2--10. UI work can be developed incrementally
alongside backend sprints, but final integration depends on stable APIs.

------------------------------------------------------------------------

## Sprint 15 -- Member Portal

**Objective:** Provide members with self-service access to their gym
information and activities.

### Work packages

-   **SP15.1 -- Member authentication**
    -   Provide secure member sign-in and account access.
-   **SP15.2 -- Member dashboard**
    -   Show membership status, validity and key account information.
-   **SP15.3 -- Payments and invoices**
    -   Show payment history, invoices and outstanding dues.
    -   Provide payment initiation only if an approved payment
        integration is available.
-   **SP15.4 -- Attendance history**
    -   Show visit history and relevant attendance summaries.
-   **SP15.5 -- Classes**
    -   Show schedules and allow booking/cancellation according to gym
        policy.
-   **SP15.6 -- Workout and progress**
    -   Show assigned workout plans and progress information.
-   **SP15.7 -- Notifications and assistant entry point**
    -   Show relevant notifications.
    -   Introduce the AI assistant only if its authorization and UX are
        ready.
-   **SP15.8 -- Validation**
    -   Test member-only access, data privacy, booking rules and
        responsive experience.

### Sprint deliverables

-   Member Portal.
-   Self-service membership and billing views.
-   Attendance and class booking views.
-   Workout and progress views.

### Acceptance criteria

-   A member can access only their own permitted information.
-   Member actions obey the same business rules as staff workflows.
-   Class booking and cancellation respect capacity and policy.
-   Portal behavior is validated on supported screen sizes.

**Dependency:** Sprints 4--10 and member authentication/authorization
foundations from Sprint 2.

------------------------------------------------------------------------

## Sprint 16 -- End-to-End Integration, Release Readiness and Deployment

**Objective:** Validate the complete GymFlow product and prepare the
agreed release for deployment.

### Work packages

-   **SP16.1 -- End-to-end business scenarios**
    -   Create a tenant and configure branches.
    -   Create users and assign permissions.
    -   Register a member.
    -   Configure and assign a membership.
    -   Record payment and generate invoice.
    -   Check in the member.
    -   Assign a trainer and workout plan.
    -   Schedule a class and book the member.
    -   Verify the same data through admin and member portals.
-   **SP16.2 -- Cross-module integration**
    -   Validate shared business rules and state transitions.
    -   Validate notifications and automation triggers.
    -   Validate MCP and AI workflows against real application
        permissions.
-   **SP16.3 -- Regression testing**
    -   Run unit, integration, API and UI regression suites.
    -   Verify tenant isolation and role permissions across modules.
-   **SP16.4 -- Performance and resilience**
    -   Test expected concurrent usage and key database queries.
    -   Validate timeouts, retries and graceful dependency failures.
    -   Identify and address major bottlenecks.
-   **SP16.5 -- Security and privacy review**
    -   Review authentication, authorization, tenant boundaries and
        secrets handling.
    -   Review audit trails and sensitive-data logging.
    -   Review backup and recovery procedures.
-   **SP16.6 -- Deployment and operations**
    -   Prepare deployment environments and configuration.
    -   Establish database migration and rollback procedures.
    -   Configure logs, metrics, health checks and alerting.
    -   Prepare backup, restore and incident procedures.
-   **SP16.7 -- Documentation and release**
    -   Finalize user and operational documentation.
    -   Prepare release notes and known limitations.
    -   Complete release sign-off.

### Sprint deliverables

-   Integrated and regression-tested GymFlow application.
-   Deployment and operations documentation.
-   Security and tenant-isolation validation.
-   Release candidate and sign-off checklist.

### Acceptance criteria

-   Critical end-to-end business scenarios pass.
-   No known critical tenant-isolation or authorization defect remains.
-   Core business workflows do not depend on AI or automation services
    being available.
-   Deployment, migration, backup and recovery procedures are documented
    and tested to the agreed level.
-   Release blockers are resolved or explicitly accepted.

**Dependency:** Sprints 1--15.

------------------------------------------------------------------------

# 7. Cross-Sprint Quality Gates

These checks apply throughout development, not only in Sprint 16.

  -----------------------------------------------------------------------
  Quality area                        Expected practice
  ----------------------------------- -----------------------------------
  Functional validation               Each work package has clear
                                      acceptance criteria and
                                      demonstrated behavior.

  Automated tests                     Add tests with the feature; do not
                                      defer all testing to the end.

  Tenant isolation                    Test tenant boundaries for every
                                      tenant-owned module and API.

  Authorization                       Test permitted and denied actions
                                      for relevant roles.

  Data integrity                      Validate constraints,
                                      relationships, state transitions
                                      and historical records.

  API consistency                     Maintain consistent validation,
                                      errors, pagination and response
                                      conventions.

  Observability                       Use structured logs, request
                                      correlation and health checks;
                                      avoid logging secrets or sensitive
                                      member data.

  Documentation                       Update API, architecture and user
                                      documentation when behavior
                                      changes.

  Regression                          Run relevant existing tests before
                                      closing a work package or sprint.

  Deployment readiness                Keep environment configuration and
                                      migration steps reproducible.
  -----------------------------------------------------------------------

## Definition of Done for a Work Package

A work package is complete when:

1.  The agreed scope is implemented.
2.  Acceptance criteria are demonstrated.
3.  Relevant automated tests pass.
4.  Authorization and tenant boundaries are verified where applicable.
5.  Errors and edge cases have been considered.
6.  Documentation is updated where needed.
7.  The change is integrated without breaking previously completed work.

## Definition of Done for a Sprint

A sprint is complete when:

-   All committed work packages meet their acceptance criteria.
-   The sprint's integrated test suite passes.
-   No unresolved critical defect remains.
-   Any deferred or incomplete work is documented and re-planned.
-   The sprint deliverables can be demonstrated.

------------------------------------------------------------------------

# 8. Recommended Development Sequence

The roadmap is sequential at the sprint level, but some work can overlap
when dependencies permit.

1.  Complete Sprint 1 before building business modules.
2.  Complete tenant context, authentication and authorization in Sprint
    2 before exposing tenant-owned operations.
3.  Build the core business workflows in Sprints 3--7.
4.  Build operational capabilities in Sprints 8--10.
5.  Add AI and automation only after the underlying business APIs and
    rules are stable.
6.  Develop the Admin Portal incrementally as backend APIs become
    available; Sprint 14 is the planned integration and completion
    milestone.
7.  Develop the Member Portal against stable member, membership,
    payment, attendance, class and workout capabilities.
8.  Reserve Sprint 16 for integrated validation, security, deployment
    and release readiness.

Do not treat the sprint numbers as a reason to delay all frontend work
until Sprint 14. The Admin Portal can be developed incrementally
alongside the corresponding backend modules; Sprint 14 consolidates and
completes it.

------------------------------------------------------------------------

# 9. Post-Release Product Backlog

The following capabilities are candidates for later releases and should
be prioritized using customer feedback and business value.

  -----------------------------------------------------------------------
  Area                                Potential capabilities
  ----------------------------------- -----------------------------------
  Sales and leads                     Lead capture, enquiry pipeline,
                                      trial memberships and follow-up
                                      management.

  Marketing                           Campaigns, promotions, referral
                                      programs and loyalty rewards.

  Inventory                           Equipment, consumables, stock
                                      levels and purchase tracking.

  Equipment maintenance               Asset register, maintenance
                                      schedules and service history.

  Nutrition                           Diet plans, nutrition tracking and
                                      trainer/member collaboration.

  Payments                            Online payment gateway, recurring
                                      payments and automated
                                      reconciliation.

  Access control                      QR, RFID, biometric or turnstile
                                      integrations, subject to privacy
                                      and regulatory review.

  Communication                       WhatsApp, SMS, email templates and
                                      communication preferences.

  Analytics                           Retention, churn, revenue,
                                      utilization and branch performance
                                      analytics.

  AI capabilities                     Renewal-risk insights, member
                                      engagement suggestions, operational
                                      Q&A and assisted reporting.

  Integrations                        Accounting, CRM, wearable and
                                      third-party fitness platform
                                      integrations.
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 10. Key Product Decisions to Confirm During Discovery

These are product-policy decisions, not blockers to understanding the
overall roadmap. Confirm them before implementing the relevant module.

-   Whether members can belong to more than one branch.
-   Whether a membership is valid at one branch or across multiple
    branches.
-   Whether membership plans support freeze/pause, transfer and prorated
    upgrades.
-   Whether tax calculation and invoice numbering must follow a specific
    jurisdictional policy.
-   Whether partial payments, refunds, discounts and credits are
    supported at launch.
-   Whether check-out is mandatory or attendance is check-in-only.
-   Whether class booking is included in membership or separately
    chargeable.
-   Whether trainers can manage only assigned members or broader
    branch-level data.
-   Which notification channels are required for the first release.
-   Which AI actions require user confirmation and which queries are
    read-only.
-   Expected tenant count, member count, concurrent usage and
    availability targets for deployment sizing.

------------------------------------------------------------------------

## 11. Overall Roadmap Summary

  ------------------------------------------------------------------------
                        Sprint Name                  Primary outcome
  ---------------------------- --------------------- ---------------------
                             1 Project Foundation    Runnable project,
                               and Architecture      database and
                                                     tenant/branch
                                                     foundation

                             2 Multi-Tenancy,        Secure tenant-aware
                               Authentication and    access
                               Authorization         

                             3 Gym Configuration and Gym and branch setup
                               Master Data           

                             4 Member Management     Member lifecycle

                             5 Membership and        Plans, subscriptions
                               Subscription          and renewals
                               Management            

                             6 Payments, Billing and Financial operations
                               Invoices              

                             7 Attendance and        Member visit
                               Check-In              management

                             8 Trainer and Staff     Staff profiles and
                               Management            assignments

                             9 Group Classes and     Class sessions and
                               Scheduling            bookings

                            10 Workout Plans and     Fitness planning and
                               Progress Tracking     progress

                            11 Gym MCP Server        Authorized tools for
                                                     AI integration

                            12 LangGraph Gym AI      Context-aware AI
                               Assistant             assistant

                            13 n8n Automation and    Automated operational
                               Notifications         workflows

                            14 Gym Admin Portal      Complete staff/owner
                                                     web experience

                            15 Member Portal         Member self-service
                                                     experience

                            16 End-to-End            Validated, deployable
                               Integration and       product
                               Release               
  ------------------------------------------------------------------------

**Execution rule:** Work through one sprint and its work packages at a
time. Validate each work package before moving on, and revisit
production-hardening details as the product approaches its release
milestones.
