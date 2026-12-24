#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kb_writer.py —— advisor 向 producer 供给知识库的唯一标准落盘工具

严格对齐 ai-drama-producer 契约：
  · 目录：{项目根}/91_知识库/
  · 命名：KB_{主题}_{YYYY-MM-DD}.md
  · 索引：91_知识库/INDEX.md 行格式 `文件路径 | 一句话用途 | 适用环节 | 更新时间`
  · 同主题当日覆盖同名文件；跨日更新时替换 INDEX 中同主题行（旧日期文件保留可溯源，不删文件）。
  · producer 在下次启动时读取 INDEX.md 与最新 KB_* 自动更新 PROJECT.md 的 advisor_kb_date。

用法：
  python scripts/kb_writer.py --project-dir <根> --topic 抖音漫剧题材热度 --stage 环节一 \
      --summary 抖音官方热榜+剧查查漫剧榜交叉结论 --file draft.md
  # 或直接 --text "正文..."
"""
import argparse
import datetime
import re
import sys
from pathlib import Path


def safe_topic(s):
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", (s or "").strip()).strip("_")
    s = s[:48]
    if not s or not re.search(r"[A-Za-z0-9一-鿿]", s):
        raise ValueError("topic 需包含中英文或数字字符")
    return s


def write_kb(project_dir, topic, stage, summary, body, validity_days=7, sources=None):
    root = Path(project_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"项目根目录不存在：{root}")
    kb_dir = root / "91_知识库"
    kb_dir.mkdir(parents=True, exist_ok=True)
    topic = safe_topic(topic)
    today = datetime.date.today()
    now = datetime.datetime.now()
    fname = f"KB_{topic}_{today.isoformat()}.md"
    fpath = kb_dir / fname
    rel_path = f"91_知识库/{fname}"
    expiry = (today + datetime.timedelta(days=max(int(validity_days), 1))).isoformat()

    meta = (
        f"# KB · {topic}\n\n"
        f"> 本条目由 ai-drama-advisor 供给（producer 只读）。\n"
        f"> - 采集时间：{now.strftime('%Y-%m-%d %H:%M')}（本地系统时间）\n"
        f"> - 有效期至：{expiry}（过期后 producer 应报缺口/标待核实，不直接当实时数据引用）\n"
        f"> - 适用环节：{stage}\n"
        f"> - 一句话用途：{summary}\n"
        f"> - 置信分级约定：`官方原文` / `平台榜单` / `平台公告` / `媒体转述` / `社区经验`；标 `待核实` 的字段不得当硬参数用。\n"
    )
    src_block = ""
    if sources:
        src_block = "\n## 来源清单（URL | 采集日期 | 置信）\n" + "\n".join(f"- {s}" for s in sources) + "\n"

    fpath.write_text(f"{meta}\n---\n\n{body.strip()}\n{src_block}", encoding="utf-8", newline="\n")

    idx_path = kb_dir / "INDEX.md"
    header_lines = [
        "# 91_知识库 INDEX（唯一维护者：ai-drama-advisor；producer 只读）",
        "",
        "行格式：`文件路径 | 一句话用途 | 适用环节 | 更新时间`",
        "",
    ]
    existing = []
    if idx_path.is_file():
        existing = idx_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()

    new_line = f"{rel_path} | {summary.replace('|', '｜')} | {stage} | {now.strftime('%Y-%m-%d %H:%M')}"
    topic_key = f"KB_{topic}_"
    rows = []
    replaced = False
    for l in existing:
        s = l.strip()
        if s.startswith("91_知识库/") or s.startswith("KB_") or " | " in s and ("KB_" in s and ".md" in s):
            if topic_key in s and ".md" in s.split("|")[0]:
                if not replaced:
                    rows.append(new_line)
                    replaced = True
                continue
            rows.append(s)
    if not replaced:
        rows.append(new_line)

    index_content = "\n".join(header_lines) + "\n" + "\n".join(rows) + "\n"
    idx_path.write_text(index_content, encoding="utf-8", newline="\n")
    return str(fpath), str(idx_path), today.isoformat()


def main(argv=None):
    ap = argparse.ArgumentParser(description="向 91_知识库 写入 KB 条目并维护 INDEX.md")
    ap.add_argument("--project-dir", required=True)
    ap.add_argument("--topic", required=True)
    ap.add_argument("--stage", required=True, help="如：环节一 / 环节七 / 环节五,六 / 全局")
    ap.add_argument("--summary", required=True, help="一句话用途")
    ap.add_argument("--file", help="正文草稿文件路径（UTF-8）")
    ap.add_argument("--text", help="直接给正文文本（与 --file 二选一）")
    ap.add_argument("--validity-days", type=int, default=7, help="有效期天数（政策类可设 14，热榜设 3–7）")
    ap.add_argument("--source", action="append", help="来源条目，可多次传：'URL | 日期 | 置信'")
    args = ap.parse_args(argv)

    if args.file:
        body = Path(args.file).read_text(encoding="utf-8-sig")
    elif args.text is not None:
        body = args.text
    else:
        body = sys.stdin.read()
    if not body.strip():
        print("正文为空，拒绝落盘", file=sys.stderr)
        return 2

    try:
        fpath, idx_path, kb_date = write_kb(
            args.project_dir, args.topic, args.stage, args.summary, body,
            args.validity_days, args.source)
    except Exception as e:
        print(f"落盘失败：{e}", file=sys.stderr)
        return 3
    print(f"已写入：{fpath}")
    print(f"已更新：{idx_path}")
    print(f"建议 producer 读取 advisor_kb_date：{kb_date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
