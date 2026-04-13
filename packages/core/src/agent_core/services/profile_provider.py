"""Shared profile service provider — single source for the ProfileService singleton.

Both the REST API layer (via ``dependencies.py``) and the LLM Tool layer
import from here, so that business logic is never duplicated.

The provider lazily constructs a :class:`ProfileService` backed by a
:class:`ProfileStore`.
"""

from agent_core.logging_utils import get_logger
from agent_core.persistence.profile_store import ProfileStore
from agent_core.services.profile_service import ProfileService

logger = get_logger("persistence.profile_provider")

# ---------------------------------------------------------------------------
# Module-level singletons (initialised lazily)
# ---------------------------------------------------------------------------
_profile_store: ProfileStore | None = None
_profile_service: ProfileService | None = None


async def get_profile_store() -> ProfileStore:
    """Return (and lazily initialise) the profile store singleton."""
    global _profile_store
    if _profile_store is not None:
        return _profile_store

    # Reuse the API-level singleton when running under FastAPI lifespan.
    try:
        from agent_core.api.dependencies import (
            get_profile_store as _get_api_profile_store,
        )

        _profile_store = _get_api_profile_store()
        return _profile_store
    except RuntimeError:
        pass

    if _profile_store is None:
        try:
            from agent_core.config import AgentConfig

            cfg = AgentConfig.from_env()
            # Use the same DB file as settings/profile persistence.
            db_path = cfg.db_path
        except Exception:
            db_path = ":memory:"
        _profile_store = ProfileStore(db_path)
        await _profile_store.initialize()
    return _profile_store


async def get_profile_service() -> ProfileService:
    """Return (and lazily initialise) the profile service singleton."""
    global _profile_service

    # Reuse the API-level singleton when running under FastAPI lifespan.
    try:
        from agent_core.api.dependencies import (
            get_profile_service as _get_api_profile_service,
        )

        return _get_api_profile_service()
    except RuntimeError:
        pass

    if _profile_service is not None:
        return _profile_service

    store = await get_profile_store()
    _profile_service = ProfileService(store)
    return _profile_service


async def set_profile_store(store: ProfileStore | None) -> None:
    """Replace or clear the module-level profile store (used by DI / tests)."""
    global _profile_store, _profile_service
    _profile_store = store
    _profile_service = None


async def set_profile_service(service: ProfileService | None) -> None:
    """Replace or clear the module-level profile service (used by DI / tests)."""
    global _profile_service
    _profile_service = service
