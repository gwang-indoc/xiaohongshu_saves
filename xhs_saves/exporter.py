"""把笔记数据导出为 Obsidian 友好的 Markdown 文件（YAML frontmatter + 本地附件）。"""
from __future__ import annotations

import os
import re
from datetime import datetime
from urllib.parse import quote

import yaml

# 匹配正文里的 "#话题[话题]#" 标记，转成普通 #话题 形式
TOPIC_RE = re.compile(r"#(.+?)\[话题\]#")
FILENAME_FORBIDDEN_RE = re.compile(r'[\\/:*?"<>|\r\n\t#^\[\]]')

CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
}


def sanitize_filename(name: str, max_len: int = 60) -> str:
    name = FILENAME_FORBIDDEN_RE.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    return name[:max_len].strip() or "无标题"


def sanitize_tag(tag: str) -> str:
    return re.sub(r"[\s#,]+", "-", tag.strip()).strip("-")


def note_date(note: dict) -> str:
    if note.get("time_ms"):
        return datetime.fromtimestamp(note["time_ms"] / 1000).strftime("%Y-%m-%d")
    return ""


def ext_for(content_type: str, url: str, default: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ct]
    m = re.search(r"\.(jpg|jpeg|png|webp|gif|mp4)(?:[?!]|$)", url.lower())
    if m:
        return "." + m.group(1)
    return default


def clean_desc(desc: str) -> str:
    desc = TOPIC_RE.sub(r"#\1", desc)
    return desc.strip()


def _format_comment(c: dict, indent: int) -> str:
    content = " ".join((c["content"] or "").split()) or "*[图片/表情]*"
    date = ""
    if c.get("time_ms"):
        date = datetime.fromtimestamp(c["time_ms"] / 1000).strftime("%Y-%m-%d")
    meta_parts = [p for p in (date, c.get("ip", "")) if p]
    if str(c.get("likes", "0")) not in ("0", ""):
        meta_parts.append(f"❤️{c['likes']}")
    meta = f"（{' · '.join(meta_parts)}）" if meta_parts else ""
    return f"{'    ' * indent}- **{c['user']}**：{content}{meta}"


def build_markdown(
    note: dict,
    attachment_refs: list[str],
    video_ref: str | None,
    attachments_dir: str,
    synced_at: str,
) -> str:
    date = note_date(note)
    frontmatter = {
        "title": note["title"] or "无标题",
        "source": note["url"],
        "note_id": note["id"],
        "type": note["type"],
        "author": note["author"],
        "author_url": f"https://www.xiaohongshu.com/user/profile/{note['author_id']}"
        if note.get("author_id")
        else "",
        "published": date,
        "location": note.get("ip_location", ""),
        "likes": note["likes"],
        "collects": note["collects"],
        "tags": ["小红书收藏"] + [sanitize_tag(t) for t in note["tags"] if sanitize_tag(t)],
        "synced": synced_at,
    }
    fm_text = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()

    lines = ["---", fm_text, "---", ""]
    title = note["title"] or "无标题"
    lines.append(f"# {title}")
    lines.append("")

    desc = clean_desc(note["desc"])
    if desc:
        lines.append(desc)
        lines.append("")

    if video_ref:
        lines.append(f"![视频]({attachments_dir}/{video_ref})")
        lines.append("")
    elif note["type"] == "video":
        lines.append(f"> 🎬 视频笔记（未下载视频文件），[在小红书中观看]({note['url']})")
        lines.append("")

    for ref in attachment_refs:
        lines.append(f"![]({attachments_dir}/{ref})")
    if attachment_refs:
        lines.append("")

    comment_list = note.get("comment_list") or []
    if comment_list:
        lines.append("## 评论")
        lines.append("")
        for c in comment_list:
            lines.append(_format_comment(c, indent=0))
            for sub in c["subs"]:
                lines.append(_format_comment(sub, indent=1))
            hidden = c["sub_count"] - len(c["subs"])
            if hidden > 0:
                lines.append(f"    - *（还有 {hidden} 条回复未收录）*")
        included = sum(1 + len(c["subs"]) for c in comment_list)
        if str(included) != str(note.get("comments", "")):
            lines.append("")
            lines.append(f"> 共 {note['comments']} 条评论，此处收录 {included} 条。")
        lines.append("")

    lines.append("---")
    lines.append(f"> 📌 原文：[小红书链接]({note['url']})")
    if note["author"]:
        lines.append(f"> ✍️ 作者：{note['author']}")
    if date:
        lines.append(f"> 🗓 发布于 {date}" + (f" · {note['ip_location']}" if note.get("ip_location") else ""))
    lines.append(
        f"> ❤️ {note['likes']} 赞 · ⭐ {note['collects']} 收藏 · 💬 {note['comments']} 评论"
    )
    lines.append("")
    return "\n".join(lines)


def _note_id_of(path: str) -> str | None:
    """读取已导出 Markdown 文件 frontmatter 里的 note_id。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            head = f.read(2000)
    except OSError:
        return None
    m = re.search(r"^note_id: (\S+)", head, re.MULTILINE)
    return m.group(1) if m else None


def unique_md_path(output_dir: str, base_name: str, note_id: str) -> str:
    """确定笔记的目标文件路径。

    同一篇笔记（note_id 相同）重复导出时覆盖原文件；
    只有真正不同的笔记标题撞名时才加后缀区分。
    """
    plain = os.path.join(output_dir, base_name + ".md")
    suffixed = os.path.join(output_dir, f"{base_name} {note_id[-6:]}.md")
    for path in (plain, suffixed):
        if os.path.exists(path) and _note_id_of(path) == note_id:
            return path
    for path in (plain, suffixed):
        if not os.path.exists(path):
            return path
    return os.path.join(output_dir, f"{base_name} {note_id}.md")


def write_index(output_dir: str, index_dir: str, updated_at: str) -> str:
    """扫描已导出的笔记，在独立子文件夹里生成/更新 index.md（按文件名 A→Z 排序）。"""
    notes = sorted(
        f[:-3]
        for f in os.listdir(output_dir)
        if f.endswith(".md") and not f.startswith(".")
    )
    target_dir = os.path.join(output_dir, index_dir)
    os.makedirs(target_dir, exist_ok=True)
    lines = [
        "---",
        "tags:",
        "- 小红书收藏索引",
        "---",
        "",
        "# 小红书收藏索引",
        "",
        f"共 {len(notes)} 篇，按文件名排序。最后更新：{updated_at}",
        "",
    ]
    # 标准 Markdown 相对链接（路径做 URL 编码），在 Obsidian、IDE、GitHub 中都可点击跳转
    lines += [f"- [{name}]({quote(f'../{name}.md')})" for name in notes]
    lines.append("")
    path = os.path.join(target_dir, "index.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def md_filename_for(note: dict) -> str:
    date = note_date(note)
    title = sanitize_filename(note["title"] or clean_desc(note["desc"])[:30] or note["id"])
    return f"{date} {title}".strip()
