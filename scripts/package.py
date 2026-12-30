"""Build a reproducible Relay source ZIP using only project source paths."""

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
# Include named root files and approved source types from each project directory.
FILES = (
    ".dockerignore",
    ".gitignore",
    "LICENSE",
    "README.md",
    "Dockerfile",
    "render.yaml",
    "deploy/Dockerfile.enterprise",
    "deploy/Dockerfile.copilot",
    "deploy/Dockerfile.render",
    "compose.yaml",
    "app.py",
    "webapp.py",
    "tools_server.py",
    "retail_workflow.py",
    "package.json",
    "package-lock.json",
    "requirements.txt",
    "deploy/Caddyfile",
    "deploy/Caddyfile.services",
    "ui/tsconfig.json",
    "relay/knowledge/policies.json",
    "scripts/package.py",
)
SOURCES = {
    ".github/workflows": {".yml", ".yaml"},
    "deploy": {".yaml", ".yml"},
    "deploy/salesforce": {".cls", ".json", ".xml"},
    "docs": {".md"},
    "relay": {".py"},
    "requirements": {".txt"},
    "tests": {".py", ".ts", ".cjs"},
    "ui": {".css", ".html", ".ts", ".tsx"},
}


def sources(root):
    paths = {Path(name) for name in FILES}
    for directory, extensions in SOURCES.items():
        base = root / directory
        if not base.is_dir() or base.is_symlink():
            raise ValueError(f"Missing source directory or symbolic link: {directory}")
        for path in base.rglob("*"):
            parts = path.relative_to(base).parts
            if any(
                part.startswith(".") or part in {"node_modules", "__pycache__", "dist"}
                for part in parts
            ):
                continue
            if path.suffix in extensions and path.is_file():
                paths.add(path.relative_to(root))
    for relative in sorted(paths):
        path = root / relative
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Missing source file or symbolic link: {relative}")
        yield relative


def build(root=ROOT):
    target = root / "dist" / "relay-pos.zip"
    target.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        archive = Path(tmp) / target.name
        with ZipFile(archive, "w") as output:
            for relative in sources(root):
                # ZipInfo supplies a fixed timestamp. Normalize permissions for reproducible builds.
                info = ZipInfo("relay-pos/" + relative.as_posix())
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                output.writestr(info, (root / relative).read_bytes(), compress_type=ZIP_DEFLATED)
        with ZipFile(archive) as check:
            bad = check.testzip()
            if bad:
                raise ValueError(f"Invalid ZIP member: {bad}")
        archive.replace(target)
    return target


if __name__ == "__main__":
    print(build())
