"""Compare literal paths with their contents at task creation, including outside Git."""
import hashlib
from pathlib import Path
import stat


def paths(values):
    if not isinstance(values, list):
        raise ValueError("protect must be an array of relative paths")
    for value in values:
        if not isinstance(value, str) or "\0" in value:
            raise ValueError("invalid protected path")
        path = Path(value)
        if path.is_absolute() or not path.parts or ".." in path.parts:
            raise ValueError(f"expected a project-relative protected path: {value}")
    return values


def snapshot(task):
    root = Path(task["cwd"])
    files = {}

    def visit(path):
        name = str(path.relative_to(root))
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            return
        if stat.S_ISDIR(mode):
            files[name] = [mode]
            for child in path.iterdir():
                visit(child)
        elif stat.S_ISREG(mode):
            with path.open("rb") as source:
                files[name] = [mode, hashlib.file_digest(source, "sha256").hexdigest()]
        else:
            raise ValueError(f"unsupported protected path: {name}")

    for value in paths(task.get("protect", [])):
        path = root / value
        if any((root / parent).is_symlink() for parent in Path(value).parents):
            raise ValueError(f"symlink in protected path: {value}")
        visit(path)
    return files


def changed(task):
    if not task.get("protect"):
        return None
    try:
        current = snapshot(task)
    except (ValueError, OSError) as error:
        return f"Cannot inspect protected path: {error}"
    original = task["baseline"]
    for name in sorted(original.keys() | current.keys()):
        if original.get(name) != current.get(name):
            return f"Protected path changed: {name}"
