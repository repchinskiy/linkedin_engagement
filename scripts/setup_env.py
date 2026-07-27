#!/usr/bin/env python3
"""Setup script for LinkedIn Engagement project.

Installs Python dependencies and Playwright Chromium browser.
Run this once on a fresh machine before using the project.
"""

import subprocess
import sys
import os
from pathlib import Path


def run_cmd(cmd: list[str], description: str) -> bool:
    """Run a command and return success status."""
    print(f"\n🔧 {description}...")
    print(f"   $ {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        if result.stdout:
            for line in result.stdout.strip().split('\n'):
                print(f"   {line}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"   ❌ Failed: {e}")
        if e.stdout:
            print(f"   stdout: {e.stdout}")
        if e.stderr:
            print(f"   stderr: {e.stderr}")
        return False


def main() -> int:
    print("=" * 60)
    print("LinkedIn Engagement - Environment Setup")
    print("=" * 60)

    project_root = Path(__file__).resolve().parent.parent
    os.chdir(project_root)

    # 1. Install Python dependencies
    if not run_cmd(
        [sys.executable, "-m", "pip", "install", "-e", ".[dev]"],
        "Installing Python dependencies (editable mode with dev extras)"
    ):
        return 1

    # 2. Install Playwright Chromium with system dependencies
    if not run_cmd(
        [sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"],
        "Installing Playwright Chromium (with system dependencies)"
    ):
        print("\n⚠️  Playwright install with --with-deps failed.")
        print("   This usually requires sudo for system dependencies.")
        print("   Trying without --with-deps...")
        if not run_cmd(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            "Installing Playwright Chromium (without system deps)"
        ):
            print("\n❌ Playwright Chromium installation failed.")
            print("   On Linux, you may need to run manually with sudo:")
            print("   sudo python -m playwright install --with-deps chromium")
            return 1

    # 3. Verify installation
    print("\n✅ Verifying Playwright installation...")
    try:
        from playwright.async_api import async_playwright
        import asyncio

        async def verify():
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                await browser.close()
                return True

        asyncio.run(verify())
        print("   ✅ Playwright Chromium launches successfully")
    except Exception as e:
        print(f"   ❌ Verification failed: {e}")
        return 1

    print("\n" + "=" * 60)
    print("✅ Setup complete!")
    print("=" * 60)
    print("\nYou can now run the project:")
    print("   python run.py                    # Full workflow")
    print("   python scripts/run_login_flow.py # Login only")
    print("   python scripts/debug_llm_comments.py  # Test LLM comments")
    return 0


if __name__ == "__main__":
    sys.exit(main())