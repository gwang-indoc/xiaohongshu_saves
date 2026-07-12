<div align="center">

# 📕 小红书收藏 → Obsidian

**把你在小红书收藏的笔记，变成自己真正拥有的知识库**

抓取「我的收藏」→ 导出为 Markdown + 本地图片 → 在 Obsidian 中自由管理

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white)
![Obsidian](https://img.shields.io/badge/Obsidian-Ready-7C3AED?logo=obsidian&logoColor=white)
![Platform](https://img.shields.io/badge/macOS-supported-000000?logo=apple&logoColor=white)

</div>

---

## ✨ 特性

| | |
|---|---|
| 📥 **完整导出** | 标题、正文、话题标签、作者、发布时间、点赞收藏数一个不少 |
| 🖼️ **图片本地化** | 所有配图下载到本地，不怕链接过期 |
| 💬 **评论收录** | 自动滚动加载全部评论，并展开楼中楼回复 |
| 🔄 **增量同步** | 已导出的笔记自动跳过，随时同步新收藏 |
| 📇 **自动索引** | 每次同步后生成 A→Z 排序的 `index.md`，一页浏览全部收藏 |
| 🔐 **登录一次** | 扫码登录后会话持久保存，之后全自动 |

## ⚙️ 工作原理

小红书没有公开 API，本工具用 Playwright 驱动一个**真实的 Chromium 浏览器**，像真人一样浏览页面：

```
┌──────────┐    ┌─────────────┐    ┌─────────────┐    ┌──────────────┐
│ 扫码登录  │ →  │ 打开「收藏」 │ →  │ 逐篇解析笔记 │ →  │ 导出 Markdown │
│ (仅一次)  │    │ 滚动加载列表 │    │ 正文/图/评论 │    │ + 本地附件    │
└──────────┘    └─────────────┘    └─────────────┘    └──────────────┘
```

不调用任何私有签名接口，数据来自页面内嵌的结构化数据；每篇笔记之间加入随机延迟，降低风控风险。

## 🚀 快速开始

需要 Python 3.10+：

```bash
# 1️⃣ 安装依赖
pip install -r requirements.txt
playwright install chromium

# 2️⃣ 扫码登录（只需一次，会话会保存）
python -m xhs_saves login

# 3️⃣ 先抓 5 篇试试水
python -m xhs_saves sync --limit 5

# 4️⃣ 满意后全部同步
python -m xhs_saves sync
```

### 常用命令

| 命令 | 说明 |
|------|------|
| `python -m xhs_saves login` | 打开浏览器扫码登录 |
| `python -m xhs_saves sync` | 增量同步（已同步的自动跳过） |
| `python -m xhs_saves sync --limit 20` | 本次最多抓 20 篇 |
| `python -m xhs_saves sync --full` | 全量重新抓取（覆盖旧文件，不产生重复） |
| `python -m xhs_saves index` | 手动重建收藏索引（sync 后也会自动更新） |
| `python -m xhs_saves status` | 查看已同步数量 |

## 🔧 配置

所有选项在 `config.yaml` 中，**最重要的是把输出目录指到你的 Obsidian vault**：

```yaml
output_dir: "/Users/gwang/Documents/MyVault/小红书收藏"
```

<details>
<summary><b>📋 全部配置项</b>（点击展开）</summary>

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `output_dir` | `./vault/小红书收藏` | 导出目录，建议指向 Obsidian vault 内的子文件夹 |
| `attachments_dir` | `attachments` | 图片/视频附件子文件夹名 |
| `index_dir` | `_index` | 索引 `index.md` 所在的子文件夹名 |
| `download_images` | `true` | 是否下载图片到本地 |
| `download_videos` | `false` | 是否下载视频文件（可能较大） |
| `max_comments` | `500` | 每篇最多收录的评论数（含楼中楼），`0` 关闭 |
| `delay_range` | `[5, 10]` | 每篇笔记之间的随机等待秒数 |
| `rate_limit_wait_minutes` | `30` | 触发"访问频繁"限流时自动等待的分钟数 |
| `headless` | `false` | 是否无头模式（建议保持 `false`，显示浏览器窗口） |
| `browser_data_dir` | `./browser_data` | 登录会话保存目录 |
| `max_notes` | `0` | 单次同步的新笔记上限，`0` 不限制 |

</details>

## 📄 导出格式

```
小红书收藏/
├── _index/
│   └── index.md                        ← 自动生成的索引（A→Z 排序）
├── attachments/
│   ├── 6650a1b2..._1.webp              ← 本地化的图片
│   └── ...
├── 2026-05-03 夏日穿搭分享.md
├── 2026-07-09 Vaughan地税新系统这样用.md
└── ...
```

每篇笔记一个 `.md` 文件，结构如下：

```markdown
---
title: 夏日穿搭分享
source: https://www.xiaohongshu.com/explore/xxxx?xsec_token=...
note_id: 6650a1b2c3d4e5f6a7b8c9d0
author: 某某博主
published: 2026-05-03
likes: '1200'
tags: [小红书收藏, 穿搭, OOTD]
---

# 夏日穿搭分享

正文内容……

![](attachments/6650a1b2..._1.webp)

## 评论

- **网友A**：请问链接有吗？（2026-05-04 · 上海）
    - **某某博主**：看主页置顶哦（2026-05-04 · 杭州）

---
> 📌 原文：[小红书链接](...)
> ❤️ 1200 赞 · ⭐ 300 收藏 · 💬 45 评论
```

## 💜 安装和配置 Obsidian

### 安装

**macOS**：到 [obsidian.md](https://obsidian.md/download) 下载 `.dmg`，或用 Homebrew：

```bash
brew install --cask obsidian
```

> Obsidian 个人用途免费，无需注册账号。

### 创建 vault 并接入导出内容

Obsidian 以 vault（保险库）为单位管理笔记，一个 vault 就是磁盘上的一个普通文件夹。两种接入方式：

> **方式一：已有 vault（推荐）**
> 把 `config.yaml` 的 `output_dir` 指到 vault 里的一个子文件夹。之后每次 `sync`，新笔记直接出现在 Obsidian 中，无需任何手动操作。

> **方式二：还没有 vault**
> 打开 Obsidian → `Open folder as vault`，选择本工具的导出目录（建议先把 `output_dir` 改到代码仓库之外的路径）。首次打开时选择「信任」即可。

### 推荐设置

打开 `设置（⌘ ,）` 检查两处：

- **文件与链接 → 内部链接类型**：保持默认的「尽可能简短」（Wiki 链接）——索引里的 `[[...]]` 链接依赖此格式；
- **界面语言**：`Settings → General → Language` 可切换「简体中文」。

## 📚 在 Obsidian 里管理

- **📇 索引浏览**：打开 `_index/index.md`，按文件名 A→Z（即发布日期从旧到新）列出全部收藏，点击任意条目直接跳转——把它固定为起始页，就是一份收藏目录；
- **🏷️ 标签浏览**：所有笔记自带 `小红书收藏` 标签，原笔记的话题标签也写入 frontmatter，标签面板一键筛选；
- **🔍 动态视图**：安装 [Dataview](https://blacksmithgu.github.io/obsidian-dataview/) 插件（`设置 → 第三方插件 → 浏览` 搜索安装）后，可按任意字段筛选排序：

````markdown
```dataview
TABLE author AS 作者, published AS 发布日期, likes AS 点赞
FROM #小红书收藏
SORT published DESC
```
````

## ⚠️ 注意事项

> [!WARNING]
> `browser_data/` 保存着你的登录会话（cookies），已加入 `.gitignore`，**切勿提交到 git 或分享给他人**。

- 小红书风控较严：建议保持 `headless: false`（显示浏览器窗口），不要把抓取间隔调得太短；收藏很多时可用 `--limit` 分多次同步；
- 触发「访问频繁」限流时会自动等待 30 分钟再重试（可通过 `rate_limit_wait_minutes` 调整），连续 3 次等待仍失败则保存进度、结束本次同步；
- 某篇笔记抓取失败（已被删除、触发验证码等）会自动跳过，下次 `sync` 时自动重试；
- 本工具仅用于**备份你自己账号**的收藏内容，请勿用于批量采集他人数据。
