#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
collect.py —— ai-drama-advisor 实时情报直连采集器（纯标准库，零 pip 依赖，零 Cookie 直连公开源）

子命令：
  douyin     抖音热榜（官方 web 公开 JSON，含热度值与上升热点）
  bilibili   B站热门/排行榜（官方公开 JSON，可按 UP 主聚合找同赛道优质作者）
  policy     政府官方政策扫描（广电总局 NRTA + 中国政府网最新政策 + 网信办 CAC）
  tutorials  小云雀官方教程中心手册目录与全文抓取（Seedance/Seedream/短剧Agent/爆款复刻）
  fetch      通用网页正文抓取（HTML→纯文本/Markdown，支持保存）

退出码：0 = 成功拿到数据；2 = 参数错误；3 = 网络/解析失败（按提示转浏览器/搜索降级）。
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

XYQ_TUTORIALS = "https://xyq.jianying.com/tutorials"
XYQ_NAMES = {
    "seedance-2-5": "Seedance 2.5 使用手册",
    "seedance-2-5-prompt-guide": "Seedance 2.5 提示词撰写指南",
    "seedance-2-0": "Seedance 2.0 使用手册",
    "seedream-5-0-pro": "Seedream 5.0 Pro 用户手册",
    "creation-agent-canvas": "创作 Agent 画布使用手册",
    "short-drama-agent-canvas": "短剧 Agent 画布使用手册",
    "short-drama-agent-3d-director": "短剧 Agent 3D 导演台使用手册",
    "short-drama-agent-script-assistant": "短剧 Agent 剧本助手（含热点库）",
    "short-drama-remake": "短剧重制转绘使用手册",
    "short-drama-agent-smart-preview": "智能预演体验指南（降抽卡）",
    "camera-movement-library": "运镜库功能介绍",
    "web-manual": "小云雀 Web 产品手册",
    "music-mv": "音乐 MV 教程",
    "marketing-agent": "营销 Agent 产品手册",
}

POLICY_KEYWORDS = re.compile(
    r"微短剧|短剧|漫剧|人工智能|生成式|深度合成|AIGC|AI生成|标识|网络视听|内容审核|未成年人|版权|"
    r"侵权|深度伪造|算法|专项治理|扶持|奖励|剧本|视听|网络文化")


# ---------------- HTTP 基础 ----------------

