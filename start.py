import os
import shutil
import sys
from pathlib import Path
from subprocess import run

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"


def _is_docker_container() -> bool:
    return Path("/.dockerenv").is_file()


def main() -> int:
    if _is_docker_container():
        run(
            [sys.executable, str(PROJECT_ROOT / "pull.py")],
            cwd=PROJECT_ROOT,
            check=True,
        )

    uv = shutil.which("uv")
    if uv is None:
        bundled_uv = PROJECT_ROOT / "uv"
        if bundled_uv.is_file() and os.access(bundled_uv, os.X_OK):
            uv = str(bundled_uv)
        else:
            print("The `uv` executable was not found on PATH or in the project root.")
            return 1

    python = shutil.which("python3")
    if python is None:
        print("A `python3` executable is required to create the Axis environment.")
        return 1

    run(
        [uv, "venv", "--python", python, "--clear", ".venv"],
        cwd=PROJECT_ROOT,
        check=True,
    )
    run(
        [
            uv,
            "pip",
            "install",
            "--python",
            str(VENV_PYTHON),
            "--upgrade",
            "-r",
            "requirements.txt",
        ],
        cwd=PROJECT_ROOT,
        check=True,
    )
    os.execv(VENV_PYTHON, [str(VENV_PYTHON), "-m", "bot.main"])


if __name__ == "__main__":
    sys.exit(main())
