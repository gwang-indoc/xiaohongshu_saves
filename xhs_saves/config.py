from __future__ import annotations

import os
from dataclasses import dataclass, field

import yaml

DEFAULT_CONFIG_PATH = "config.yaml"


@dataclass
class Config:
    output_dir: str = "./vault/小红书收藏"
    attachments_dir: str = "attachments"
    index_dir: str = "_index"
    download_images: bool = True
    download_videos: bool = False
    delay_range: list = field(default_factory=lambda: [5, 10])
    headless: bool = False
    browser_data_dir: str = "./browser_data"
    max_notes: int = 0
    max_comments: int = 500
    rate_limit_wait_minutes: float = 30

    @property
    def attachments_path(self) -> str:
        return os.path.join(self.output_dir, self.attachments_dir)


def load_config(path: str = DEFAULT_CONFIG_PATH) -> Config:
    cfg = Config()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        for key, value in data.items():
            if hasattr(cfg, key) and value is not None:
                setattr(cfg, key, value)
    return cfg
