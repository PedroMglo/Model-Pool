"""Operator-managed provider profiles kept outside the consumer tool inputs."""

import json
import os
import stat
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, SecretStr, StrictBool, TypeAdapter

from model_pool_mcp.compute.account_evidence import observation_is_fresh
from model_pool_mcp.compute.colab_headless import ColabProfile
from model_pool_mcp.compute.contracts import Contract, OpaqueId, Slug, utcnow


class Profile(Contract):
    provider: Literal["google-colab", "modal"]
    project_or_workspace: Annotated[str, Field(min_length=1, max_length=128)]
    credentials_file: Path


class ModalCredentials(Contract):
    token_id: SecretStr
    token_secret: SecretStr


class ColabBillingApproval(Contract):
    schema_version: Literal[1]
    account: OpaqueId
    credential_scope: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    source: Literal["operator-verified-google-cloud-billing"]
    billing_disabled: StrictBool
    observed_at: AwareDatetime
    resource: ColabProfile
    workloads: Annotated[tuple[Slug, ...], Field(min_length=1, max_length=16)]


def private_json(path):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(Path(path).expanduser(), flags), "rb") as source:
        info = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size > 65_536
        ):
            raise ValueError("Expected a small private account file")
        raw = source.read(65_537)
    if len(raw) > 65_536:
        raise ValueError("Account file exceeds the size limit")
    try:
        return json.loads(raw)
    except ValueError:
        raise ValueError("Account file is not valid JSON") from None


def profiles():
    path = os.environ.get("HPC_ACCOUNT_PROFILES")
    if not path:
        return {}
    try:
        return TypeAdapter(dict[OpaqueId, Profile]).validate_python(private_json(path))
    except ValueError:
        raise ValueError("Invalid HPC account profiles") from None


def profile(alias):
    return profiles().get(alias)


def check_colab_approval(account, credential_scope, resource, workload):
    path = os.environ.get("HPC_COLAB_BILLING_EVIDENCE")
    if path and workload.visibility in {"public", "synthetic"}:
        try:
            approvals = TypeAdapter(
                Annotated[tuple[ColabBillingApproval, ...], Field(max_length=32)]
            ).validate_python(private_json(path))
        except (OSError, ValueError):
            raise ValueError("Invalid private Colab billing evidence") from None
        now = utcnow()
        matching = [
            approval
            for approval in approvals
            if approval.account == account
            and approval.credential_scope == credential_scope
            and approval.resource == resource
        ]
        if len(matching) == 1:
            (approval,) = matching
            if (
                approval.billing_disabled
                and workload.workload_class in approval.workloads
                and observation_is_fresh(approval.observed_at, now)
            ):
                return
    raise ValueError("Fresh disabled-billing and workload approval required for Colab")


@asynccontextmanager
async def modal_client(modal, configured):
    if configured is None:
        yield None
        return
    try:
        credential = ModalCredentials.model_validate(
            private_json(configured.credentials_file)
        )
    except ValueError:
        raise ValueError("Invalid private Modal credentials") from None
    client = await modal.Client.from_credentials.aio(
        credential.token_id.get_secret_value(),
        credential.token_secret.get_secret_value(),
    )
    try:
        yield client
    finally:
        await client.close.aio()
