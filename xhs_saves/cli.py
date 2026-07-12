from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta
from urllib.parse import unquote

from . import __version__, browser, exporter, scraper
from .config import load_config
from .state import SyncState


def cmd_login(cfg) -> int:
    print("正在打开浏览器，请在窗口中扫码登录小红书……")
    with browser.Browser(cfg.browser_data_dir, headless=False) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(scraper.BASE_URL + "/explore", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if scraper.is_logged_in(page):
            print("✅ 已处于登录状态，无需重复登录。")
            return 0
        print("等待扫码（最多 5 分钟）……")
        if scraper.wait_for_login(page, timeout_seconds=300):
            print("✅ 登录成功！会话已保存，之后可直接运行 sync。")
            return 0
        print("❌ 登录超时，请重新运行 login。")
        return 1


def _is_rate_limited(url: str) -> bool:
    """判断当前页面是否为小红书"访问频繁"限流错误页。"""
    u = unquote(url)
    return "error_code=300013" in u or "访问频繁" in u


def _wait_out_rate_limit(minutes: float, attempt: int) -> None:
    resume = datetime.now() + timedelta(minutes=minutes)
    print(
        f"\n⏳ 触发小红书频率限制（访问频繁）。等待 {minutes:g} 分钟后自动重试"
        f"（第 {attempt} 次等待，预计 {resume:%H:%M} 继续）……"
    )
    remaining = int(minutes * 60)
    while remaining > 0:
        chunk = min(60, remaining)
        time.sleep(chunk)
        remaining -= chunk
        if remaining > 0:
            print(f"\r   剩余约 {(remaining + 59) // 60} 分钟…", end="", flush=True)
    print("\r   等待结束，继续抓取。      ")


def cmd_sync(cfg, full: bool, limit: int) -> int:
    os.makedirs(cfg.output_dir, exist_ok=True)
    state = SyncState(cfg.output_dir)
    max_notes = limit if limit > 0 else cfg.max_notes

    with browser.Browser(cfg.browser_data_dir, headless=cfg.headless) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(scraper.BASE_URL + "/explore", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

        if not scraper.is_logged_in(page):
            print("❌ 未登录。请先运行：python -m xhs_saves login")
            return 1

        profile_url = scraper.get_self_profile_url(page)
        if not profile_url:
            print("❌ 未能找到个人主页入口，页面结构可能有变化。")
            return 1
        print(f"个人主页：{profile_url}")

        print("正在打开收藏列表……")
        scraper.open_saves_tab(page, profile_url)

        def count_todo(collected: dict) -> int:
            if full:
                return len(collected)
            return sum(1 for nid in collected if not state.is_synced(nid))

        def on_progress(collected: dict, round_no: int) -> None:
            print(
                f"\r  滚动加载中：已发现 {len(collected)} 篇收藏，"
                f"其中 {count_todo(collected)} 篇待抓取（第 {round_no} 轮滚动）",
                end="",
                flush=True,
            )

        def should_stop(collected: dict) -> bool:
            # 设置了数量上限时，找到足够的待抓取笔记就不再往下滚
            return bool(max_notes) and count_todo(collected) >= max_notes

        links = scraper.collect_all_save_links(
            page, should_stop=should_stop, on_progress=on_progress
        )
        print()  # 结束 \r 进度行
        print(f"共发现 {len(links)} 篇收藏笔记。")

        if full:
            todo = list(links.items())
        else:
            todo = [(nid, url) for nid, url in links.items() if not state.is_synced(nid)]
        print(f"其中 {len(todo)} 篇需要抓取" + ("（全量模式）" if full else "（增量模式，已同步的跳过）"))

        if max_notes and len(todo) > max_notes:
            todo = todo[:max_notes]
            print(f"本次限制抓取 {max_notes} 篇。")

        ok, failed = 0, 0
        for i, (note_id, url) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] 抓取 {note_id} …", end=" ", flush=True)
            try:
                note = scraper.fetch_note_detail(page, note_id, url, cfg.max_comments)
                rate_limit_waits = 0
                while not note and _is_rate_limited(page.url) and rate_limit_waits < 3:
                    rate_limit_waits += 1
                    _wait_out_rate_limit(cfg.rate_limit_wait_minutes, rate_limit_waits)
                    note = scraper.fetch_note_detail(page, note_id, url, cfg.max_comments)
                if not note and _is_rate_limited(page.url):
                    print("❌ 多次等待后仍被限流，本次同步提前结束（进度已保存，稍后再运行 sync 继续）。")
                    failed += 1
                    break
                if not note and any(k in page.url for k in ("captcha", "verify", "login")):
                    input(
                        f"\n⚠️ 页面跳转到了 {page.url}\n"
                        "   可能需要登录或安全验证，请在浏览器窗口中完成后，回到这里按回车重试……"
                    )
                    note = scraper.fetch_note_detail(page, note_id, url, cfg.max_comments)
                if not note:
                    print(f"⚠️ 无法解析，跳过（当前页面：{page.url}）")
                    failed += 1
                    scraper.polite_delay(cfg.delay_range)
                    continue
                filename = _export_note(ctx, cfg, note)
                state.mark_synced(note_id, filename, datetime.now().isoformat(timespec="seconds"))
                state.save()
                ok += 1
                print(f"✅ {filename}")
            except Exception as e:
                failed += 1
                print(f"❌ 出错：{e}")
            scraper.polite_delay(cfg.delay_range)

    print(f"\n同步完成：成功 {ok} 篇，失败/跳过 {failed} 篇。")
    print(f"输出目录：{os.path.abspath(cfg.output_dir)}")
    index_path = exporter.write_index(
        cfg.output_dir, cfg.index_dir, datetime.now().strftime("%Y-%m-%d %H:%M")
    )
    print(f"索引已更新：{index_path}")
    if failed:
        print("失败的笔记会在下次 sync 时自动重试。")
    return 0


def cmd_index(cfg) -> int:
    if not os.path.isdir(cfg.output_dir):
        print(f"❌ 输出目录不存在：{cfg.output_dir}")
        return 1
    index_path = exporter.write_index(
        cfg.output_dir, cfg.index_dir, datetime.now().strftime("%Y-%m-%d %H:%M")
    )
    print(f"索引已更新：{index_path}")
    return 0


def _export_note(ctx, cfg, note: dict) -> str:
    """下载附件并写出 Markdown，返回文件名。"""
    attachment_refs: list[str] = []
    video_ref = None

    if cfg.download_images and note["images"]:
        os.makedirs(cfg.attachments_path, exist_ok=True)
        for idx, img_url in enumerate(note["images"], 1):
            data = scraper.download_binary(ctx, img_url)
            if not data:
                continue
            content, ctype = data
            ext = exporter.ext_for(ctype, img_url, ".webp")
            ref = f"{note['id']}_{idx}{ext}"
            with open(os.path.join(cfg.attachments_path, ref), "wb") as f:
                f.write(content)
            attachment_refs.append(ref)
    elif note["images"]:
        # 不下载图片时直接引用在线链接
        attachment_refs = []

    if cfg.download_videos and note.get("video_url"):
        os.makedirs(cfg.attachments_path, exist_ok=True)
        data = scraper.download_binary(ctx, note["video_url"])
        if data:
            content, ctype = data
            ext = exporter.ext_for(ctype, note["video_url"], ".mp4")
            video_ref = f"{note['id']}{ext}"
            with open(os.path.join(cfg.attachments_path, video_ref), "wb") as f:
                f.write(content)

    md = exporter.build_markdown(
        note,
        attachment_refs,
        video_ref,
        cfg.attachments_dir,
        datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
    if not cfg.download_images and note["images"]:
        md += "\n## 在线图片\n\n" + "\n".join(f"![]({u})" for u in note["images"]) + "\n"

    base_name = exporter.md_filename_for(note)
    path = exporter.unique_md_path(cfg.output_dir, base_name, note["id"])
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    return os.path.basename(path)


def cmd_status(cfg) -> int:
    state = SyncState(cfg.output_dir)
    print(f"输出目录：{os.path.abspath(cfg.output_dir)}")
    print(f"已同步笔记数：{len(state.notes)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="xhs_saves",
        description="抓取小红书收藏笔记，导出为 Obsidian 可管理的 Markdown。",
    )
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="打开浏览器扫码登录（会话持久保存）")

    p_sync = sub.add_parser("sync", help="同步收藏笔记到 Markdown")
    p_sync.add_argument("--full", action="store_true", help="全量重新抓取（默认增量）")
    p_sync.add_argument("--limit", type=int, default=0, help="本次最多抓取的笔记数")

    sub.add_parser("status", help="查看同步状态")

    sub.add_parser("index", help="重新生成收藏索引 index.md")

    args = parser.parse_args()
    cfg = load_config(args.config)

    if args.command == "login":
        return cmd_login(cfg)
    if args.command == "sync":
        return cmd_sync(cfg, full=args.full, limit=args.limit)
    if args.command == "status":
        return cmd_status(cfg)
    if args.command == "index":
        return cmd_index(cfg)
    return 1


if __name__ == "__main__":
    sys.exit(main())
