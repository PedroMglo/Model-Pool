"""Read-only qualification of official external compute MCP interfaces."""

import argparse
import asyncio
import json
import os
import re
import sys
from contextlib import asynccontextmanager
from datetime import datetime

from httpx import HTTPStatusError, TransportError
from mcp import ClientSession, types
from mcp.client.streamable_http import streamablehttp_client
from mcp.shared.exceptions import McpError
from pydantic import ValidationError

from .account_evidence import observation_is_fresh
from .colab_headless import T4_KEY, TPU_V5E1_KEY, ColabProfile, lifecycle_tools
from .contracts import utcnow
from .provider_profiles import profile_for

ENDPOINTS = {
    "kaggle": "https://www.kaggle.com/mcp",
    "google-colab": "https://colaboratory.googleapis.com/mcp",
}
ACCOUNT_TOOLS = {
    "kaggle": ("get_accelerator_quota",),
    "google-colab": ("get_subscription", "list_runtime_specs"),
}
LIFECYCLE_TOOLS = {
    "authorize",
    "get_accelerator_quota",
    "get_notebook_info",
    "get_notebook_session_status",
    "list_notebook_session_output",
    "download_notebook_output",
    "save_notebook",
    "create_notebook_session",
    "cancel_notebook_session",
    "get_operation",
    "get_long_running_operation",
    "get_notebook_session_operation",
    "get_subscription",
    "list_runtime_specs",
    "list_runtimes",
    "get_runtime",
    "create_runtime",
    "create_session",
    "delete_session",
    "list_sessions",
    "execute_code",
    "delete_runtime",
}
TOKEN_ENV = {
    "kaggle": "KAGGLE_API_TOKEN",
    "google-colab": "MODEL_POOL_COLAB_ACCESS_TOKEN",
}
GOOGLE_PROJECT = re.compile(r"(?:[a-z][a-z0-9-]{4,28}[a-z0-9]|[0-9]{1,20})")


class KaggleReadResult(types.Result):
    """Kaggle's lab discovery tools can return a single object as content."""

    content: list[types.TextContent] | types.TextContent | str | None = None
    structuredContent: dict | None = None
    isError: bool = False


def _endpoint(provider_id):
    profile = profile_for(provider_id)
    reference = {
        "kaggle": ENDPOINTS["kaggle"],
        "google-colab": "https://developers.google.com/colab/api/reference/mcp",
    }[provider_id]
    if not any(
        item["kind"] == "mcp" and item["reference"] == reference
        for item in profile["interfaces"]
    ):
        raise ValueError("Missing official MCP reference in the provider declaration")
    return ENDPOINTS[provider_id]


def _request_fields(schema):
    request = schema.get("properties", {}).get("request", {})
    reference = request.get("$ref", "")
    if reference.startswith("#/$defs/"):
        request = schema.get("$defs", {}).get(reference.removeprefix("#/$defs/"), {})
    return {
        "properties": sorted(request.get("properties", {})),
        "required": sorted(request.get("required", [])),
    }


async def describe_tools(session, provider_id="kaggle"):
    info = await session.initialize()
    found = {}
    discovery = set()
    seen = set()
    cursor = None
    for _ in range(10):
        page = await session.list_tools(cursor=cursor)
        for tool in page.tools:
            if re.fullmatch(r"[a-z][a-z0-9_]{0,80}", tool.name) and any(
                word in tool.name
                for word in (
                    "quota",
                    "accelerator",
                    "operation",
                    "availability",
                    "runtime",
                )
            ):
                discovery.add(tool.name)
            if tool.name in LIFECYCLE_TOOLS:
                found[tool.name] = {
                    "properties": sorted(tool.inputSchema.get("properties", {})),
                    "required": sorted(tool.inputSchema.get("required", [])),
                    "request": _request_fields(tool.inputSchema),
                }
        cursor = page.nextCursor
        if not cursor:
            return {
                "provider_id": provider_id,
                "source": "official_mcp",
                "access": "public-tool-catalogue",
                "protocol_version": info.protocolVersion,
                "tools": found,
                "discovery_tool_candidates": sorted(discovery),
            }
        if cursor in seen:
            break
        seen.add(cursor)
    raise RuntimeError("Tool catalogue pagination did not complete")


