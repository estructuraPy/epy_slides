"""The launcher-facing boundary of the app."""

from ._manifest import StudioManifest, manifest
from ._registration import launch_hint, register, unregister

__all__ = [
    "StudioManifest",
    "launch_hint",
    "manifest",
    "register",
    "unregister",
]
