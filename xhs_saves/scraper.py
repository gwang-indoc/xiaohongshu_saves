"""小红书页面抓取逻辑：登录检测、收藏列表收集、笔记详情解析。

抓取思路：不调用需要签名的 web API，而是像真人一样浏览页面，
从页面内嵌的 window.__INITIAL_STATE__ 中解析出结构化数据。
"""
from __future__ import annotations

import json
import random
import re
import time
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import BrowserContext, Page

BASE_URL = "https://www.xiaohongshu.com"
# 笔记链接的两种路径形式；/user/profile/<uid> 这种单 id 链接是用户主页，不是笔记
NOTE_PATH_RE = re.compile(r"/(?:explore|discovery/item)/([0-9a-f]{24})/?$")
PROFILE_NOTE_PATH_RE = re.compile(r"/user/profile/[0-9a-f]{24}/([0-9a-f]{24})/?$")


def _extract_note_id(path: str) -> str | None:
    m = NOTE_PATH_RE.search(path) or PROFILE_NOTE_PATH_RE.search(path)
    return m.group(1) if m else None


def get_state_subtree(page: Page, path: list[str]):
    """按路径提取 window.__INITIAL_STATE__ 的子树。

    整个 state 混有 Vue 响应式对象（含循环引用），无法整体序列化，
    所以只取目标子树，并在 JS 侧解包 ref、跳过循环引用后再传回。
    """
    raw = page.evaluate(
        """(path) => {
            const unwrap = (v) => {
                while (v && typeof v === 'object' && ('_rawValue' in v || '_value' in v)) {
                    v = '_rawValue' in v ? v._rawValue : v._value;
                }
                return v;
            };
            let cur = unwrap(window.__INITIAL_STATE__);
            for (const key of path) {
                if (cur == null || typeof cur !== 'object') return null;
                cur = unwrap(cur[key]);
            }
            if (cur == null) return null;
            const seen = new WeakSet();
            try {
                return JSON.stringify(cur, (k, v) => {
                    if (v === undefined || typeof v === 'function') return null;
                    if (v && typeof v === 'object') {
                        if (seen.has(v)) return null;
                        seen.add(v);
                    }
                    return v;
                });
            } catch (e) { return null; }
        }""",
        path,
    )
    return json.loads(raw) if raw else None


def is_logged_in(page: Page) -> bool:
    return page.evaluate(
        """() => {
            const s = window.__INITIAL_STATE__;
            if (!s || !s.user) return false;
            let v = s.user.loggedIn;
            if (v && typeof v === 'object' && '_value' in v) v = v._value;
            if (v && typeof v === 'object' && '_rawValue' in v) v = v._rawValue;
            return v === true;
        }"""
    )


def wait_for_login(page: Page, timeout_seconds: int = 300) -> bool:
    """轮询等待用户在浏览器中扫码登录。"""
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            if is_logged_in(page):
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def get_self_profile_url(page: Page) -> str | None:
    """从侧边栏"我"入口拿到自己的主页链接。需已登录且在 explore 页。"""
    return page.evaluate(
        """() => {
            const anchors = [...document.querySelectorAll('a[href*="/user/profile/"]')];
            const mine = anchors.find(a => a.textContent.trim() === '我');
            if (mine) return mine.href;
            return anchors.length ? anchors[0].href : null;
        }"""
    )


def _collect_note_links_on_page(page: Page) -> dict[str, str]:
    """收集当前收藏页 DOM 中的笔记链接，返回 {note_id: 完整url}。"""
    hrefs: list[str] = page.evaluate(
        """() => {
            const out = [];
            for (const a of document.querySelectorAll(
                    'section.note-item a[href*="xsec_token"], .feeds-container a[href*="xsec_token"]')) {
                out.push(a.href);
            }
            return out;
        }"""
    )
    result: dict[str, str] = {}
    for href in hrefs:
        parsed = urlparse(href)
        note_id = _extract_note_id(parsed.path)
        if not note_id:
            continue
        if not parse_qs(parsed.query).get("xsec_token", [""])[0]:
            continue
        # 直接使用页面上的原始链接：xsec_token 与链接形式绑定，改写 URL 会失效
        result.setdefault(note_id, href)
    return result


