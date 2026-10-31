"""Power off or reboot the Pi.

Only acts on the console itself (the systemd unit sets SDL_VIDEODRIVER=kmsdrm), so
choosing it from `make dev` never shuts down your computer. On the Pi, setup-pi.sh
lets the console user run exactly these two systemctl commands through sudo.
"""

import os
import subprocess

TIMEOUT_SECONDS = 10


class PowerError(Exception):
    pass


def on_console() -> bool:
    return os.environ.get("SDL_VIDEODRIVER") == "kmsdrm"


def poweroff() -> None:
    _systemctl("poweroff")


def reboot() -> None:
    _systemctl("reboot")


def _systemctl(action: str) -> None:
    if not on_console():
        raise PowerError("only on the Pi")
    try:
        subprocess.run(
            ["sudo", "-n", "systemctl", action],  # -n: fail instead of prompting for a password
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        lines = error.stderr.strip().splitlines() or [f"systemctl {action} failed"]
        raise PowerError(lines[-1]) from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PowerError(str(error)) from error
