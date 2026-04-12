"""Settings REST routes — CRUD for user profile credentials.

Provides endpoints for the frontend settings panel to read and update
the user's CAS and email account credentials.  Passwords are encrypted
at rest; they are **never** returned via the API — only a boolean flag
indicates whether a password has been configured.
"""

from fastapi import APIRouter, Depends, HTTPException

from agent_core.api.dependencies import get_profile_store
from agent_core.logging_utils import get_logger
from agent_core.models.settings import UpdateProfileRequest, UserProfileResponse
from agent_core.persistence.profile_store import ProfileStore

logger = get_logger("api.settings")

router = APIRouter(prefix="/settings", tags=["settings"])

# ---------- Error messages ----------

_ERR_UPDATE_FAILED = "Failed to update settings"
_ERR_RESET_FAILED = "Failed to reset settings"


@router.get("", response_model=UserProfileResponse)
async def get_settings(
    store: ProfileStore = Depends(get_profile_store),
) -> UserProfileResponse:
    """Return the current user profile settings.

    Passwords are **not** returned — only a boolean flag indicates
    whether a password has been configured.

    Args:
        store: Injected ProfileStore.

    Returns:
        Sanitised :class:`~agent_core.models.settings.UserProfileResponse`.
    """
    record = await store.get_profile()
    return UserProfileResponse(
        cas_account=record.cas_account,
        cas_password_is_set=bool(record.cas_password_encrypted),
        email_account=record.email_account,
        email_password_is_set=bool(record.email_password_encrypted),
    )


@router.put("", response_model=UserProfileResponse)
async def update_settings(
    request: UpdateProfileRequest,
    store: ProfileStore = Depends(get_profile_store),
) -> UserProfileResponse:
    """Update user profile settings.

    Only non-``None`` fields in the request body are modified.  Supplied
    passwords are encrypted before storage and never echoed back.

    Args:
        request: Partial update request with plaintext credentials.
        store: Injected ProfileStore.

    Returns:
        Sanitised :class:`~agent_core.models.settings.UserProfileResponse`
        reflecting the post-update state.

    Raises:
        HTTPException: 500 if the update fails unexpectedly.
    """
    try:
        updated = await store.update_profile(
            cas_account=request.cas_account,
            cas_password=request.cas_password,
            email_account=request.email_account,
            email_password=request.email_password,
        )
    except Exception as exc:
        logger.exception("Failed to update settings: %s", exc)
        raise HTTPException(status_code=500, detail=_ERR_UPDATE_FAILED) from exc

    return UserProfileResponse(
        cas_account=updated.cas_account,
        cas_password_is_set=bool(updated.cas_password_encrypted),
        email_account=updated.email_account,
        email_password_is_set=bool(updated.email_password_encrypted),
    )


@router.delete("", response_model=UserProfileResponse)
async def reset_settings(
    store: ProfileStore = Depends(get_profile_store),
) -> UserProfileResponse:
    """Reset the user profile to an empty state.

    Clears all stored credentials (CAS and email) so the user can
    start fresh.

    Args:
        store: Injected ProfileStore.

    Returns:
        Sanitised :class:`~agent_core.models.settings.UserProfileResponse`
        reflecting the cleared state.

    Raises:
        HTTPException: 500 if the reset fails unexpectedly.
    """
    try:
        record = await store.reset_profile()
    except Exception as exc:
        logger.exception("Failed to reset settings: %s", exc)
        raise HTTPException(status_code=500, detail=_ERR_RESET_FAILED) from exc

    return UserProfileResponse(
        cas_account=record.cas_account,
        cas_password_is_set=bool(record.cas_password_encrypted),
        email_account=record.email_account,
        email_password_is_set=bool(record.email_password_encrypted),
    )
