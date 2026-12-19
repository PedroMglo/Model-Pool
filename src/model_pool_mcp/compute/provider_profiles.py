"""The packaged PR #19 declarations and their official interface order."""

from importlib.resources import files
import json


def profiles():
    resources = files(__package__)
    return tuple(
        json.loads(source.read_text())
        for source in sorted(resources.iterdir(), key=lambda item: item.name)
        if source.name.endswith("-free.json")
    )


def profile_for(provider_id):
    return next(
        profile for profile in profiles() if profile["provider_id"] == provider_id
    )