def open_saves_tab(page: Page, profile_url: str) -> None:
    """打开个人主页并切到"收藏"标签。"""
    page.goto(profile_url, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    tab = page.locator("div.reds-tab-item", has_text="收藏")
    if tab.count() == 0:
        # 兜底：任何包含"收藏"文本的 tab 元素
        tab = page.get_by_text("收藏", exact=False)
    tab.first.click()
    page.wait_for_timeout(2500)


def collect_all_save_links(
    page: Page,
    max_scroll_rounds: int = 200,
    quiet_rounds: int = 3,
    should_stop=None,
    on_progress=None,
) -> dict[str, str]:
    """滚动收藏列表，收集笔记链接。返回 {note_id: url}。

    should_stop(collected) 返回 True 时提前停止滚动（例如已发现足够数量）；
    on_progress(collected, round_no) 每轮滚动后回调，用于显示进度。
    """
    collected: dict[str, str] = {}
    stable = 0
    for round_no in range(1, max_scroll_rounds + 1):
        before = len(collected)
        collected.update(_collect_note_links_on_page(page))
        page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
        page.wait_for_timeout(random.randint(1200, 2200))
        collected.update(_collect_note_links_on_page(page))
        if on_progress:
            on_progress(collected, round_no)
        if should_stop and should_stop(collected):
            break
        if len(collected) == before:
            stable += 1
            if stable >= quiet_rounds:
                break
        else:
            stable = 0
    return collected


def _norm_comment(c: dict) -> dict:
    user = c.get("userInfo") or {}
    return {
        "user": user.get("nickname") or "",
        "content": c.get("content") or "",
        "likes": str(c.get("likeCount") or "0"),
        "time_ms": c.get("createTime") or 0,
        "ip": c.get("ipLocation") or "",
        "sub_count": int(c.get("subCommentCount") or 0),
        "subs": [_norm_comment(s) for s in (c.get("subComments") or [])],
    }


def _extract_comments(entry: dict) -> tuple[list[dict], bool]:
    data = entry.get("comments") or {}
    comments = [_norm_comment(c) for c in (data.get("list") or [])]
    return comments, bool(data.get("hasMore"))


def _click_expand_buttons(page: Page) -> int:
    """点击评论区所有"展开 x 条回复"按钮，返回点击数量。"""
    try:
        return page.evaluate(
            """() => {
                let clicked = 0;
                for (const el of document.querySelectorAll('div, span')) {
                    const t = (el.textContent || '').trim();
                    if (el.children.length <= 1 && /^展开.{0,8}回复$/.test(t)) {
                        el.click();
                        clicked++;
                    }
                }
                return clicked;
            }"""
        )
    except Exception:
        return 0


def _comment_total(comments: list[dict]) -> int:
    return sum(1 + len(c["subs"]) for c in comments)


def _load_comments(page: Page, note_id: str, entry: dict, max_comments: int) -> list[dict]:
    """加载全部评论：滚动评论区触发分页加载，并点开所有楼中楼回复。"""
    if max_comments <= 0:
        return []
    comments, has_more = _extract_comments(entry)
    # 把鼠标移到右侧笔记面板上，滚轮才会作用到评论区
    page.mouse.move(960, 450)
    for _ in range(60):
        if _comment_total(comments) >= max_comments:
            break
        expanded = _click_expand_buttons(page)
        if expanded:
            page.wait_for_timeout(random.randint(800, 1200))
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(random.randint(900, 1500))
        note_map = get_state_subtree(page, ["note", "noteDetailMap"]) or {}
        new_comments, has_more = _extract_comments(note_map.get(note_id) or {})
        grew = _comment_total(new_comments) > _comment_total(comments)
        if grew or len(new_comments) > len(comments):
            comments = new_comments
        if not grew and not expanded and not has_more:
            break
    # 按含子回复的总条数截断到上限
    out: list[dict] = []
    budget = max_comments
    for c in comments:
        if budget <= 0:
            break
        c = dict(c)
        c["subs"] = c["subs"][: max(0, budget - 1)]
        budget -= 1 + len(c["subs"])
        out.append(c)
    return out


def fetch_note_detail(page: Page, note_id: str, url: str, max_comments: int = 20) -> dict | None:
    """打开笔记页，从 __INITIAL_STATE__ 解析笔记详情。返回标准化 dict，失败返回 None。"""
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(random.randint(1500, 3000))
    note_map = None
    for _ in range(3):
        try:
            note_map = get_state_subtree(page, ["note", "noteDetailMap"])
            break
        except Exception:
            # 页面发生了客户端跳转，等它稳定后重试
            page.wait_for_timeout(1500)
    note_map = note_map or {}
    entry = note_map.get(note_id) or {}
    detail = entry.get("note")
    if not detail:
        # 兜底：有些页面 map 的键与 URL 中的 id 不一致，取第一个有内容的条目
        for key, value in note_map.items():
            if isinstance(value, dict) and value.get("note"):
                note_id, entry, detail = key, value, value["note"]
                break
    if not detail:
        return None

    images = []
    for img in detail.get("imageList") or []:
        img_url = img.get("urlDefault")
        if not img_url:
            for info in img.get("infoList") or []:
                if info.get("imageScene") == "WB_DFT":
                    img_url = info.get("url")
                    break
        if img_url:
            images.append(img_url)

    video_url = None
    if detail.get("type") == "video":
        try:
            streams = detail["video"]["media"]["stream"]
            for codec in ("h264", "h265", "av1"):
                lst = streams.get(codec) or []
                if lst:
                    video_url = lst[0].get("masterUrl")
                    break
        except (KeyError, TypeError):
            pass

    interact = detail.get("interactInfo") or {}
    user = detail.get("user") or {}
    return {
        "comment_list": _load_comments(page, note_id, entry, max_comments),
        "id": note_id,
        "url": url,
        "type": detail.get("type") or "normal",
        "title": (detail.get("title") or "").strip(),
        "desc": detail.get("desc") or "",
        "time_ms": detail.get("time") or 0,
        "ip_location": detail.get("ipLocation") or "",
        "tags": [t.get("name", "") for t in (detail.get("tagList") or []) if t.get("name")],
        "author": user.get("nickname") or "",
        "author_id": user.get("userId") or "",
        "likes": interact.get("likedCount") or "0",
        "collects": interact.get("collectedCount") or "0",
        "comments": interact.get("commentCount") or "0",
        "images": images,
        "video_url": video_url,
    }


def polite_delay(delay_range) -> None:
    lo, hi = float(delay_range[0]), float(delay_range[1])
    time.sleep(random.uniform(lo, hi))


def download_binary(context: BrowserContext, url: str) -> tuple[bytes, str] | None:
    """通过浏览器上下文下载资源（带 cookies/UA），返回 (内容, content_type)。"""
    try:
        resp = context.request.get(url, headers={"Referer": BASE_URL + "/"}, timeout=60000)
        if resp.ok:
            return resp.body(), resp.headers.get("content-type", "")
    except Exception:
        pass
    return None
