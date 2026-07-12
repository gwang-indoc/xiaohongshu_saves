"""同步状态记录：哪些笔记已经导出过，避免重复抓取。"""
from __future__ import annotations

import json
import os

STATE_FILENAME = ".xhs_sync_state.json"


class SyncState:
    def __init__(self, output_dir: str):
        self.path = os.path.join(output_dir, STATE_FILENAME)
        self.notes: dict[str, dict] = {}
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.notes = data.get("notes", {})

    def is_synced(self, note_id: str) -> bool:
        return note_id in self.notes

    def mark_synced(self, note_id: str, filename: str, synced_at: str) -> None:
        self.notes[note_id] = {"file": filename, "synced_at": synced_at}

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"notes": self.notes}, f, ensure_ascii=False, indent=2)
