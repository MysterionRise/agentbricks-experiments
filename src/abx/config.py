"""Settings for every abx command.

Everything is overridable from the environment with an ``ABX_`` prefix
(``ABX_CATALOG=dev_sandbox``), or from a local ``.env`` that is never committed.
The Asset Bundle passes the same values as job parameters, so a workspace run and
a laptop run resolve identical names.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from abx.packs import PackError
from abx.seed import RequestShape

if TYPE_CHECKING:
    from collections.abc import Mapping

    from abx.packs import Pack


class Settings(BaseSettings):
    """Names of every Unity Catalog and MLflow object the project touches."""

    model_config = SettingsConfigDict(env_prefix="ABX_", env_file=".env", extra="ignore")

    catalog: str = "abx_demo"
    schema_name: str = Field(default="halcyon", alias="ABX_SCHEMA")
    volume: str = "ka_data"

    ka_display_name: str = "halcyon-handbook-ka"
    ka_description: str = "Answers questions about the Halcyon Freight employee handbook."
    ka_instructions: str = (
        "You answer questions strictly from the Halcyon Freight handbook documents. "
        "Cite the document you used. If the handbook does not cover the question, say so "
        "plainly and do not guess."
    )

    # Prefix only: abx eval appends an 8-character hash of the seed content.
    eval_dataset: str = "handbook_eval"
    experiment_path: str = "/Shared/abx/handbook-ka"

    # Optional. The deployed endpoint name is read back from the assistant after
    # creation; set this only to evaluate an endpoint the project did not create.
    endpoint_name: str | None = None
    # Payload shape of the endpoint: Knowledge Assistants take a Responses-style
    # `input` list. Confirm with Playground → Get code; see docs/runbook.md.
    request_shape: RequestShape = "responses"

    # SQL warehouse for `abx cost`, data loads and the semantic layer. When the id is
    # not set, the warehouse is found by name, so no workspace id is committed.
    sql_warehouse_id: str | None = None
    warehouse_name: str = "abx-demo"
    # AI Search (Vector Search) endpoint for policy retrieval.
    search_endpoint: str = "abx-search"
    cost_window_days: int = 7

    # Deploy polling
    deploy_timeout_s: int = 1800
    deploy_poll_s: int = 20
    # Require each knowledge source's cutoff to be no older than the newest file.
    # Unverified on a workspace yet (docs/status.md); set false if the platform
    # leaves knowledge_cutoff_time unset and deploys time out.
    deploy_require_fresh_index: bool = True

    @property
    def schema_fqn(self) -> str:
        """``catalog.schema``."""
        return f"{self.catalog}.{self.schema_name}"

    @property
    def volume_path(self) -> str:
        """Root of the UC volume as a ``/Volumes`` path."""
        return f"/Volumes/{self.catalog}/{self.schema_name}/{self.volume}"

    @property
    def knowledge_path(self) -> str:
        """Folder the Knowledge Assistant ingests."""
        return f"{self.volume_path}/knowledge"

    @property
    def reports_path(self) -> str:
        """Folder the eval and cost jobs write their markdown report to."""
        return f"{self.volume_path}/reports"

    @property
    def eval_dataset_fqn(self) -> str:
        """Three-part name of the MLflow evaluation dataset in Unity Catalog."""
        return f"{self.schema_fqn}.{self.eval_dataset}"


def load_settings(pack: Pack | None = None, environ: Mapping[str, str] | None = None) -> Settings:
    """Settings with the pack's defaults applied under the environment.

    Precedence, highest first: ``ABX_*`` environment variables (and ``--set``,
    which writes them), the pack's ``[settings]`` table, the class defaults.
    A key in ``[settings]`` that is not a setting is a typo and raises.
    """
    env = os.environ if environ is None else environ
    known = set(Settings.model_fields) | {"schema"}
    overrides: dict[str, Any] = {}
    for key, value in (pack.settings if pack else {}).items():
        if key not in known:
            msg = f"pack {pack.name if pack else '?'}: unknown setting {key!r} in [settings]"
            raise PackError(msg)
        if f"ABX_{key.upper()}" in env:
            continue
        overrides["ABX_SCHEMA" if key in {"schema", "schema_name"} else key] = value
    return Settings(**overrides)
