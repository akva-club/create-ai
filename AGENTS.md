# Project engineering rules

These rules apply to the entire repository, including existing implementation,
tests, fixtures, scripts, contracts, and documentation. Existing violations do not
establish acceptable patterns. Apply the same rules when reviewing or refactoring code.

## Mandatory Git synchronization

- Run `git pull` on the working branch before starting any edits and again after
  finishing the edits, before handing off the work.
- Resolve all conflicts from either pull. Preserve unrelated local changes and
  the intent of both sides. Complete the integration, run the relevant checks,
  and verify with `git status` that no conflicts remain.

## Language

- English is the only language for project content: identifiers, error messages,
  logs, comments, docstrings, documentation, tests, fixtures, templates, and UI copy.
- Ukrainian is permitted only when communicating directly with the author in chat.
  Do not put Ukrainian text from the conversation into repository files.
- Error codes and error messages must be English at every layer, including domain
  exceptions, validation errors, HTTP responses, and GraphQL errors.
- Do not maintain translated duplicates of messages or documentation.

## Project structure

- Keep code in the domain that owns its behavior: projects, briefs, creators,
  campaigns, outreach, research, videos, uploads, sessions, browser, jobs, or integrations.
- Each domain owns its models, services, input/output contracts, serialization,
  and API operations. Shared infrastructure belongs in `common` or `api` only
  when it has actual consumers across domains.
- Keep `backend/core/schema.py` limited to GraphQL composition and
  `backend/core/models.py` limited to Django model registration.
- Keep GraphQL types and resolvers in their domain modules. Keep SDL and TypeScript
  declarations organized by domain in `contracts/graphql/` and `contracts/types/`.
- Transport entrypoints map requests and responses. Domain services own business
  rules. Persistence and external integrations own their respective I/O.
- The supported runtime is Docker Compose with an ASGI web container, PostgreSQL,
  separate broker/frame Redis instances, an outbox dispatcher, a sandboxed Chromium
  worker, its public-only egress service, and an Nginx frontend image for deployment.
  Frontend and backend have independent image deployment workflows. Deployment
  workflows build and deliver images without running test suites.
  Do not reintroduce a parallel native
  runtime or alternate launcher. Keep Chromium sandboxing enabled and browser
  traffic confined to the validated egress boundary.

## Object-oriented design and SOLID

- Use cohesive objects to model business behavior, state, and dependency lifetimes.
  Keep deterministic transformations as small, typed functions where appropriate.
- Single responsibility: each class, module, and method has one clear reason to change.
- Open/closed: extend behavior through a meaningful interface or composition;
  avoid growing conditional dispatch and duplicated implementations.
- Liskov substitution: implementations preserve the interface's input, output,
  error, and side-effect guarantees. Do not hide unsupported behavior behind defaults.
- Interface segregation: expose small interfaces that match consumer needs.
  Do not require unrelated methods or dependencies.
- Dependency inversion: inject external dependencies into domain services through
  explicit, typed contracts. Keep vendor clients out of business logic.
- Prefer composition over inheritance. Use inheritance only for a valid behavioral
  relationship or a framework requirement.
- Avoid empty service classes, speculative abstraction layers, service locators,
  and inheritance added solely to imitate a design pattern.

## Reuse and object lifetimes

- Reuse existing domain objects, value objects, contracts, validators, and clients.
  Extend the owning abstraction before creating an overlapping implementation.
- Construct dependencies at an explicit composition boundary and reuse them for
  their intended request, operation, or application lifetime.
- Do not recreate clients or services inside loops or through repeated helper calls.
  Do not use global mutable objects to share request, user, transaction, or ORM state.
- Reuse is subject to ownership, thread safety, connection lifecycle, and transaction
  boundaries. Never reuse stale or user-specific state across unrelated requests.
- Do not duplicate DTOs, mappings, validation rules, constants, or business decisions
  across modules. Keep one owner and explicit consumers.

## Method signatures and clean I/O

- Every function and method must have explicit parameter and return type annotations,
  including `-> None` when applicable. Do not use `Any` to bypass a missing contract.
- Document each function and method with an English docstring describing its purpose
  and contract. State meaningful constraints, raised errors, and side effects.