def http_get(url, referer=None, timeout=15, max_bytes=4 * 1024 * 1024, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            headers = {
                "User-Agent": UA,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
            }
            if referer:
                headers["Referer"] = referer
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raw = raw[:max_bytes]
                charset = "utf-8"
                ct = r.headers.get("Content-Type", "")
                m = re.search(r"charset=([\w-]+)", ct, re.I)
                if m:
                    charset = m.group(1)
                else:
                    head = raw[:2000].decode("ascii", errors="ignore")
                    m2 = re.search(r'charset=["\']?([\w-]+)', head, re.I)
                    if m2:
                        charset = m2.group(1)
                return raw.decode(charset, errors="replace")
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(1.5)
    raise RuntimeError(f"{type(last).__name__}: {last}")


# ---------------- HTML 转纯文本 ----------------

class TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "iframe", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0
        self.links = []
        self.cur_href = None
        self.cur_link_text = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "a":
            href = dict(attrs).get("href", "")
            self.cur_href = href
            self.cur_link_text = []
        if tag in ("p", "div", "section", "article", "br", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")
            if tag in ("h1", "h2", "h3"):
                self.parts.append("## ")
        if tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag == "a" and self.cur_href:
            txt = "".join(self.cur_link_text).strip()
            if txt and len(txt) <= 80:
                self.links.append((txt, self.cur_href))
            self.cur_href = None
        if tag in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        self.parts.append(data)
        if self.cur_href is not None:
            self.cur_link_text.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t]+", " ", l).strip() for l in raw.split("\n")]
        out, blank = [], 0
        for l in lines:
            if l:
                out.append(l)
                blank = 0
            else:
                blank += 1
                if blank == 1 and out:
                    out.append("")
        return "\n".join(out).strip()


def html_to_text(doc):
    p = TextExtractor()
    p.feed(doc)
    return p.text(), p.links


def abs_url(base, href):
    return urllib.parse.urljoin(base, href)


# ---------------- 抖音热榜 ----------------

def parse_douyin(data, top=30, kw=None):
    out = []
    wl = (data.get("data") or {}).get("word_list") or []
    pat = re.compile(kw) if kw else None
    for x in wl:
        word = x.get("word", "")
        if pat and not pat.search(word):
            continue
        out.append({
            "position": x.get("position"),
            "word": word,
            "hot_value": x.get("hot_value"),
            "label": x.get("label"),
            "url": "https://www.douyin.com/search/" + urllib.parse.quote(word),
        })
        if len(out) >= top:
            break
    trending = []
    tl = (data.get("data") or {}).get("trending_list") or []
    for x in tl[:10]:
        w = x.get("word") or x.get("sentence_tag") or str(x)[:30]
        if not pat or pat.search(w):
            trending.append({"word": w, "hot_value": x.get("hot_value")})
    return out, trending


def cmd_douyin(args):
    text = http_get("https://www.douyin.com/aweme/v1/web/hot/search/list/", referer="https://www.douyin.com/hot")
    data = json.loads(text)
    rows, trending = parse_douyin(data, args.top, args.kw)
    if not rows and not args.kw:
        raise RuntimeError("抖音热榜返回空列表（结构可能变更）")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"# 抖音热榜实时快照（采集时间 {now}，来源：抖音官方 Web 接口，置信：平台榜单）")
    if args.kw:
        print(f"> 过滤关键词正则：`{args.kw}`（命中 {len(rows)} 条）")
    print("| 排名 | 热词 | 热度值 | 标签 | 链接 |")
    print("|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['position']} | {r['word']} | {r['hot_value']} | {r['label'] if r['label'] is not None else '—'} | {r['url']} |")
    if trending and not args.kw:
        print("\n## 上升/趋势热点（trending_list 前 10）")
        for t in trending:
            print(f"- {t['word']}（热度 {t['hot_value']}）")
    print("\n> 注意：抖音全站热榜≠漫剧热榜。做漫剧赛道判断时须配合 `--kw` 过滤、漫剧垂类榜单（剧查查/青风助手/红果 App 榜）与巨量算数垂类数据交叉，不得把全站热词直接当成漫剧题材热度。")


# ---------------- B站榜单与 UP 主聚合 ----------------

def parse_bilibili(data, top=20):
    items = ((data.get("data") or {}).get("list")) or []
    rows = []
    for i, v in enumerate(items[:top], 1):
        owner = v.get("owner") or {}
        st = v.get("stat") or {}
        rows.append({
            "rank": i,
            "title": v.get("title", ""),
            "bvid": v.get("bvid", ""),
            "up": owner.get("name", ""),
            "mid": owner.get("mid", ""),
            "view": st.get("view", 0),
            "like": st.get("like", 0),
            "reply": st.get("reply", 0),
            "duration": v.get("duration", 0),
        })
    return rows


