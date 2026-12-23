"""Operator-managed provider profiles kept outside the consumer tool inputs."""

import json
import os
import stat
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, TypeAdapter

from model_pool_mcp.compute.contracts import Contract, OpaqueId


class Profile(Contract):
    provider: Literal["google-colab", "modal"]
    project_or_workspace: Annotated[str, Field(min_length=1, max_length=128)]
    credentials_file: Path


class ModalCredentials(Contract):
    token_id: SecretStr
    token_secret: SecretStr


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