def _tool_payload(result):
    if result.structuredContent is not None:
        return result.structuredContent
    content = result.content
    if isinstance(content, list):
        if len(content) != 1:
            return None
        content = content[0]
    if isinstance(content, types.TextContent):
        content = content.text
    if not isinstance(content, str) or len(content) > 16000:
        return None
    try:
        return json.loads(content)
    except ValueError:
        return content


def _provider_error(payload):
    # Return stable classifications. Provider text can contain account names or URLs.
    text = json.dumps(payload, default=str)[:16000].lower()
    categories = {
        "permission-denied": (
            "permission_denied",
            "permission denied",
            "forbidden",
            "insufficient scope",
        ),
        "authentication-required": (
            "unauthenticated",
            "unauthorized",
            "not authenticated",
            "authenticate first",
            "access token",
        ),
        "request-invalid": (
            "invalid_argument",
            "invalid argument",
            "invalid request",
            "required field",
        ),
        "rate-limited": ("resource_exhausted", "too many requests", "rate limit"),
        "temporarily-unavailable": (
            "unavailable",
            "deadline_exceeded",
            "timed out",
            "try again",
        ),
        "provider-internal-error": (
            "internal server error",
            "internal_error",
            "unknown error",
        ),
    }
    for reason, markers in categories.items():
        if any(marker in text for marker in markers):
            return reason
    return "unclassified-provider-error"


def _failure(exc):
    if isinstance(exc, BaseExceptionGroup):
        errors = [_failure(item) for item in exc.exceptions]
        for information in errors:
            if information["stage"] != "local-client":
                return information
        return errors[0]
    if isinstance(exc, HTTPStatusError):
        result = {"stage": "http", "status_code": exc.response.status_code}
        challenge = exc.response.headers.get("WWW-Authenticate", "").lower()
        if "insufficient_scope" in challenge:
            result["reason"] = "insufficient-oauth-scope"
        if exc.response.status_code == 401 and "reason" not in result:
            result["reason"] = "authentication-required"
        return result
    if isinstance(exc, TransportError):
        return {"stage": "transport", "reason": type(exc).__name__}
    if isinstance(exc, TimeoutError):
        return {"stage": "timeout"}
    if isinstance(exc, ValidationError):
        return {"stage": "protocol", "reason": "invalid-response"}
    if isinstance(exc, McpError):
        return {
            "stage": "json-rpc",
            "code": exc.error.code,
            "reason": _provider_error(exc.error.message),
        }
    return {"stage": "local-client", "reason": type(exc).__name__}


_SCOPE_NAMES = {
    "gpu": "gpu-weekly",
    "accelerator_gpu": "gpu-weekly",
    "gpu-weekly": "gpu-weekly",
    "tpu": "tpu-weekly",
    "accelerator_tpu": "tpu-weekly",
    "tpu-weekly": "tpu-weekly",
}
_QUOTA_FIELDS = {
    "limitSeconds": "limit_seconds",
    "usedSeconds": "used_seconds",
    "remainingSeconds": "remaining_seconds",
    "quotaSeconds": "limit_seconds",
}


