"""Playwright 持久化浏览器管理：登录会话保存在 browser_data_dir，扫码登录一次即可。"""
from __future__ import annotations

from playwright.sync_api import BrowserContext, sync_playwright

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


class Browser:
    """with Browser(...) as context: 使用持久化 Chromium 上下文。"""

    def __init__(self, data_dir: str, headless: bool = False):
        self.data_dir = data_dir
        self.headless = headless
        self._playwright = None
        self._context: BrowserContext | None = None

    def __enter__(self) -> BrowserContext:
        self._playwright = sync_playwright().start()
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=self.data_dir,
            headless=self.headless,
            user_agent=USER_AGENT,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
        )
        return self._context

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._context:
            self._context.close()
        if self._playwright:
            self._playwright.stop()
        return False
