# Security

Implemented controls:

- Bcrypt password hashing
- JWT access and refresh tokens
- Role-based access control
- Server-side ownership checks for students, parents, and teachers
- Pydantic validation for request bodies
- SQLAlchemy parameterized queries
- Rate limiting middleware
- Secure response headers
- CORS allow-listing
- Upload extension and size validation
- Audit logs for sensitive actions

Never commit real database credentials, JWT secrets, SMTP credentials, or private student information.
