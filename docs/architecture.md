# Architecture

The system is split into four deployable concerns:

- `frontend`: React application for the public site and authenticated portals.
- `backend`: FastAPI REST API with authentication, authorization, validation, upload checks, and audit logging.
- `database`: PostgreSQL migrations and seed data.
- `docs`: operational and security documentation.

The frontend never owns authorization decisions. It shows role-appropriate navigation, then the API enforces user, class, child, and teacher assignment boundaries server-side.

Arabic is the default language. Direction is derived from the active locale and applied at the document root so navigation, tables, forms, dashboards, and icons can adapt consistently.

The 3D layer is isolated in `frontend/src/three`. Public pages work without WebGL.
