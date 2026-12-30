from fastapi import APIRouter, Depends, HTTPException, status

from apps.auth.service import PickAccount, auth_service
from apps.users.models import User
from apps.users.schemas import PickAccountRequest, UpdateProfileRequest
from core.middleware import verify_token

router = APIRouter(prefix="/api/v1/auth", tags=["You"])


@router.get("/me", response_model=User, summary="Your profile")
async def get_current_user(user: dict = Depends(verify_token)):
    return User.from_document(auth_service.current_user())


@router.patch("/me", response_model=User, summary="Change your display name",
              description="Only fields sent are changed; an empty name clears it.")
async def update_current_user(payload: UpdateProfileRequest, user: dict = Depends(verify_token)):
    return User.from_document(auth_service.update_profile(user["uid"], payload.model_dump(exclude_unset=True)))


# These don't use verify_token: they're what the app needs before an account is picked

@router.get("/accounts", summary="The accounts in the database, and which one is open",
            description="`current` is null when there are several and none is picked yet.")
async def list_accounts():
    try:
        current = auth_service.current_user()["uid"]
    except PickAccount:
        current = None
    return {"current": current, "accounts": auth_service.accounts()}


@router.put("/account", summary="Open this account from now on")
async def pick_account(payload: PickAccountRequest):
    if not auth_service.pick(payload.uid):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This account isn't there any more.")
    return {"current": payload.uid}


@router.delete("/account", summary="Ask which account to open again. No account is changed or deleted")
async def unpick_account():
    auth_service.unpick()
    return {"current": None}