def _kaggle_quota(payload):
    if isinstance(payload, dict) and isinstance(payload.get("quotas"), list):
        payload = payload["quotas"]
    if isinstance(payload, dict):
        payload = [
            {"scope": key, **entry}
            for key, entry in payload.items()
            if key.lower() in _SCOPE_NAMES and isinstance(entry, dict)
        ]
    if not isinstance(payload, list):
        return {}
    quotas = {}
    ambiguous = set()
    for entry in payload[:32]:
        if not isinstance(entry, dict):
            continue
        label = entry.get("acceleratorType") or entry.get("scope")
        scope = _SCOPE_NAMES.get(label.lower()) if isinstance(label, str) else None
        if not scope:
            continue
        values = {}
        for source, field in _QUOTA_FIELDS.items():
            value = entry.get(source)
            if type(value) is int and value >= 0:
                if field in values and values[field] != value:
                    ambiguous.add(scope)
                values[field] = value
        limit = values.get("limit_seconds")
        if limit is not None and any(
            values.get(field, 0) > limit
            for field in ("used_seconds", "remaining_seconds")
        ):
            ambiguous.add(scope)
        if scope in quotas:
            ambiguous.add(scope)
        if values:
            quotas[scope] = values
    return {scope: entry for scope, entry in quotas.items() if scope not in ambiguous}


def _subscription(payload):
    value = (
        payload.get("subscriptionTier") or payload.get("tier")
        if isinstance(payload, dict)
        else None
    )
    if isinstance(value, str):
        tier = value.lower().removeprefix("subscription_tier_").replace("_", "-")
        if tier in ("free", "pro", "pro-plus"):
            return tier
    return None


def _specs(payload):
    entries = payload.get("runtimeSpecs") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return None
    eligible_t4 = {}
    eligible_tpu = False
    for item in entries:
        if not isinstance(item, dict) or item.get("eligible") is not True:
            continue
        key = item.get("key")
        if key == TPU_V5E1_KEY:
            eligible_tpu = True
        if (
            isinstance(key, dict)
            and key.get("variant") == "VARIANT_GPU"
            and key.get("accelerator") == "T4"
            and key.get("shape") in ("SHAPE_STANDARD", "SHAPE_HIGHMEM")
        ):
            eligible_t4[key["shape"]] = {
                field: key[field] for field in ("variant", "accelerator", "shape")
            }
    return {
        "catalogued": len(entries),
        "eligible": sum(
            item.get("eligible") is True for item in entries if isinstance(item, dict)
        ),
        "ineligible": sum(
            item.get("eligible") is False for item in entries if isinstance(item, dict)
        ),
        "eligible_t4": [eligible_t4[shape] for shape in sorted(eligible_t4)],
        **({"eligible_tpu_v5e1": TPU_V5E1_KEY.copy()} if eligible_tpu else {}),
    }


async def _kaggle_call(session, name):
    args = {"request": {}} if name == "get_accelerator_quota" else {}
    if name not in ("authorize", "get_accelerator_quota"):
        raise ValueError("Tool outside Kaggle's read-only qualification path")
    return await session.send_request(
        types.ClientRequest(
            types.CallToolRequest(
                params=types.CallToolRequestParams(name=name, arguments=args)
            )
        ),
        KaggleReadResult,
    )


async def account_evidence(session, provider_id, advertised):
    observations = []
    for name in ACCOUNT_TOOLS[provider_id]:
        observation = {"tool": name, "observed_at": utcnow().isoformat()}
        if name not in advertised:
            observations.append({**observation, "status": "tool-missing"})
            continue
        try:
            result = (
                await _kaggle_call(session, name)
                if provider_id == "kaggle"
                else await session.call_tool(name, {})
            )
        except Exception as exc:  # noqa: BLE001 - report only sanitized provider failures
            observations.append({**observation, "status": "failed", **_failure(exc)})
            continue
        payload = _tool_payload(result)
        if result.isError:
            observations.append(
                {
                    **observation,
                    "status": "failed",
                    "stage": "provider-tool",
                    "reason": _provider_error(payload),
                }
            )
            continue
        if name == "get_accelerator_quota":
            facts = _kaggle_quota(payload)
        elif name == "get_subscription":
            facts = _subscription(payload)
        else:
            facts = _specs(payload)
        observations.append(
            {
                **observation,
                "status": "observed" if facts else "unresolved",
                "facts": facts or None,
            }
        )
    return observations


