"""Build a standalone Windows Setup Wizard (PARSA_Fire_AI_Setup_v1.0.exe) using Inno Setup."""

import shutil
import subprocess
import sys
from pathlib import Path

ISS_TEMPLATE = """[Setup]
AppId={{8F4A9C21-5E7B-4D1A-9C3E-7A1B2C3D4E5F}}
AppName=PARSA Fire AI
AppVersion=1.0.0
AppPublisher=PARSA AI Systems
DefaultDirName={{autopf}}\\PARSA Fire AI
DefaultGroupName=PARSA Fire AI
AllowNoIcons=yes
OutputDir=..\\release
OutputBaseFilename=PARSA_Fire_AI_Setup_v1.0
SetupIconFile=..\\assets\\parsa_fire.ico
UninstallDisplayIcon={{app}}\\PARSA_AI.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{{cm:CreateDesktopIcon}}"; GroupDescription: "{{cm:AdditionalIcons}}"

[Files]
Source: "..\\release\\PARSA_AI_Windows\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{group}}\\PARSA Fire AI"; Filename: "{{app}}\\PARSA_AI.exe"; IconFilename: "{{app}}\\parsa_fire.ico"
Name: "{{group}}\\Uninstall PARSA Fire AI"; Filename: "{{uninstallexe}}"
Name: "{{autodesktop}}\\PARSA Fire AI"; Filename: "{{app}}\\PARSA_AI.exe"; IconFilename: "{{app}}\\parsa_fire.ico"; Tasks: desktopicon

[Run]
Filename: "{{app}}\\PARSA_AI.exe"; Description: "{{cm:LaunchProgram,PARSA Fire AI}}"; Flags: nowait postinstall skipifsilent
"""


def _find_iscc() -> Path | None:
    which_iscc = shutil.which("ISCC") or shutil.which("iscc")
    if which_iscc:
        return Path(which_iscc)
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path.home() / r"AppData\Local\Programs\Inno Setup 6\ISCC.exe",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _ensure_inno_setup() -> Path:
    iscc = _find_iscc()
    if iscc is not None:
        return iscc

    print("Inno Setup compiler (ISCC.exe) not found. Installing via winget...")
    subprocess.run(
        [
            "winget",
            "install",
            "-e",
            "--id",
            "JRSoftware.InnoSetup",
            "--silent",
            "--accept-source-agreements",
            "--accept-package-agreements",
        ],
        check=False,
    )
    iscc = _find_iscc()
    if iscc is None:
        raise RuntimeError(
            "Inno Setup could not be installed automatically. "
            "Install Inno Setup 6 from https://jrsoftware.org/isdl.php and re-run."
        )
    return iscc


def build_setup_installer() -> Path:
    bundle_exe = Path("release/PARSA_AI_Windows/PARSA_AI.exe")
    if not bundle_exe.is_file():
        print("Portable bundle missing; building PARSA_AI.exe first...")
        subprocess.run([sys.executable, "scripts/build_exe.py"], check=True)

    iscc = _ensure_inno_setup()
    iss_path = Path("scripts/parsa_fire_setup.iss")
    iss_path.write_text(ISS_TEMPLATE, encoding="utf-8")

    subprocess.run([str(iscc), str(iss_path)], check=True)

    setup_exe = Path("release/PARSA_Fire_AI_Setup_v1.0.exe")
    if not setup_exe.is_file():
        raise RuntimeError("Setup compilation finished, but output EXE was not found.")

    size_mb = round(setup_exe.stat().st_size / (1024 * 1024), 2)
    print(f"\n[SUCCESS] Commercial Setup Installer Ready:")
    print(f"  File : {setup_exe.resolve()}")
    print(f"  Size : {size_mb} MB")
    return setup_exe


if __name__ == "__main__":
    build_setup_installer()