def cmd_bilibili(args):
    if args.mode == "rank":
        url = f"https://api.bilibili.com/x/web-interface/ranking/v2?rid={args.rid}&type=all"
    else:
        url = f"https://api.bilibili.com/x/web-interface/popular?ps={min(max(args.top, 20), 50)}&pn=1"
    data = json.loads(http_get(url, referer="https://www.bilibili.com/"))
    if data.get("code") != 0:
        raise RuntimeError(f"B站接口返回非零 code={data.get('code')} msg={data.get('message')}")
    rows = parse_bilibili(data, args.top if not args.kw else max(args.top * 3, 50))
    if args.kw:
        pat = re.compile(args.kw)
        rows = [r for r in rows if pat.search(r["title"])]
        rows = rows[:args.top]
    if not rows:
        print(f"# B站榜单零命中（{datetime.now().strftime('%Y-%m-%d %H:%M')}，mode={args.mode}, kw={args.kw}）")
        print("本期列表无关键词命中（正常情况，不编造条目）。查漫剧/短剧垂类请改用宿主网页搜索 `site:bilibili.com 漫剧` 按播放量找高播放视频与 UP 主，或加 `--mode rank` 查具体分区榜。")
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"# B站榜单快照（采集 {now}，模式 {args.mode}，rid={args.rid}，来源：B站官方公开 API）")
    print("| 排名 | 标题 | UP主(mid) | 播放 | 点赞 | 链接 |")
    print("|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        print(f"| {i} | {r['title'].replace('|', ' ')} | {r['up']}({r['mid']}) | {r['view']} | {r['like']} | https://www.bilibili.com/video/{r['bvid']} |")
    agg = {}
    for r in rows:
        k = (r["up"], r["mid"])
        agg.setdefault(k, {"n": 0, "views": 0, "best": r["title"]})
        agg[k]["n"] += 1
        agg[k]["views"] += int(r["view"] or 0)
    top_ups = sorted(agg.items(), key=lambda kv: (kv[1]["n"], kv[1]["views"]), reverse=True)[:8]
    if top_ups:
        print("\n## 上榜 UP 主聚合（同赛道潜力作者线索，需进一步核主页近 30 天更新与互动率）")
        print("| UP主 | 在榜次数 | 合计播放 | 空间入口 |")
        print("|---|---|---|---|")
        for (name, mid), info in top_ups:
            print(f"| {name}({mid}) | {info['n']} | {info['views']} | https://space.bilibili.com/{mid} |")


# ---------------- 政府政策扫描 ----------------

def extract_policy_items(html_text, base_url, only_kw=True):
    _, links = html_to_text(html_text)
    out = []
    seen = set()
    for txt, href in links:
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) < 8 or txt in seen:
            continue
        if only_kw and not POLICY_KEYWORDS.search(txt):
            continue
        # 排除纯导航短词
        if txt in ("政策", "通知公告", "政策法规", "更多", "最新政策"):
            continue
        u = abs_url(base_url, href)
        if not u.startswith("http"):
            continue
        b_host = urllib.parse.urlparse(base_url).netloc.replace("www.", "")
        u_host = urllib.parse.urlparse(u).netloc.replace("www.", "")
        if u_host != b_host and not u_host.endswith("." + b_host):
            continue  # 过滤首页友情链接等外部域名
        seen.add(txt)
        m = re.search(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})", u) or re.search(r"(20\d{2})(\d{2})(\d{2})", href)
        date = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else "页面未标日期"
        is_doc = bool(re.search(r"令第|办法|规定|通知|意见|通告|条例|指引|细则|规范|公告", txt))
        kind = "正式文件/规章" if is_doc else "动态/要闻"
        out.append({"title": txt, "url": u, "date": date, "kind": kind})
    return out


def cmd_policy(args):
    sources = [
        ("国家广播电视总局", "https://www.nrta.gov.cn/"),
        ("中国政府网·最新政策", "https://www.gov.cn/zhengce/zuixin/"),
        ("中国网信网(CAC)", "https://www.cac.gov.cn/"),
    ]
    print(f"# 政府官方政策扫描（采集 {datetime.now().strftime('%Y-%m-%d %H:%M')}，置信：官方源入口）")
    total = 0
    for name, u in sources:
        try:
            h = http_get(u, timeout=12)
            items = extract_policy_items(h, u, only_kw=not args.all)
        except Exception as e:
            print(f"\n## {name}（{u}）\n抓取失败：{e} → 请改用宿主网页搜索 `site:{urllib.parse.urlparse(u).hostname} 微短剧/人工智能` 降级")
            continue
        items = items[:args.top]
        total += len(items)
        print(f"\n## {name}（{u}）— 命中 {len(items)} 条")
        items.sort(key=lambda x: 0 if x["kind"] == "正式文件/规章" else 1)
        for it in items:
            print(f"- [{it['kind']}｜{it['date']}] {it['title']} → {it['url']}")
    print("\n> 使用规则：以上是官方入口标题扫描；引用为红线结论前必须用 `collect.py fetch <url>` 抓正文核对**发文日期、生效日期、适用对象与原文措辞**，并至少一条平台官方公告交叉。入口首页可能只含近期要闻，深查政策库请用搜索 `site:nrta.gov.cn 微短剧`。")
    if total == 0 and not args.all:
        print("未命中关键词条目：可加 `--all` 列出首页最新前 N 条标题自行筛选。", file=sys.stderr)