def kaggle_t4_readiness(summary):
    """Project the official quota and exact-session gaps without a mutation."""
    quota = next(
        (
            row
            for row in summary.get("observations", ())
            if row["tool"] == "get_accelerator_quota"
        ),
        {},
    )
    remaining = ((quota.get("facts") or {}).get("gpu-weekly") or {}).get(
        "remaining_seconds"
    )
    return {
        "resource": "nvidia-t4-x2",
        "gpu_quota_status": quota.get("status", "authentication-required"),
        "gpu_remaining_seconds": remaining,
        "exact_request_session_correlation": "unverified",
        "terminal_release_confirmation": "unverified",
        "pilot_ready": False,
        "pending": [
            *(["positive-authenticated-gpu-quota"] if not remaining else []),
            "exact-request-to-session-correlation",
            "queue-and-terminal-release-evidence",
        ],
    }


def colab_remote_readiness(summary, *, profile: ColabProfile = "t4", as_of=None):
    names = set(lifecycle_tools())
    advertised = set(summary["tools"])
    observations = {item["tool"]: item for item in summary.get("observations", [])}
    subscription = observations.get("get_subscription", {})
    specs = observations.get("list_runtime_specs", {})
    facts = specs.get("facts") or {}
    as_of = as_of or utcnow()

    def fresh(observation):
        try:
            stamp = datetime.fromisoformat(observation["observed_at"])
        except (KeyError, TypeError, ValueError):
            return False
        return observation_is_fresh(stamp, as_of)

    if profile == "t4":
        standard = T4_KEY if T4_KEY in facts.get("eligible_t4", []) else None
        spec_field = "standard_t4_spec"
    else:
        standard = (
            TPU_V5E1_KEY if facts.get("eligible_tpu_v5e1") == TPU_V5E1_KEY else None
        )
        spec_field = "standard_tpu_v5e1_spec"
    if names - advertised:
        status = "lifecycle-tool-missing"
    elif subscription.get("status") != "observed" or specs.get("status") != "observed":
        status = "account-evidence-unverified"
    elif not fresh(subscription) or not fresh(specs):
        status = "account-evidence-stale"
    elif subscription.get("facts") != "free":
        status = "free-plan-unverified"
    elif standard is None:
        status = f"standard-{profile}-not-eligible"
    else:
        status = f"eligible-{profile}-observed"
    return {
        "status": status,
        "missing_lifecycle_tools": sorted(names - advertised),
        spec_field: standard if status == f"eligible-{profile}-observed" else None,
        "official_remaining_free_quota": None,
        "headless_dispatch_enabled": False,
    }


