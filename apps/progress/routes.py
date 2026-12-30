from typing import Optional

from fastapi import APIRouter, Depends, Query

from apps.progress import service
from core.middleware import verify_token

router = APIRouter(prefix="/api/v1/progress", tags=["Progress"])


@router.get("/today", summary="Your day streak and today's goals")
async def get_today(tz: Optional[str] = Query(None, max_length=64, description="IANA timezone, e.g. Asia/Yangon"),
                    user: dict = Depends(verify_token)):
    return service.today(user["uid"], tz)
