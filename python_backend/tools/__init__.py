"""tools — Auto-discovers built-in @tool modules and user custom tools from AGENT_HOME/tools."""

import importlib
import importlib.util
import os
import pkgutil
from pathlib import Path

from server.dependencies import AGENT_HOME

ALL_TOOLS = []
AUDIT_LOG_DIR = AGENT_HOME / "agent_audit_logs"

_tools_dir = os.path.dirname(__file__)
for _, module_name, _ in pkgutil.iter_modules([_tools_dir]):
    if module_name == "security":
        continue
    try:
        module = importlib.import_module(f"tools.{module_name}")
        if hasattr(module, module_name):
            ALL_TOOLS.append(getattr(module, module_name))
    except Exception as exc:
        print(f"[tools] Failed to load {module_name}: {exc}")

CUSTOM_TOOLS_DIR = AGENT_HOME / "tools"
try:
    CUSTOM_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    for py_file in CUSTOM_TOOLS_DIR.glob("*.py"):
        if py_file.stem.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(py_file.stem, py_file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            if hasattr(module, py_file.stem):
                ALL_TOOLS.append(getattr(module, py_file.stem))
        except Exception as exc:
            print(f"[tools] Failed to load custom tool {py_file.stem}: {exc}")
except OSError:
    pass
