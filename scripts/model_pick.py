#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
model_pick.py —— 模型选型咨询建议器（给甲方提供方向建议与客观参数事实，不替甲方拍板）

角色边界（甲方=用户 / 顾问=本技能 / 乙方=producer）：
  · 只输出：选型建议方向 + 模型客观能力事实（时长/参考上限/音画/首尾帧等）+ 官方来源与提示词指南链接。
  · 不输出：提示词写法模板、切镜词表（cut_phrase_table）、词数写法规范——这些生产规范唯一归属乙方 producer 特化文件，
    本工具提供官方来源 URL 供乙方自行查阅归纳。
  · 未核实的能力上限如实标「未核实」，绝不编数字。最终选哪个模型由甲方拍板，再交 producer 执行。

退出码：0 = 输出建议；2 = 参数错误。
"""
import argparse
import json
import sys
from pathlib import Path

# 客观能力事实字段（不含提示词写法词表）：
FACT_FIELDS = [
    "segment_duration", "ref_image_max", "ref_video_max", "ref_audio_max", "ref_total_max",
    "body_lang", "audio_mode", "first_last_frame", "edit_mode_risk",
]

# 维度分（1–5）：long=长段叙事、cost_eff=成本效率、consistency=一致性、rework=局部修改与返工控制、
# art=画面质感、dialogue=音画台词能力
PROFILES = {
    "seedance-2.5": {
        "name": "Seedance 2.5（长叙事/多参考旗舰）",
        "scores": {"long": 5, "cost_eff": 3, "consistency": 5, "rework": 5, "art": 5, "dialogue": 5},
        "verified_at": "2026-12-24",
        "source": "https://xyq.jianying.com/tutorials/seedance-2-5",
        "prompt_guide_source": "https://xyq.jianying.com/tutorials/seedance-2-5-prompt-guide",
        "dict_fields": {
            "segment_duration": "4–30 秒直出（支持视频延长；超长模式手册标称可达 5min）",
            "ref_image_max": "30 张（单张 ≤4K）",
            "ref_video_max": "10 段（总时长 ≤30s）",
            "ref_audio_max": "10 段（总时长 ≤30s）",
            "ref_total_max": "50 份（30图+10视频+10音频）",
            "body_lang": "中文/英文均可",
            "audio_mode": "原生音画同出（对白、音效、BGM、多语种口型）",
            "first_last_frame": "支持首尾帧（首帧自动锁定画幅比例）",
            "edit_mode_risk": "支持片段重拍（按段计费）、局部视频编辑（锁定比例与基本时长，时长可能有 ±0.3s 差）；时间段为节奏预算非帧级剪辑点",
        },
        "tips": [
            "降本路径：先用 480p 确认分镜动作，再超分至 4K（官方手册明确的降本方式）",
            "局部翻车优先「片段重拍」只改截取秒段，比整段重跑省积分",
            "多角色站位复杂时可用「智能预演 / 3D 导演台」先定站位运镜",
        ],
    },
    "seedance-2.0f": {
        "name": "Seedance 2.0 Fast（提速省积分版）",
        "scores": {"long": 3, "cost_eff": 5, "consistency": 4, "rework": 3, "art": 3, "dialogue": 4},
        "verified_at": "2026-12-24",
        "source": "https://xyq.jianying.com/tutorials/seedance-2-0",
        "prompt_guide_source": "https://xyq.jianying.com/tutorials/seedance-2-0",
        "dict_fields": {
            "segment_duration": "15s 档为主（Fast 档具体可选时长以界面实时选项为准）",
            "ref_image_max": "≤9 张（2.0 手册基准；Fast 以界面为准）",
            "ref_video_max": "未核实",
            "ref_audio_max": "未核实",
            "ref_total_max": "未核实",
            "body_lang": "中文/英文",
            "audio_mode": "音画同出（自动音效/BGM 与口型）",
            "first_last_frame": "以当前界面选项为准",
            "edit_mode_risk": "官方明示：Fast 生成更快、积分更少但部分场景效果折损；不支持上传含写实真人脸部的素材；切模型清空已上传素材",
        },
        "tips": [
            "适合批量测选题/测流量——先用低成本档跑量，爆款再换高规格精修",
        ],
    },
    "seedance-2.0": {
        "name": "Seedance 2.0 标准版（运镜稳定与质感）",
        "scores": {"long": 3, "cost_eff": 4, "consistency": 4, "rework": 3, "art": 5, "dialogue": 4},
        "verified_at": "2026-12-24",
        "source": "https://xyq.jianying.com/tutorials/seedance-2-0",
        "prompt_guide_source": "https://xyq.jianying.com/tutorials/seedance-2-0",
        "dict_fields": {
            "segment_duration": "≤15 秒档（手册案例多为 8–15s）",
            "ref_image_max": "≤9 张（官方手册明示）",
            "ref_video_max": "未核实（2.0 手册处标注视频上传参考待开放）",
            "ref_audio_max": "未核实",
            "ref_total_max": "未核实",
            "body_lang": "中文/英文",
            "audio_mode": "音画同出",
            "first_last_frame": "以当前界面选项为准",
            "edit_mode_risk": "不支持上传含写实真人脸部的素材（2.0 手册明示）；切模型清空已上传素材",
        },
        "tips": [
            "平台自带「爆款复刻」入口（支持粘贴抖音/西瓜/火山链接作参考）",
        ],
    },
    "seedance-2.6": {
        "name": "Seedance 2.6（最新旗舰：高动态物理/4K/原生视频编辑）",
        "scores": {"long": 5, "cost_eff": 2, "consistency": 5, "rework": 5, "art": 5, "dialogue": 5},
        "verified_at": "2026-12-24",
        "source": "https://jimeng.jianying.com/（2026-12-16 火山 FORCE 发布，12-18 即梦首发上线，多源交叉核）",
        "prompt_guide_source": "https://docs.volcengine.com/docs/82379/2607689?lang=zh（官方文档入口；2.6 专属页以其跳转为准）",
        "dict_fields": {
            "segment_duration": "4–30 秒（24fps，多源交叉一致）",
            "ref_image_max": "30 张（多源交叉一致）",
            "ref_video_max": "10 段（单段 2–30s、合并总 ≤30s）",
            "ref_audio_max": "10 段（单段 2–30s、合并总 ≤30s）",
            "ref_total_max": "50 份（网传 45s/70素材 经核系竞品参数混写）",
            "body_lang": "中文/英文",
            "audio_mode": "音画联合原生推理，音画开关同价（多源交叉）",
            "first_last_frame": "支持首帧/首尾帧（输出画幅锁定输入图）",
            "edit_mode_risk": "原生「生成式视频编辑」（保轨迹改布光/天气/元素，画幅与时长跟随源片）；取消 480p 起步 720p，4K 档成本明显更高",
        },
        "tips": [
            "省钱管线：先用低档/Flash 或 720p 短视频试分镜，定版后再切 2.6 出 1080p/4K",
            "参考视频任务按「输入时长+输出时长」合并计费，上传前先裁掉多余片头片尾",
        ],
    },
    "minimax-h3": {
        "name": "MiniMax H3（多参考槽位 + 声画分离控制）",
        "scores": {"long": 4, "cost_eff": 3, "consistency": 5, "rework": 4, "art": 4, "dialogue": 5},
        "verified_at": "2026-12-24（参数上限参照 producer 13 已核槽位）",
        "source": "https://platform.minimaxi.com/（官方开放平台入口；乙方特化槽位核对参考）",
        "prompt_guide_source": "https://platform.minimaxi.com/（官方文档入口；具体提示词写法由乙方特化文件维护）",
        "dict_fields": {
            "segment_duration": "4–15 秒（档位 4/5/8/10/12/15）",
            "ref_image_max": "Ref2VA ≤9 张",
            "ref_video_max": "Ref2VA ≤3 段（单段 2–15s、总≤15s）",
            "ref_audio_max": "Ref2VA ≤3 段（须搭配图/视频）",
            "ref_total_max": "Ref2VA ≤12 项",
            "body_lang": "英文画面描述为主、台词中文标记（属生产写法范畴，细项由乙方特化负责）",
            "audio_mode": "音画分离控制（台词轨、环境音效轨、背景音乐轨可分别控制）",
            "first_last_frame": "支持首尾帧模式（FL2VA 等）",
            "edit_mode_risk": "对提示词格式约束严格、负向词不敏感；乙方自带机检脚本可在投产前机器拦截格式返工",
        },
        "tips": [
            "乙方 producer 自带 H3 机检脚本（H1–H36），选它时格式问题能在投产前被机器拦截，返工成本相对可控",
        ],
    },
    "agens-2.5": {
        "name": "Agnes Video 2.5（多模态参考+音色复刻/跨镜台词）",
        "scores": {"long": 4, "cost_eff": 3, "consistency": 5, "rework": 4, "art": 4, "dialogue": 5},
        "verified_at": "2026-12-24",
        "source": "https://ycntllilb800.feishu.cn/docx/IhGHd7g07o57ucxptgacmqv8nQg",
        "prompt_guide_source": "https://ycntllilb800.feishu.cn/docx/IhGHd7g07o57ucxptgacmqv8nQg（官方《Agnes Video 2.5 提示词模板指南》唯一来源）",
        "dict_fields": {
            "segment_duration": "6–12s（官方案例已核安全区间 6/8/10/12s；最大上限由 Pavo 运行时接口动态返回）",
            "ref_image_max": "≥2 张（官方案例已核同传 2 图安全值；更大上限由 Pavo 运行时接口动态返回）",
            "ref_video_max": "案例已核同传 1 段参考视频（更大上限运行时查）",
            "ref_audio_max": "案例已核同传 1 段参考音频（更大上限运行时查）",
            "ref_total_max": "未公开（运行时接口返回）",
            "body_lang": "中文提示词为主（具体写法规范见上方官方指南链接）",
            "audio_mode": "原生音画同出；支持音色参考与音频保真复刻、局部音频复用、纯背景音参考四种音频角色",
            "first_last_frame": "支持首帧/尾帧（双图首+尾帧模式模型只补两帧间过渡、不自动加切镜）",
            "edit_mode_risk": "支持视频局部编辑；Pavo 平台模型上限为动态目录，静态文档不写最大档位数字",
        },
        "tips": [
            "适合 MV 对口型、人声/音色保真复刻、多素材混参考（人物图+动作视频+音乐）类项目",
            "想拿精确时长/槽位最大上限：用已登录 Pavo CLI 跑只读命令 `pavo model show` / `pavo generation capability`（清单见 producer `14`）",
        ],
    },
    "agens-2.5f": {
        "name": "Agnes Video 2.5 Flash（快速版）",
        "scores": {"long": 3, "cost_eff": 4, "consistency": 4, "rework": 3, "art": 3, "dialogue": 4},
        "verified_at": "2026-12-24",
        "source": "https://ycntllilb800.feishu.cn/docx/IhGHd7g07o57ucxptgacmqv8nQg",
        "prompt_guide_source": "https://ycntllilb800.feishu.cn/docx/IhGHd7g07o57ucxptgacmqv8nQg（官方《Agnes Video 2.5 提示词模板指南》唯一来源）",
        "dict_fields": {
            "segment_duration": "Flash 具体可选档位以运行时接口/界面为准（静态指南未单列）",
            "ref_image_max": "具体上限以运行时接口为准",
            "ref_video_max": "未核实",
            "ref_audio_max": "未核实",
            "ref_total_max": "未核实",
            "body_lang": "中文提示词为主",
            "audio_mode": "音画同出（沿用 2.5 能力方向，Flash 实测支持范围以界面为准）",
            "first_last_frame": "以界面实时档位为准",
            "edit_mode_risk": "Flash 为快速档，复杂动作质感可能弱于标准版（实测定档后再放大）",
        },
        "tips": [
            "低成本快速档适合先跑试稿筛方向，定稿后换 2.5 标准版出精修",
        ],
    },
}

AUDIO_CLONE_SCORE = {"agens-2.5": 5, "agens-2.5f": 5, "seedance-2.5": 0, "seedance-2.0f": 0, "seedance-2.0": 0, "seedance-2.6": 0, "minimax-h3": 0}

TASK_WEIGHTS = {
    "长剧情连续叙事":   {"long": 0.30, "rework": 0.25, "consistency": 0.20, "art": 0.15, "dialogue": 0.05, "cost_eff": 0.05},
    "高一致性多角色":   {"consistency": 0.35, "rework": 0.20, "long": 0.15, "dialogue": 0.15, "art": 0.10, "cost_eff": 0.05},
    "批量铺量控成本":   {"cost_eff": 0.40, "rework": 0.15, "long": 0.10, "consistency": 0.15, "art": 0.10, "dialogue": 0.10},
    "精修少返工":       {"rework": 0.35, "consistency": 0.25, "art": 0.20, "dialogue": 0.10, "long": 0.05, "cost_eff": 0.05},
    "复刻对标爆款":     {"rework": 0.20, "consistency": 0.25, "long": 0.20, "art": 0.20, "dialogue": 0.10, "cost_eff": 0.05},
    "动作打斗大片":     {"art": 0.35, "long": 0.15, "consistency": 0.20, "rework": 0.15, "dialogue": 0.05, "cost_eff": 0.10},
    "台词口型与音色复刻": {"dialogue": 0.35, "consistency": 0.20, "audio_clone": 0.20, "rework": 0.10, "art": 0.05, "long": 0.05, "cost_eff": 0.05},
}


def score_all(task, budget, duration):
    w = TASK_WEIGHTS[task]
    rows = []
    for key, p in PROFILES.items():
        scores = dict(p["scores"])
        scores.setdefault("audio_clone", AUDIO_CLONE_SCORE.get(key, 0))
        base = sum(scores.get(k, 0) * v for k, v in w.items())
        if budget == "low":
            base += (p["scores"]["cost_eff"] - 3) * 0.45
        elif budget == "high":
            base += (p["scores"]["art"] - 4) * 0.25 - (p["scores"]["cost_eff"] - 3) * 0.10
        if key == "seedance-2.0f" and duration and duration > 15:
            base -= 1.2
        if key == "seedance-2.0" and duration and duration > 15:
            base -= 0.8
        if key == "seedance-2.5" and duration and duration <= 10:
            base += 0.1
        if key in ("agens-2.5", "agens-2.5f"):
            if duration and duration > 12:
                base -= 0.6
            elif duration and duration <= 12:
                base += 0.2
        rows.append((round(base, 3), key))
    rows.sort(reverse=True)
    return rows


def pick(task, budget="mid", duration=15):
    ranked = score_all(task, budget, duration)
    best_score, best_key = ranked[0]
    best = PROFILES[best_key]
    return best_key, best, best_score, ranked[1:]


def main(argv=None):
    ap = argparse.ArgumentParser(description="给甲方的模型选型建议（方向+客观参数事实+来源）")
    ap.add_argument("--task", choices=list(TASK_WEIGHTS.keys()), required=True, help="创作核心诉求")
    ap.add_argument("--budget", choices=["low", "mid", "high"], default="mid")
    ap.add_argument("--duration", type=float, default=15, help="目标单段时长（秒）")
    ap.add_argument("--override", help="外部 JSON 文件，覆盖指定模型的 scores/dict_fields")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args(argv)

    if args.override:
        custom = json.loads(Path(args.override).read_text(encoding="utf-8-sig"))
        for k, v in custom.items():
            if k in PROFILES:
                if "scores" in v:
                    PROFILES[k]["scores"].update(v["scores"])
                if "dict_fields" in v:
                    # 顾问只维护能力事实字段，拒绝注入提示词写法字段
                    clean = {fk: fv for fk, fv in v["dict_fields"].items() if fk in FACT_FIELDS}
                    PROFILES[k]["dict_fields"].update(clean)

    key, p, sc, _ = pick(args.task, args.budget, args.duration)
    result = {
        "建议模型": key,
        "模型名": p["name"],
        "综合匹配分": round(sc, 2),
        "场景": args.task,
        "预算档": args.budget,
        "客观参数事实": {k: p["dict_fields"].get(k, "未核实") for k in FACT_FIELDS},
        "成本与降本建议": p["tips"],
        "模型官方来源": p["source"],
        "官方提示词指南来源": p["prompt_guide_source"],
        "参数核实日期": p["verified_at"],
        "角色声明": "本结果仅供甲方拍板参考；提示词写法规范与生产执行归乙方 producer 按其特化文件负责。",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"【模型选型建议（供甲方拍板）】推荐方向：**{p['name']}（{key}）**")
    print(f"诉求：{args.task} ｜ 预算档：{args.budget} ｜ 建议匹配分：{sc:.2f}/5")
    print("\n客观能力参数事实（未核实项如实标注，不编数）：")
    print("| 字段 | 事实值 |")
    print("|---|---|")
    for k in FACT_FIELDS:
        print(f"| {k} | {p['dict_fields'].get(k, '未核实')} |")
    print("\n成本与降本方向建议：")
    for t in p["tips"]:
        print(f"  - {t}")
    print(f"\n模型官方来源：{p['source']}（核实日期：{p['verified_at']}）")
    print(f"官方提示词指南来源（乙方查阅写法唯一依据，本顾问不代写模板）：{p['prompt_guide_source']}")
    print("\n下一步衔接（甲方—顾问—乙方）：若您认可此方向，回复确认后可直接交乙方 producer 按其特化规范落地执行。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
