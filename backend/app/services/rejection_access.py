from collections.abc import Callable
from typing import Any

from app.auth.authorization_contract import (
    AuthorizationPort,
    Principal,
    load_job_after_authorization,
)


def load_rejections_after_authorization(
    *,
    principal: Principal,
    job_id: str,
    authorization: AuthorizationPort,
    load_job: Callable[[str], Any | None],
    load_rejections: Callable[..., tuple[list[Any], int]],
    limit: int,
    offset: int,
) -> tuple[list[Any], int]:
    """Authorize job access before loading rejection rows or counts."""

    load_job_after_authorization(
        principal=principal,
        job_id=job_id,
        authorization=authorization,
        load_job=load_job,
    )

    return load_rejections(
        job_id=job_id,
        limit=limit,
        offset=offset,
    )