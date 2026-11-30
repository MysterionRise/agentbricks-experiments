"""Create or update a Genie Agent from a compiled space. Thin over ``w.genie``.

The title is the identity, as the display name is for the Knowledge Assistant:
deploying twice yields one space. ``remote_space`` reads the workspace copy back
so ``diff_spaces`` can show edits made in the UI that are not in git.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.dashboards import GenieSpace

    from abx.genie.spec import CompiledSpace

log = logging.getLogger(__name__)


def find_space(w: WorkspaceClient, title: str) -> GenieSpace | None:
    """The space with this title, across every page of the listing."""
    token: str | None = None
    while True:
        page = w.genie.list_spaces(page_size=100, page_token=token)
        for space in page.spaces or []:
            if space.title == title:
                return space
        token = page.next_page_token
        if not token:
            return None


def deploy_space(w: WorkspaceClient, warehouse_id: str, compiled: CompiledSpace) -> str:
    """Update the space with this title, or create it; return its id."""
    w.workspace.mkdirs(compiled.parent_path)
    existing = find_space(w, compiled.title)
    if existing is not None and existing.space_id:
        w.genie.update_space(
            existing.space_id,
            title=compiled.title,
            description=compiled.description,
            serialized_space=compiled.serialized,
            warehouse_id=warehouse_id,
        )
        log.info("updated Genie Agent %r (%s)", compiled.title, existing.space_id)
        return existing.space_id
    created = w.genie.create_space(
        warehouse_id,
        compiled.serialized,
        title=compiled.title,
        description=compiled.description,
        parent_path=compiled.parent_path,
    )
    if not created.space_id:
        msg = f"create_space returned no space_id for {compiled.title!r}"
        raise RuntimeError(msg)
    log.info("created Genie Agent %r (%s)", compiled.title, created.space_id)
    return created.space_id


def remote_space(w: WorkspaceClient, space_id: str) -> dict[str, Any]:
    """The workspace copy of the space as a dict."""
    space = w.genie.get_space(space_id, include_serialized_space=True)
    parsed: dict[str, Any] = json.loads(space.serialized_space or "{}")
    return parsed
