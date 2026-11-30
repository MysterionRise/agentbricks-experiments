"""Render the copilot's agent.toml from its committed template.

``agent.template.toml`` names Genie Agents by title (``{{space:<title>}}``) and UC
functions by ``{{catalog}}.{{schema}}``. The rendered ``agent.toml`` holds the
workspace's Genie space ids (never hosts, tokens or user names) and is committed
for the demo workspace, because ``agentbricks deploy`` syncs only tracked files.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_SPACE = re.compile(r"\{\{space:([^}]+)\}\}")
_NAME = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class RenderError(LookupError):
    """A placeholder could not be resolved."""


def render_agent_toml(
    template: str, names: Mapping[str, str], resolve_space: Callable[[str], str | None]
) -> str:
    """Resolve every placeholder; an unknown name or a missing space raises."""

    def space(m: re.Match[str]) -> str:
        title = m.group(1).strip()
        space_id = resolve_space(title)
        if not space_id:
            msg = f"no Genie Agent titled {title!r} in this workspace"
            raise RenderError(msg)
        return space_id

    def name(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in names:
            msg = f"agent.template.toml uses undefined placeholder {{{{{key}}}}}"
            raise RenderError(msg)
        return names[key]

    return _NAME.sub(name, _SPACE.sub(space, template))
