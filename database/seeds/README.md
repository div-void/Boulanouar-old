# Seeds

Backend seed data lives in `backend/app/db/seed.py` so it can reuse SQLAlchemy models and password hashing.

The baseline seed creates only system data (roles, site identity, activity
categories, subjects, academic year, levels, branches, and one class per
level). It does not create demo accounts or fake institutional content.

The public fallback images are real local institution assets:

- `/images/1787310111306~2.png.jpg` — school courtyard
- `/images/2026-10-31_15-08-13_471.jpg` — main entrance and official sign