# ---------------- 小云雀教程中心 ----------------

def cmd_tutorials(args):
    if not args.slug:
        print(f"# 小云雀官方教程中心目录（来源 {XYQ_TUTORIALS}，官方文档）")
        for slug, name in XYQ_NAMES.items():
            print(f"- `{slug}` — {name} → {XYQ_TUTORIALS}/{slug}")
        return
    if args.slug not in XYQ_NAMES:
        print(f"未知 slug：{args.slug}，可用：{', '.join(XYQ_NAMES)}", file=sys.stderr)
        sys.exit(2)
    url = f"{XYQ_TUTORIALS}/{args.slug}"
    raw = http_get(url)
    text, _ = html_to_text(raw)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    header = (f"# 小云雀官方手册抓取 · {XYQ_NAMES.get(args.slug, args.slug)}\n"
              f"- 来源URL：{url}\n- 采集时间：{now}\n- 置信：官方文档\n\n")
    content = header + text
    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        print(f"已保存：{out}（{len(text)} 字）")
    else:
        print(content[:args.max_chars])
        if len(content) > args.max_chars:
            print(f"\n…（截断，全文 {len(content)} 字，用 --max-chars 调大或 --save 保存全文）")


def cmd_fetch(args):
    raw = http_get(args.url)
    text, links = html_to_text(raw)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    content = f"来源URL：{args.url}\n采集时间：{now}\n\n{text}"
    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        print(f"已保存：{out}（正文 {len(text)} 字，链接 {len(links)} 个）")
    else:
        print(content[:args.max_chars])
        if len(content) > args.max_chars:
            print(f"\n…（截断，全文 {len(content)} 字）")


def main(argv=None):
    ap = argparse.ArgumentParser(description="advisor 实时情报直连采集器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("douyin", help="抖音热榜")
    p.add_argument("--top", type=int, default=30)
    p.add_argument("--kw", help="关键词正则过滤，如 '漫剧|短剧|AI|动画'")
    p.set_defaults(fn=cmd_douyin)

    p = sub.add_parser("bilibili", help="B站热门/排行与UP主聚合")
    p.add_argument("--mode", choices=["popular", "rank"], default="popular")
    p.add_argument("--rid", type=int, default=0, help="分区ID（0 全站；1 动画等）")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--kw", help="标题关键词正则")
    p.set_defaults(fn=cmd_bilibili)

    p = sub.add_parser("policy", help="政府官网政策标题扫描")
    p.add_argument("--top", type=int, default=12)
    p.add_argument("--all", action="store_true", help="不过滤政策关键词，列出最新标题")
    p.set_defaults(fn=cmd_policy)

    p = sub.add_parser("tutorials", help="小云雀官方教程手册")
    p.add_argument("--slug", help="手册标识（不传则列全部目录）")
    p.add_argument("--save", help="保存全文到指定文件路径")
    p.add_argument("--max-chars", type=int, default=12000)
    p.set_defaults(fn=cmd_tutorials)

    p = sub.add_parser("fetch", help="通用网页正文抓取")
    p.add_argument("url")
    p.add_argument("--max-chars", type=int, default=12000)
    p.add_argument("--save")
    p.set_defaults(fn=cmd_fetch)

    args = ap.parse_args(argv)
    try:
        args.fn(args)
        return 0
    except Exception as e:
        print(f"采集失败：{type(e).__name__}: {e}", file=sys.stderr)
        print("降级路径：改用宿主的网页搜索/浏览器工具，或参照 references/01_数据源与实测手册.md 的 L2–L4 层级。", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
