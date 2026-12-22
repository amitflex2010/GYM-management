"""Version 1 of the REST API. Module routers are included here."""

from fastapi import APIRouter, Depends

from app.api.deps import reject_cross_site_requests
from app.api.v1 import (
    agents,
    assistant,
    attendance,
    auth,
    billing,
    classes,
    configuration,
    gyms,
    members,
    memberships,
    meta,
    mobile,
    notifications,
    platform,
    portal,
    staff,
    workouts,
)

router = APIRouter(prefix="/api/v1", dependencies=[Depends(reject_cross_site_requests)])
for module in (
    meta,
    auth,
    platform,
    gyms,
    configuration,
    members,
    memberships,
    billing,
    attendance,
    staff,
    classes,
    workouts,
    agents,
    assistant,
    notifications,
    portal,
    mobile,
):
    router.include_router(module.router)