- Use domain types, typed DTOs, dataclasses, protocols, or validation models for
  structured inputs and outputs. Keep arbitrary dictionaries at genuinely dynamic
  transport boundaries and normalize them before entering business logic.
- Make dependencies and side effects explicit. Do not hide network calls, database
  writes, filesystem access, or environment reads inside a transformation or property.
- Keep business calculations deterministic and independent of transport and storage.
  Pass required configuration and context explicitly.
- Validate external input at its owning boundary. Serialize public output through
  explicit contracts; never return raw provider responses or internal model state.
- Keep I/O bounded: define timeouts, resource limits, cleanup, and failure behavior.
  Do not perform external I/O or instantiate live clients at module import time.
- Use context managers for resources and short transactions for atomic changes.
  Never hold a database transaction across a network call.

## One flow, root-cause fixes, and errors

- Maintain exactly one supported execution flow for each operation. Remove the
  superseded implementation, configuration, routes, callers, tests, and documentation
  as part of replacing it.
- Do not leave legacy paths, compatibility branches, duplicate entrypoints, alternate
  launchers, or feature switches that preserve an obsolete implementation.
- Fix failures in the component that owns the broken behavior. Correct its contract,
  validation, configuration, or implementation instead of compensating downstream.
- Do not add proxy functions, pass-through service layers, dynamic import dispatch,
  or forwarding facades. A method must own meaningful behavior or a necessary,
  explicit transport-to-domain conversion.
- Remove fallbacks that mask broken integrations or invalid state. Do not substitute
  templates, mock results, empty collections, defaults, or another provider for a
  failed operation. Test doubles belong only in tests.
- Required dependencies must be configured and available. Report missing or failed
  dependencies with an explicit, typed error; never manufacture a successful result.
- Catch only errors the current boundary can meaningfully handle. Preserve the cause
  for diagnostics, sanitize public responses, and never expose secrets or internals.
- Do not use broad exception handling, silent retries, or guessed values to make a
  failing operation appear stable. Expected optional input must be part of the contract.

## Naming and repository hygiene

- Name modules, classes, methods, and tests after product behavior and domain concepts.
- Remove contributor numbers, delivery-stage labels, task assignments, agent ownership
  markers, temporary handoff notes, and unrelated work history from project artifacts.
- Keep documentation focused on the current architecture, supported operations,
  configuration, and maintenance. Delete obsolete instructions instead of archiving
  another competing description of the current flow.
- Keep comments limited to intent, constraints, or decisions that the code cannot
  express clearly. Remove commented-out code, abandoned paths, dead imports, unused
  dependencies, and placeholder implementations.

## Data integrity and verification

- Preserve ownership checks, session authentication, CSRF enforcement, public-field
  allowlists, resource limits, and database constraints during refactoring.
- Use integer minor units for money. Keep revisions and historical relationships
  consistent. Acquire a long-operation lock once at the owning entrypoint.
- Never silently change persistent data or public API contracts. Make intentional
  changes explicit through migrations, contracts, documentation, and affected callers.
- Test meaningful behavior, failure cases, access control, and concurrency invariants.
  Reproduce a defect with a regression test when appropriate and verify the root fix.
- Acceptance and integration verification must use real HTTP requests against a running
  application and its actual configured services. Do not present unit-test substitutes
  as successful live verification. Keep isolated regression tests distinct from live checks.
- Use explicitly isolated databases for destructive account and persistence scenarios.
  Live checks against an existing application must not create accounts or write records
  implicitly. Do not spend provider credits or trigger inference without explicit scope.
- Run checks appropriate to the change. For backend changes, use the relevant suite
  and the following project checks:

```bash
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py makemigrations --check --dry-run
docker compose exec -T web python manage.py test backend.core.tests --noinput
docker compose exec -T web python -m scripts.check_live
uv run ruff check .
uv run ruff format --check .
uv run python scripts/check_quality.py
uv lock --check
```

- Rebuild the web image before validating changed application code inside a container.
  Validate TypeScript contracts when changing their declarations or exports.
- Finish changes with one coherent implementation, updated callers and documentation,
  passing relevant checks, and no new language or architecture violations.
