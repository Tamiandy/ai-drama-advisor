#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_tests.py —— ai-drama-advisor 脚本离线单元测试（临时目录自动清理，零残留）
用法：python scripts/tests/run_tests.py [--online]（--online 附加真实公开源连通性测试）
"""
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import collect  # noqa: E402
import kb_writer  # noqa: E402
import model_pick  # noqa: E402
import risk_scan  # noqa: E402

FACT_FIELDS = model_pick.FACT_FIELDS
WRITING_FIELDS_BANNED = {"cut_phrase_table", "token_budget"}

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(("  OK  " if ok else " FAIL ") + name + ("" if ok else f" :: {detail}"))


def main():
    # 1. 抖音解析
    d_json = {"data": {"word_list": [
        {"word": "某AI漫剧爆火", "hot_value": 9000000, "position": 1, "label": 3},
        {"word": "油价调整", "hot_value": 8000000, "position": 2, "label": 1},
        {"word": "新漫剧上线", "hot_value": 7000000, "position": 3, "label": 0},
    ], "trending_list": [{"word": "漫剧趋势词", "hot_value": 123}]}}
    rows, trend = collect.parse_douyin(d_json, top=2, kw="漫剧|AI")
    check("抖音解析过滤与条数限制", len(rows) == 2 and rows[0]["word"] == "某AI漫剧爆火" and rows[1]["hot_value"] == 7000000, str(rows))

    # 2. B站解析
    b_json = {"data": {"list": [
        {"title": "漫剧第1集", "bvid": "BV1xx", "duration": 60, "owner": {"name": "UP甲", "mid": 101}, "stat": {"view": 50000, "like": 3000}},
        {"title": "做饭日常", "bvid": "BV2yy", "duration": 60, "owner": {"name": "UP乙", "mid": 102}, "stat": {"view": 200000, "like": 9000}},
    ]}}
    brows = collect.parse_bilibili(b_json, top=5)
    check("B站解析字段与UP主信息", len(brows) == 2 and brows[0]["mid"] == 101 and brows[0]["view"] == 50000, str(brows))

    # 3. 政策提取（官方 URL 拼接 + 关键词过滤 + 日期提取）
    html = '''<html><head><style>body{color:red}</style><script>var a=1;</script></head><body>
    <a href="/col/col112/art/2026/art_abc.html">国家广播电视总局召开微短剧专项治理推进会</a>
    <a href="/col/col1/art/2026/10/2/art_123.html">某部门运动会开幕报道</a>
    <a href="/col/col112/art/2026/art_abc.html">国家广播电视总局召开微短剧专项治理推进会</a>
    </body></html>'''
    items = collect.extract_policy_items(html, "https://www.nrta.gov.cn/")
    check("政策关键词过滤与URL去重拼接", len(items) == 1 and items[0]["url"] == "https://www.nrta.gov.cn/col/col112/art/2026/art_abc.html", str(items))
    t, _ = collect.html_to_text(html)
    check("HTML转纯文本剔除脚本样式", "var a=1" not in t and "color:red" not in t and "微短剧" in t, t)

    # 4. KB 落盘与 INDEX 去重维护（临时目录自动清理）
    with tempfile.TemporaryDirectory(prefix="advisor_test_") as td:
        f1, idx1, dt1 = kb_writer.write_kb(td, "题材热度/测试", "环节一", "测试摘要A", "正文内容A", validity_days=7, sources=["https://example.com | 2026-12-24 | 平台榜单"])
        f2, idx2, dt2 = kb_writer.write_kb(td, "题材热度/测试", "环节一", "测试摘要B", "正文内容B", validity_days=7)
        idx_txt = Path(idx2).read_text(encoding="utf-8")
        kb_rows = [l for l in idx_txt.splitlines() if "KB_" in l and ".md" in l]
        ok = Path(f1).is_file() and len(kb_rows) == 1 and "测试摘要B" in idx_txt and "测试摘要A" not in idx_txt
        check("KB落盘与INDEX同主题去重覆盖", ok, idx_txt)
        ok_meta = "有效期至" in Path(f1).read_text(encoding="utf-8") and "91_知识库/" in idx_txt
        check("KB头部含有效期与路径规范", ok_meta)
        f_other, _, _ = kb_writer.write_kb(td, "红线政策", "环节七", "另一主题", "内容", validity_days=14)
        lines = [l for l in Path(idx2).read_text(encoding="utf-8").splitlines() if l.startswith("91_知识库/")]
        check("不同主题独立并存不串行", len(lines) == 2 and Path(f_other).is_file())

    # 5. 顾问只持有能力事实字段，严禁持有提示词写法字段（角色分离硬约束）
    all_ok = all(all(k in p["dict_fields"] for k in FACT_FIELDS) for p in model_pick.PROFILES.values())
    check("全部模型档案含能力事实字段", all_ok)
    no_writing = all(not (WRITING_FIELDS_BANNED & set(p["dict_fields"].keys())) for p in model_pick.PROFILES.values())
    check("职责分离：顾问档案不含提示词写法字段（cut_phrase/token_budget）", no_writing)
    has_src = all(p.get("source") and p.get("prompt_guide_source") for p in model_pick.PROFILES.values())
    check("职责分离：每个模型都提供官方手册与官方提示词指南来源URL", has_src)

    # 6. 模型选型确定性场景
    k1, _, _, _ = model_pick.pick("长剧情连续叙事", "mid", 30)
    k2, _, _, _ = model_pick.pick("批量铺量控成本", "low", 10)
    k3, _, _, _ = model_pick.pick("动作打斗大片", "high", 15)
    check("长剧情场景推荐 2.5", k1 == "seedance-2.5", k1)
    check("低预算铺量推荐 2.0 Fast", k2 == "seedance-2.0f", k2)
    check("高预算动作质感推荐不选 Fast", k3 != "seedance-2.0f", k3)

    # 7. 防骗红旗机检
    s1, lv1, _ = risk_scan.scan_text("想拿短剧一级授权先交2980元渠道费，日入过万稳赚不赔，加微信详聊私下转账")
    s2, lv2, _ = risk_scan.scan_text("官方番茄达人中心任务，免费入驻，按 CPS 结算，发布后回填视频链接")
    check("防骗：付费授权+日入过万+私下转账判高风险(rc=1语义)", s1 >= 40 and lv1.startswith("🔴"), f"{s1} {lv1}")
    check("防骗：正常官方免费入驻不误判高风险", not lv2.startswith("🔴"), f"{s2} {lv2}")
    s3, lv3, _ = risk_scan.scan_text("投稿即视为永久免费授权主办方转授权及用于训练AI模型")
    check("防骗：AI训练+免费转授权条款识别", s3 >= 20, f"{s3} {lv3}")

    # 8. 模型能力事实与官方来源核验（不写提示词模板）
    ka, pa, _, _ = model_pick.pick("台词口型与音色复刻", "mid", 10)
    ag_dict = model_pick.PROFILES["agens-2.5"]["dict_fields"]
    check("Agnes 2.5 在台词口型与音色复刻场景被建议", ka == "agens-2.5", ka)
    check("Agnes 官方提示词指南只给来源URL（飞书指南）", "feishu.cn/docx/IhGHd7g07o57ucxptgacmqv8nQg" in model_pick.PROFILES["agens-2.5"]["prompt_guide_source"])
    check("Agnes 双图首尾帧客观能力事实已记录", "不自动加切镜" in ag_dict["first_last_frame"])
    k_high, _, _, _ = model_pick.pick("长剧情连续叙事", "high", 30)
    k_s25, _, _, _ = model_pick.pick("长剧情连续叙事", "mid", 30)
    check("Seedance 高预算建议 2.6、中预算性价比建议 2.5", k_high == "seedance-2.6" and k_s25 == "seedance-2.5", f"{k_high} {k_s25}")
    check("Seedance 2.5 只指向官方提示词指南来源URL", "seedance-2-5-prompt-guide" in model_pick.PROFILES["seedance-2.5"]["prompt_guide_source"])

    if "--online" in sys.argv:
        try:
            txt = collect.http_get("https://www.douyin.com/aweme/v1/web/hot/search/list/", referer="https://www.douyin.com/hot", retries=1)
            import json
            r, _ = collect.parse_douyin(json.loads(txt), top=3)
            check("联网：抖音热榜实时接口返回非空", len(r) > 0, str(r))
        except Exception as e:
            check("联网：抖音热榜实时接口返回非空", False, str(e))
        try:
            import json
            bj = json.loads(collect.http_get("https://api.bilibili.com/x/web-interface/popular?ps=5&pn=1", referer="https://www.bilibili.com/", retries=1))
            br = collect.parse_bilibili(bj, 5)
            check("联网：B站热门实时接口返回非空", len(br) > 0, str(br))
        except Exception as e:
            check("联网：B站热门实时接口返回非空", False, str(e))

    print(f"\n—— advisor 测试汇总：{sum(results)}/{len(results)} 通过 ——")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
