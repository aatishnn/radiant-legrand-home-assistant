#!/usr/bin/env python3
"""Standalone live test for the Legrand cloud API Python port.

Mirrors repo/tools/testCloudApi.ts. Read-only by default.

Usage:
    LEGRAND_EMAIL=... LEGRAND_PASSWORD=... python scripts/test_api.py discover
    LEGRAND_EMAIL=... LEGRAND_PASSWORD=... python scripts/test_api.py status <device_id>
    # Write test (physically toggles a switch), explicit opt-in only:
    LEGRAND_EMAIL=... LEGRAND_PASSWORD=... python scripts/test_api.py toggle <device_id>
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import types

import aiohttp

# Load api.py (and its const dependency) WITHOUT executing the package
# __init__.py, which imports Home Assistant. We build a synthetic package so
# api.py's relative imports (`from .const import ...`) resolve, but only the
# HA-free modules are loaded — keeping this script runnable with just aiohttp.
_PKG = "legrand_radiant"
_BASE = os.path.join(
    os.path.dirname(__file__), "..", "custom_components", "legrand_radiant"
)
_pkg = types.ModuleType(_PKG)
_pkg.__path__ = [_BASE]
sys.modules[_PKG] = _pkg
for _name in ("const", "api"):
    _spec = importlib.util.spec_from_file_location(
        f"{_PKG}.{_name}", os.path.join(_BASE, f"{_name}.py")
    )
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[f"{_PKG}.{_name}"] = _mod
    _spec.loader.exec_module(_mod)

LegrandAuth = sys.modules[f"{_PKG}.api"].LegrandAuth
LegrandCloudApi = sys.modules[f"{_PKG}.api"].LegrandCloudApi


async def main() -> int:
    email = os.environ.get("LEGRAND_EMAIL")
    password = os.environ.get("LEGRAND_PASSWORD")
    if not email or not password:
        print("Set LEGRAND_EMAIL and LEGRAND_PASSWORD env vars.")
        return 1

    action = sys.argv[1] if len(sys.argv) > 1 else "discover"
    device_id = sys.argv[2] if len(sys.argv) > 2 else None

    auth = LegrandAuth(email, password)

    print(f"→ Authenticating as {email} ...")
    token = await auth.async_get_access_token()
    print(f"✓ Authenticated. access_token starts: {token[:24]}...")
    print(f"  refresh_token present: {bool(auth.refresh_token)}")

    async with aiohttp.ClientSession() as session:
        api = LegrandCloudApi(auth, session)

        if action == "discover":
            modules = await api.async_discover()
            if not modules:
                print("✗ No devices found.")
                return 1
            for m in modules:
                print(
                    f"\n💡 {m.get('name')}"
                    f"\n   ID:     {m.get('id')}"
                    f"\n   Type:   {m.get('deviceType')}"
                    f"\n   Status: {str(m.get('status', '?')).upper()} (list/cached)"
                    f"\n   IP:     {m.get('ipAddress')}"
                    f"\n   Plant:  {m.get('plantId')}"
                )
                try:
                    live = await api.async_get_state(m["id"])
                    print(f"   getState (live): {live}")
                except Exception as err:  # noqa: BLE001
                    print(f"   getState (live): UNREACHABLE — {err}")

        elif action == "status":
            if not device_id:
                print("Usage: status <device_id>")
                return 1
            print(f"\ngetState({device_id}): {await api.async_get_state(device_id)}")

        elif action == "toggle":
            if not device_id:
                print("Usage: toggle <device_id>")
                return 1
            before = await api.async_get_state(device_id)
            print(f"Before: {before}")
            target = not (before or {}).get("on", False)
            print(f"→ Setting on={target} ...")
            await api.async_set_state(device_id, target)
            await asyncio.sleep(3)
            after = await api.async_get_state(device_id)
            print(f"After:  {after}")
            print("→ Restoring original state ...")
            await api.async_set_state(device_id, (before or {}).get("on", False))
            print("✓ Restored.")

        else:
            print(f"Unknown action: {action}")
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
