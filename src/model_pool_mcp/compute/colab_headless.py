"""Reviewed dry-run request shapes for a single owned Colab Free T4 lease."""

from typing import Literal
from uuid import uuid4

from pydantic import UUID4

from .contracts import Contract

T4_KEY = {"variant": "VARIANT_GPU", "accelerator": "T4", "shape": "SHAPE_STANDARD"}


def lifecycle_tools():
    return (
        "create_runtime",
        "create_session",
        "execute_code",
        "get_runtime",
        "delete_runtime",
    )


class ColabT4Plan(Contract):
    """Stable intent IDs for a fixture. The plan itself cannot invoke a provider."""

    request_id: UUID4
    execution_id: UUID4

    @classmethod
    def from_readiness(cls, readiness):
        if (
            readiness.get("status") != "eligible-t4-observed"
            or readiness.get("standard_t4_spec") != T4_KEY
        ):
            raise ValueError("Current standard T4 eligibility was not verified")
        return cls(request_id=uuid4(), execution_id=uuid4())

    @property
    def runtime_id(self):
        return "model-pool-" + self.request_id.hex

    @property
    def runtime_name(self):
        return "runtimes/" + self.runtime_id

    def create_arguments(self):
        return {
            "runtimeId": self.runtime_id,
            "requestId": str(self.request_id),
            "runtime": {"runtimeSpec": T4_KEY.copy()},
        }

    def owned_assignment(self, create_result):
        """Accept evidence from this plan's own successful create response."""
        if (
            create_result.get("name") != self.runtime_name
            or create_result.get("runtimeSpec") != T4_KEY
        ):
            raise ValueError(
                "Provider response did not confirm the planned runtime and spec"
            )
        return OwnedColabT4(plan=self)


class OwnedColabT4(Contract):
    """Requests derived from one verified, job-owned assignment."""

    plan: ColabT4Plan

    @property
    def session_id(self):
        return "model-pool-" + self.plan.request_id.hex

    def create_session_arguments(self):
        return {
            "parent": self.plan.runtime_name,
            "sessionId": self.session_id,
        }

    def execution_identity(self, session_result):
        session = f"{self.plan.runtime_name}/sessions/{self.session_id}"
        if session_result.get("name") != session:
            raise ValueError("The kernel session does not match the owned runtime")
        return {"session": session, "executionId": str(self.plan.execution_id)}

    def delete_arguments(self):
        return {"name": self.plan.runtime_name, "allowMissing": True}

    def release_confirmation(
        self,
        lookup_name: str,
        lookup_status: Literal["not-found", "present", "unknown"],
    ):
        if lookup_name != self.plan.runtime_name:
            raise ValueError("Release evidence is for a different runtime")
        return lookup_status == "not-found"
