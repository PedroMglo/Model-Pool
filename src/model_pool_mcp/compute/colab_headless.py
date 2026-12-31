"""Reviewed request shapes for one owned Colab Free pilot lease."""

from typing import Literal
from uuid import uuid4

from pydantic import UUID4

from .contracts import Contract

T4_KEY = {"variant": "VARIANT_GPU", "accelerator": "T4", "shape": "SHAPE_STANDARD"}
TPU_V5E1_KEY = {
    "variant": "VARIANT_TPU",
    "accelerator": "V5E1",
    "shape": "SHAPE_STANDARD",
}
ColabProfile = Literal["t4", "tpu-v5e1"]


def lifecycle_tools():
    return (
        "create_runtime",
        "create_session",
        "execute_code",
        "get_runtime",
        "delete_runtime",
    )


class ColabPilotPlan(Contract):
    """Stable intent IDs for a fixture. The plan itself cannot invoke a provider."""

    request_id: UUID4
    execution_id: UUID4
    profile: ColabProfile = "t4"

    @classmethod
    def from_readiness(cls, readiness, *, profile: ColabProfile = "t4"):
        plan = cls(request_id=uuid4(), execution_id=uuid4(), profile=profile)
        plan.check_readiness(readiness)
        return plan

    def check_readiness(self, readiness):
        profile = self.profile
        expected_spec = (
            "standard_t4_spec" if profile == "t4" else "standard_tpu_v5e1_spec"
        )
        if (
            readiness.get("status") != f"eligible-{profile}-observed"
            or readiness.get(expected_spec) != self.runtime_spec
        ):
            raise ValueError(f"Current standard {profile} eligibility was not verified")

    @property
    def runtime_spec(self):
        return T4_KEY if self.profile == "t4" else TPU_V5E1_KEY

    @property
    def resource_id(self):
        return "nvidia-t4" if self.profile == "t4" else "tpu-v5e-1"

    @property
    def allocation_timeout(self):
        return 150 if self.profile == "tpu-v5e1" else 100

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
            "runtime": {"runtimeSpec": self.runtime_spec.copy()},
        }

    def owned_assignment(self, create_result):
        """Accept evidence from this plan's own successful create response."""
        if (
            create_result.get("name") != self.runtime_name
            or create_result.get("runtimeSpec") != self.runtime_spec
        ):
            raise ValueError(
                "Provider response did not confirm the planned runtime and spec"
            )
        return OwnedColabRuntime(plan=self)


ColabT4Plan = ColabPilotPlan


class OwnedColabRuntime(Contract):
    """Requests derived from one verified, job-owned assignment."""

    plan: ColabPilotPlan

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
