from fastapi import APIRouter

from app.api.routes import academic, admin, admin_materials, auth, certificates, content, invitations, manager, materials, media, mfa, notifications, public, students, teachers, users, parents

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(mfa.router)
api_router.include_router(public.router)
api_router.include_router(admin.router)
api_router.include_router(admin_materials.router)
api_router.include_router(academic.router)
api_router.include_router(manager.router)
api_router.include_router(students.router)
api_router.include_router(teachers.router)
api_router.include_router(materials.router)
api_router.include_router(parents.router)
api_router.include_router(notifications.router)
api_router.include_router(content.router)
api_router.include_router(media.router)
api_router.include_router(invitations.router)
# The users router owns the root-level dynamic path /api/{user_id}; it must
# be registered LAST so it can never shadow the single-segment static routes
# (/api/notifications, /api/invitations, ...) of the routers above. The
# prefixed /api/users/* management routes are static-path and register first.
api_router.include_router(certificates.router)
api_router.include_router(users.admin_router)
api_router.include_router(users.router)
