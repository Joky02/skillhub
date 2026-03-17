import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite+aiosqlite:///{BASE_DIR / 'skillhub.db'}")

SANDBOX_TIMEOUT = int(os.getenv("SANDBOX_TIMEOUT", "120"))
SANDBOX_MEMORY_LIMIT = os.getenv("SANDBOX_MEMORY_LIMIT", "128m")
SANDBOX_CPU_LIMIT = float(os.getenv("SANDBOX_CPU_LIMIT", "0.5"))
SANDBOX_NETWORK_DISABLED = os.getenv("SANDBOX_NETWORK_DISABLED", "true").lower() == "true"

SANDBOX_BASE_IMAGE = os.getenv("SANDBOX_BASE_IMAGE", "python:3.11-slim")

ALLOWED_IMPORTS = {
    "json", "re", "math", "datetime", "collections",
    "typing", "dataclasses", "enum", "functools",
    "itertools", "string", "textwrap", "hashlib",
    "urllib.parse", "html", "base64",
    "requests", "openai",
}

DANGEROUS_CALLS = {
    "eval", "exec", "compile",
    "os.system", "os.popen", "os.execl", "os.execle",
    "os.execlp", "os.execlpe", "os.execv", "os.execve",
    "os.execvp", "os.execvpe",
    "subprocess.run", "subprocess.call", "subprocess.Popen",
    "subprocess.check_call", "subprocess.check_output",
    "importlib.import_module", "__import__",
}

DANGEROUS_IMPORTS = {
    "os", "sys", "subprocess", "shutil",
    "socket", "ctypes", "pickle",
    "importlib", "code", "codeop",
    "signal", "multiprocessing", "threading",
}

DANGEROUS_ATTRS = {
    "__subclasses__", "__globals__", "__builtins__",
    "__code__", "__import__", "__bases__",
    "__mro__", "__qualname__",
}
