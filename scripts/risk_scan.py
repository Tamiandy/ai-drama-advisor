#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
risk_scan.py —— 接单招募 / 赛事协议 / 私信话术的风险红旗机检（防骗与防白嫖）

用法：
  python scripts/risk_scan.py --file 招募文案.txt
  python scripts/risk_scan.py --text "先交2980元授权费…"
退出码：0 = 低/中风险（仍须人工确认条款）；1 = 检出高风险红旗（建议拒绝或先核主体）；2 = 用法错误。
"""
import argparse
import json
import re
import sys
from pathlib import Path

RULES = [
    ("R01", "high", 30, r"授权费|渠道费|陪跑费|培训费|学费|内部名额费|会员费|开课费|押金|保证金|解冻费",
     "凡先交授权费/培训费/押金/保证金才能接单或提现 → 典型收割特征（官方推广授权基本免费）"),
    ("R02", "high", 25, r"日入\d{3,}|月入\d{5,}|保底月入|稳赚不赔|百分百回本|零基础躺赚|轻松过万",
     "夸大收益承诺/保底收入话术（平台按 CPS/CPA 实际效果结算，无保底躺赚）"),
    ("R03", "high", 20, r"先试稿|免费试写|试做[一两三五\d]+\s*[集条]|先发.{0,6}样稿.{0,6}审核|样片.{0,4}不付费",
     "白嫖诱饵：无偿大篇幅试稿/试做，可能被直接拿去用或喂模型"),
    ("R04", "high", 30, r"买断全部|所有著作权.{0,8}归|转让.{0,6}署名权|永久买断|全网全渠道.{0,6}独家买断|不可撤销.{0,6}独家",
     "版权/署名权霸王条款：低价买断全部著作权或转让署名权（中国《著作权法》署名权等人身权不可转让）"),
    ("R05", "high", 25, r"免费授权.{0,20}转授权|永久.{0,10}免费.{0,10}使用|用于训练.{0,8}(模型|AI|人工智能)|可.{0,6}任意修改.{0,10}署名",
     "投稿即永久免费转授权/可用于 AI 训练：参赛作品核心 IP 或商用样片须慎投"),
    ("R06", "mid", 12, r"私下转账|微信转账|支付宝转账|个人卡收款|脱离平台交易|不走平台.{0,6}担保",
     "脱离官方平台担保与结算，私下转账无凭证，极易被骗或被赖账"),
    ("R07", "mid", 12, r"加微信详聊|加V详聊|加企微领.{0,6}名额|点击陌生链接|下载专用APP接任务",
     "诱导离开官方平台去私域或下载非应用商店来源 APP（防假冒 APP 与钓鱼链接）"),
    ("R08", "high", 20, r"授权码.{0,10}付费|邀请码.{0,8}收费|刷.{0,4}流水.{0,6}解冻|刷.{0,4}信誉|垫付.{0,6}任务",
     "刷单垫付/刷流水解冻/收费邀请码诈骗（常见连环骗钱手法）"),
    ("R09", "mid", 10, r"AI自动躺赚.{0,10}接单|不用动脑.{0,6}日结|官方内部渠道.{0,6}包过",
     "虚假「包过内部渠道」噱头（官方活动无个人包过通道）"),
]


def scan_text(text):
    hits = []
    score = 0
    for code, sev, weight, pat, advice in RULES:
        m = re.search(pat, text, re.I)
        if m:
            hits.append({"code": code, "level": sev, "weight": weight, "matched": m.group(0), "advice": advice})
            score += weight
    score = min(score, 100)
    level = "🔴 高风险" if score >= 40 or any(h["level"] == "high" for h in hits[:1]) and score >= 30 else (
        "🟡 需核实" if score >= 12 else "🟢 未见典型红旗（仍需核对官方主体）")
    return score, level, hits


def main(argv=None):
    ap = argparse.ArgumentParser(description="招募/协议风险红旗机检")
    ap.add_argument("--text", help="直接传入文本")
    ap.add_argument("--file", help="读取文本文件路径")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8-sig", errors="replace")
    elif args.text is not None:
        text = args.text
    else:
        print("用法错误：请给 --text 或 --file", file=sys.stderr)
        return 2

    score, level, hits = scan_text(text)
    if args.json:
        print(json.dumps({"score": score, "level": level, "hits": hits}, ensure_ascii=False, indent=2))
    else:
        print(f"风险评级：{level}（红旗分 {score}/100）")
        for h in hits:
            print(f"- [{h['code']}][{h['level']}] 命中「{h['matched']}」→ {h['advice']}")
        if not hits:
            print("- 未命中内置红旗模式。注意：仍需核验对方企业主体、官方域名与结算路径（见 references/04 手册）。")
        print("\n通用三问（每次必答）：① 要不要我先掏钱？② 结算走不走官方平台担保？③ 版权/转授权/AI训练授权范围写没写清？")
    return 1 if level.startswith("🔴") else 0


if __name__ == "__main__":
    sys.exit(main())
