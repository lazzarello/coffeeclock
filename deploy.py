#!/usr/bin/env python3
"""Install Coffeeclock on a mounted MagTag running CircuitPython."""

import argparse
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile


SOURCE = Path(__file__).resolve().parent / "device" / "code.py"
BOARD_ID = "adafruit_magtag_2.9_grayscale"
LIBRARY_FILES = {
    "adafruit_ntp": ("adafruit_ntp.mpy", "adafruit_ntp.py"),
    "adafruit_datetime": ("adafruit_datetime.mpy", "adafruit_datetime.py"),
    "adafruit_dateutil": ("adafruit_dateutil/zones.txt",),
}


def deploy(drive):
    boot_info = drive / "boot_out.txt"
    if not boot_info.is_file():
        raise ValueError(f"{drive} has no boot_out.txt. Select the mounted CIRCUITPY drive.")
    info = boot_info.read_text(encoding="utf-8")
    if not re.search(rf"^Board ID:\s*{re.escape(BOARD_ID)}[ \t]*$", info, re.MULTILINE):
        raise ValueError(f"{drive} does not identify itself as an Adafruit MagTag.")
    version = re.search(r"^Adafruit CircuitPython (\d+)\.", info, re.MULTILINE)
    if not version or int(version[1]) < 10:
        raise ValueError("Install stable CircuitPython 10 or later before deploying.")

    lib = drive / "lib"
    missing = [
        library
        for library, files in LIBRARY_FILES.items()
        if not any((lib / file).is_file() for file in files)
    ]
    if missing:
        try:
            subprocess.run(["circup", "--path", str(drive), "install", "--upgrade", *missing], check=True)
        except FileNotFoundError:
            raise ValueError("Install Circup with python -m pip install circup, then retry.") from None
        for library in missing:
            if not any((lib / file).is_file() for file in LIBRARY_FILES[library]):
                raise ValueError(f"Circup completed without installing {library}.")

    app = SOURCE.read_bytes()
    with NamedTemporaryFile(dir=drive, prefix="coffeeclock-", suffix=".tmp", delete=False) as file:
        staged = Path(file.name)
        try:
            file.write(app)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            staged.replace(drive / "code.py")
        finally:
            staged.unlink(missing_ok=True)

    print(f"Deployed Coffeeclock to {drive / 'code.py'}.")
    settings_path = drive / "settings.toml"
    if not settings_path.is_file():
        print("Copy settings.example.toml to the drive as settings.toml and set your Wi-Fi details.")
    else:
        settings_text = settings_path.read_text(encoding="utf-8", errors="ignore")
        has_wifi_ssid = re.search(r"^\s*WIFI_SSID\s*=", settings_text, re.MULTILINE)
        has_cp_ssid = re.search(r"^\s*CIRCUITPY_WIFI_SSID\s*=", settings_text, re.MULTILINE)
        if has_cp_ssid and not has_wifi_ssid:
            print(
                "Note: settings.toml still uses CIRCUITPY_WIFI_SSID. Rename CIRCUITPY_WIFI_SSID "
                "and CIRCUITPY_WIFI_PASSWORD to WIFI_SSID and WIFI_PASSWORD so CircuitPython does "
                "not auto-connect to Wi-Fi on every deep-sleep wake."
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drive", type=Path, help="path to the mounted CIRCUITPY drive")
    args = parser.parse_args()
    try:
        deploy(args.drive.resolve())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Deployment failed: {error}\n")


if __name__ == "__main__":
    main()
