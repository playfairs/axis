from pathlib import Path
import subprocess


def main() -> None:
    repository = Path(__file__).resolve().parent
    subprocess.run(
        [
            "git",
            "restore",
            "--source=HEAD",
            "--staged",
            "--worktree",
            "--",
            ".",
        ],
        cwd=repository,
        check=True,
    )
    subprocess.run(["git", "pull"], cwd=repository, check=True)


if __name__ == "__main__":
    main()