@asynccontextmanager
async def _session(provider_id, headers=None, auth=None, timeout=20):
    async with (
        streamablehttp_client(
            _endpoint(provider_id),
            headers=headers,
            auth=auth,
            timeout=timeout,
            sse_read_timeout=timeout,
            terminate_on_close=False,
        ) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        yield session


async def discover(provider_id="kaggle", *, credential="public", quota_project=None):
    if quota_project is not None and (
        provider_id != "google-colab"
        or credential != "existing"
        or not GOOGLE_PROJECT.fullmatch(quota_project)
    ):
        raise ValueError(
            "A quota project requires Colab, an existing token and a valid project ID or number"
        )
    if credential == "kaggle-oauth":
        if provider_id != "kaggle":
            raise ValueError("Use an existing official access token for this provider")
        from .provider_oauth import kaggle_oauth

        async with (
            asyncio.timeout(110),
            kaggle_oauth(_endpoint(provider_id)) as (auth, storage),
        ):
            async with _session(provider_id, auth=auth, timeout=90) as bootstrap:
                public = await describe_tools(bootstrap, provider_id)
                if "authorize" not in public["tools"]:
                    raise ValueError("Kaggle authorization tool unavailable")
                await _kaggle_call(bootstrap, "authorize")
            if storage.tokens is None:
                raise RuntimeError("No account access token was issued")
            # Establish the application session while authenticated. The bootstrap
            # handshake can allocate a protocol session before consent completes.
            headers = {"Authorization": f"Bearer {storage.tokens.access_token}"}
            async with _session(provider_id, headers=headers) as session:
                summary = await describe_tools(session, provider_id)
                summary["access"] = "operator-oauth"
                summary["observations"] = await account_evidence(
                    session, provider_id, summary["tools"]
                )
                summary["t4_readiness"] = kaggle_t4_readiness(summary)
                return summary

    headers = None
    if credential == "existing":
        token = os.environ.get(TOKEN_ENV[provider_id], "")
        if not token or not token.isascii() or any(char.isspace() for char in token):
            raise ValueError("A valid operator-supplied access token is required")
        headers = {"Authorization": f"Bearer {token}"}
        if quota_project is not None:
            headers["x-goog-user-project"] = quota_project
    async with asyncio.timeout(25), _session(provider_id, headers=headers) as session:
        summary = await describe_tools(session, provider_id)
        if headers is not None:
            summary["access"] = "operator-existing-token"
            summary["observations"] = await account_evidence(
                session, provider_id, summary["tools"]
            )
        if provider_id == "google-colab":
            summary["headless_readiness"] = colab_remote_readiness(summary)
        else:
            summary["t4_readiness"] = kaggle_t4_readiness(summary)
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "provider", choices=tuple(ENDPOINTS), default="kaggle", nargs="?"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--existing-token",
        action="store_true",
        help="Use an already provided provider access token",
    )
    mode.add_argument(
        "--kaggle-oauth",
        action="store_true",
        help="Open one Kaggle consent flow for read-only qualification",
    )
    parser.add_argument(
        "--record-account",
        metavar="OPAQUE_ALIAS",
        help="Record a live check under a 32-character local hex alias",
    )
    parser.add_argument(
        "--colab-quota-project",
        metavar="PROJECT",
        help="Attribute the read-only Colab check to an explicitly selected Google Cloud project",
    )
    args = parser.parse_args()
    credential = (
        "existing"
        if args.existing_token
        else "kaggle-oauth"
        if args.kaggle_oauth
        else "public"
    )
    if args.record_account is not None and (
        credential == "public" or not re.fullmatch(r"[a-f0-9]{32}", args.record_account)
    ):
        parser.error(
            "--record-account requires a live authentication option and a local hex alias"
        )
    if args.colab_quota_project is not None and (
        args.provider != "google-colab"
        or credential != "existing"
        or not GOOGLE_PROJECT.fullmatch(args.colab_quota_project)
    ):
        parser.error(
            "--colab-quota-project requires google-colab, --existing-token "
            "and a valid project ID or number"
        )
    try:
        result = asyncio.run(
            discover(
                args.provider,
                credential=credential,
                quota_project=args.colab_quota_project,
            )
        )
        if args.record_account is not None:
            from ..catalog import root
            from .account_evidence import AccountEvidence
            from .ledger import Ledger

            evidence = AccountEvidence(
                provider_id=result["provider_id"],
                access=result["access"],
                account_ref=args.record_account,
                observations=result["observations"],
            )
            result["account_observation_saved"] = Ledger(
                root()
            ).record_account_evidence(evidence)
    except Exception as exc:  # noqa: BLE001 - omit credential-bearing exception text
        print(
            json.dumps(
                {
                    "provider_id": args.provider,
                    "status": "discovery-failed",
                    **_failure(exc),
                }
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, indent=2))
    return int(
        any(item["status"] != "observed" for item in result.get("observations", []))
    )


if __name__ == "__main__":
    raise SystemExit(main())
