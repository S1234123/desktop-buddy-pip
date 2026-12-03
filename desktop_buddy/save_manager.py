"""Safe JSON persistence in the project's ``data/`` directory.

* The directory and defaults are created automatically.
* Writes are atomic (temp file + replace) and keep the previous good file as ``*.bak``.
* A file that can't be parsed is NEVER overwritten: it is moved aside to
  ``<name>.corrupt-<timestamp>.json`` first (and the ``.bak`` is tried before falling back
  to defaults), so progress can always be recovered by hand.
* Unknown keys in an existing file are preserved when saving (see Profile).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


class SaveManager:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.save_path = self.data_dir / "save.json"
        self.settings_path = self.data_dir / "settings.json"

    # -- reading -----------------------------------------------------------------------
    def load(self, path: Path) -> Optional[dict]:
        """Parsed dict, or None if there is no usable file (caller supplies defaults)."""
        if not path.exists():
            return None
        data = self._read(path)
        if data is not None:
            return data
        self._quarantine(path)
        backup = path.with_name(path.name + ".bak")
        if backup.exists():
            data = self._read(backup)
            if data is not None:
                log.warning("Recovered %s from backup", path.name)
                return data
        return None

    @staticmethod
    def _read(path: Path) -> Optional[dict]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def _quarantine(path: Path) -> None:
        target = path.with_name(f"{path.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
        try:
            os.replace(path, target)
            log.warning("%s was unreadable; moved to %s", path.name, target.name)
        except OSError:
            log.exception("Could not move aside unreadable %s", path)

    # -- writing -----------------------------------------------------------------------
    def write(self, path: Path, data: dict) -> bool:
        """Atomically write ``data``. Returns False (and logs) on failure - never raises."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
            if path.exists() and self._read(path) is not None:
                shutil.copy2(path, path.with_name(path.name + ".bak"))
            os.replace(tmp, path)
            return True
        except OSError:
            log.exception("Could not write %s", path)
            return False
