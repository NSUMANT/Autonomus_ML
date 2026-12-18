#!/usr/bin/env python3
"""Optional event-driven macOS/Linux ADB reverse-forwarding watcher."""

from __future__ import annotations

import argparse
import fcntl
import os
import plistlib
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "scripts" / "setup_android_debug.sh"
LABEL = "com.autonomousml.android-debug-watcher"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG_DIR = Path.home() / "Library" / "Logs"
STOP = False


def log(message: str) -> None:
    print(f"[android-debug-watcher] {message}", flush=True)


def find_adb() -> str | None:
    configured = os.environ.get("ADB")
    if configured and Path(configured).is_file() and os.access(configured, os.X_OK):
        return configured
    from_path = shutil.which("adb")
    if from_path:
        return from_path
    for candidate in (
        Path(os.environ.get("ANDROID_SDK_ROOT", "/nonexistent")) / "platform-tools/adb",
        Path(os.environ.get("ANDROID_HOME", "/nonexistent")) / "platform-tools/adb",
        Path.home() / "Library/Android/sdk/platform-tools/adb",
        Path.home() / "Android/Sdk/platform-tools/adb",
        Path("/opt/homebrew/bin/adb"),
        Path("/usr/local/bin/adb"),
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def parse_device_snapshot(lines: list[str]) -> dict[str, str]:
    devices: dict[str, str] = {}
    states = {"device", "unauthorized", "offline", "recovery", "sideload", "bootloader"}
    for line in lines:
        fields = line.split()
        if len(fields) >= 2 and fields[0] != "List" and fields[1] in states:
            devices[fields[0]] = fields[1]
    return devices


def selected_authorized_devices(devices: dict[str, str]) -> list[str]:
    return sorted(serial for serial, state in devices.items() if state == "device")


def handle_snapshot(
    adb: str,
    devices: dict[str, str],
    previous: tuple[str, ...] | None,
    *,
    force_verify: bool = False,
) -> tuple[str, ...]:
    current = tuple(selected_authorized_devices(devices))
    signature = tuple(sorted(f"{serial}\t{state}" for serial, state in devices.items()))
    if previous == signature and not force_verify:
        return signature
    for serial, state in sorted(devices.items()):
        if state == "unauthorized":
            log(f"{serial} is unauthorized; unlock it and accept the USB debugging prompt.")
        elif state == "offline":
            log(f"{serial} is offline; reconnect USB or restart ADB for that device.")
    if not current:
        log("No authorized devices are online; waiting for an ADB device event.")
        return signature

    previous_online = tuple(sorted(item.split("\t", 1)[0] for item in (previous or ()) if item.endswith("\tdevice")))
    if previous is not None and current == previous_online and not force_verify:
        return signature

    reason = "periodic mapping verification" if force_verify else "authorized device set changed"
    log(f"{reason}: {', '.join(current)}; checking backend and restoring per-device reverse mappings.")
    for attempt in range(3):
        # The watcher repairs the device-to-host path; it does not start or
        # restart Docker services behind the developer's back.
        command = ["bash", str(SETUP), "--wait-seconds", "30"]
        for serial in current:
            command.extend(("--serial", serial))
        try:
            result = subprocess.run(command, cwd=ROOT, check=False)
        except OSError as error:
            log(f"Could not run setup script: {error}")
            return signature
        if result.returncode == 0:
            log("Backend readiness and reverse mappings verified.")
            return signature
        if attempt < 2:
            delay = 2**attempt
            log(f"Connectivity setup failed (exit {result.returncode}); retrying in {delay}s ({attempt + 2}/3).")
            time.sleep(delay)
    log("Setup retries exhausted; the next device/ADB event will trigger another check.")
    return signature


def stop_handler(_signum, _frame) -> None:
    global STOP
    STOP = True


def watch() -> int:
    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    lock_path = Path("/tmp/autonomousml-android-debug-watcher.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = lock_path.open("a+")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("Another watcher instance is already running; exiting this instance.")
        return 0
    backoff = 2
    while not STOP:
        adb = find_adb()
        if adb is None:
            log("ADB was not found; retrying discovery in 10s.")
            time.sleep(10)
            continue
        try:
            process = subprocess.Popen(
                [adb, "track-devices", "-l"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            log(f"Watching ADB device events using {adb}.")
            backoff = 2
            previous: tuple[str, ...] | None = None
            snapshot: list[str] = []
            next_mapping_check = time.monotonic() + 30
            assert process.stdout is not None
            while not STOP and process.poll() is None:
                timeout = max(0.1, min(5.0, next_mapping_check - time.monotonic()))
                ready, _, _ = select.select([process.stdout], [], [], timeout)
                if not ready:
                    if time.monotonic() >= next_mapping_check:
                        device_result = subprocess.run(
                            [adb, "devices", "-l"],
                            check=False,
                            capture_output=True,
                            text=True,
                        )
                        if device_result.returncode == 0:
                            current_devices = parse_device_snapshot(device_result.stdout.splitlines())
                            previous = handle_snapshot(adb, current_devices, previous, force_verify=True)
                        else:
                            log(f"Could not periodically inspect ADB devices (exit {device_result.returncode}).")
                        next_mapping_check = time.monotonic() + 30
                    continue
                raw_line = process.stdout.readline()
                if raw_line == "":
                    break
                line = raw_line.strip()
                if line:
                    snapshot.append(line)
                elif snapshot:
                    previous = handle_snapshot(adb, parse_device_snapshot(snapshot), previous)
                    snapshot.clear()
                    next_mapping_check = time.monotonic() + 30
            if snapshot and not STOP:
                previous = handle_snapshot(adb, parse_device_snapshot(snapshot), previous)
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if STOP:
                break
            log("ADB device tracking ended (server restart or transport loss); reconnecting the event stream.")
        except (OSError, subprocess.SubprocessError) as error:
            log(f"ADB tracker error: {error}")
        time.sleep(backoff)
        backoff = min(backoff * 2, 30)
    log("Watcher stopped.")
    return 0


def launch_agent_action(action: str) -> int:
    domain = f"gui/{os.getuid()}"
    if action == "status":
        result = subprocess.run(["launchctl", "print", f"{domain}/{LABEL}"], check=False)
        if result.returncode:
            log("Optional LaunchAgent is not loaded.")
        return result.returncode
    if sys.platform != "darwin":
        log("LaunchAgent management is available only on macOS. Run this script directly on other platforms.")
        return 2
    if action == "uninstall":
        subprocess.run(["launchctl", "bootout", domain, str(PLIST)], check=False)
        PLIST.unlink(missing_ok=True)
        log(f"Removed optional LaunchAgent file {PLIST}.")
        return 0

    adb = find_adb()
    python = sys.executable
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "Label": LABEL,
        "ProgramArguments": [python, str(Path(__file__).resolve()), "--run"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(LOG_DIR / "autonomousml-android-debug-watcher.log"),
        "StandardErrorPath": str(LOG_DIR / "autonomousml-android-debug-watcher.log"),
    }
    if adb:
        payload["EnvironmentVariables"] = {"ADB": adb}
    PLIST.write_bytes(plistlib.dumps(payload))
    subprocess.run(["launchctl", "bootout", domain, str(PLIST)], check=False, capture_output=True)
    result = subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=False)
    if result.returncode:
        log(f"Could not load LaunchAgent from {PLIST}; inspect launchctl output and the log file.")
        return result.returncode
    log(f"Optional watcher installed and loaded: {PLIST}")
    log(f"Logs: {LOG_DIR / 'autonomousml-android-debug-watcher.log'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--install", action="store_true", help="Install and load the optional macOS LaunchAgent.")
    actions.add_argument("--uninstall", action="store_true", help="Unload and remove the optional macOS LaunchAgent.")
    actions.add_argument("--status", action="store_true", help="Show optional LaunchAgent status.")
    parser.add_argument("--run", action="store_true", help="Run the device-event watcher in the foreground (default).")
    args = parser.parse_args()
    if args.install:
        return launch_agent_action("install")
    if args.uninstall:
        return launch_agent_action("uninstall")
    if args.status:
        return launch_agent_action("status")
    if args.run or not (args.install or args.uninstall or args.status):
        return watch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
