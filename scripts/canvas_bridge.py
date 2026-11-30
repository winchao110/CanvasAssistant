#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「资产 + 分镜提示词」装配成一张 ComfyUI 自由画布。

技能的新职责：只搭框架、填提示词，不生成。生成由人在画布里点运行。

用法：
  python scripts/canvas_bridge.py template > board.json      # 出一份空白模板
  python scripts/canvas_bridge.py build --board board.json --dry      # 只打印画布，不提交
  python scripts/canvas_bridge.py build --board board.json             # 提交到 ComfyUI
  python scripts/canvas_bridge.py probe                                # 探活 + 列 API

只依赖标准库；复用 comfy_api 的 HTTP 层（本地地址自动绕过系统代理）。
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import comfy_api  # noqa: E402

DEBUG = True          # 调试开关：改成 False 关掉逐步输出
STEP = [0]


def log(msg):
    if DEBUG:
        STEP[0] += 1
        print("[%d] %s" % (STEP[0], msg), flush=True)


DEFAULT_ADDR = "http://127.0.0.1:8188"


# ------------------------------------------------------------------ 模板
def template():
    return {
        "name": "茶馆-秦仲义",
        "title": "茶馆：拆了",
        # 阶段 A：cinematic-director 生成的《剧名分镜脚本.txt》全文（纯 TXT 镜头块）
        # 技能会把它写成左侧一张只读文本卡
        "script": "[王利发]：秦二爷，您怎么变成这样了？\n[秦仲义]：我来跟你说说……",
        "ratio": "16:9",
        "segSecMin": 6,
        "segSecMax": 15,
        "assets": [
            {
                "id": "c1", "kind": "character", "name": "秦仲义",
                "ratio": "4:3",
                # 阶段 B：08-asset-prompt-template.md 产出的中文一段到底提示词
                "prompt": "英文版资产提示词（asset.lang=en 时送模型；没写就回退 promptZh）",
                "promptZh": "中文版资产提示词（asset.lang=zh 时送模型；人物：中国人/东亚五官 + 哑光无油光 + 双眼对称睁开）",
                "voicePrompt": "Fixed voice for this character across the whole drama: ..."
            },
            {
                "id": "s1", "kind": "scene", "name": "裕泰茶馆",
                "ratio": "16:9",
                "prompt": "英文版场景提示词（asset.lang=en 时送模型；没写就回退 promptZh）",
                "promptZh": "中文场景提示词（空镜无人 + 具体物件/光线 + 胶片/镜头，负面词：人物，人，人脸）"
            }
        ],
        "segments": [
            {
                "id": "P01", "title": "噩耗", "sec": 8,
                # 阶段 C：minimax-h3-prompt v3.2（中文正文送模型，五块式，无 summary）
                "promptZh": "中文版五块式正文（video.lang=zh 时送模型；块名仍用 subject_definitions / retention_analysis / "
                            "detailed_description / overall_soundscape / non_diegetic_music）。"
                            "subject_definitions 每人/每场景/每道具一条（人物带固定音色、场景条末尾带"
                            "「本段开场：…」），retention_analysis 只写全局声明一句，"
                            "detailed_description 一上去就是 [Shot 1]",
                "prompt": "英文版五块式正文（video.lang=en 时送模型；没写就回退 promptZh）",
                "refs": ["c1", "s1"]
            }
        ]
    }


# ------------------------------------------------------------------ 工具
def gen_sec(sec, lo, hi):
    """H3 实传秒数：提示词 sec → round(sec*5/6) → 夹进项目区间。"""
    v = int(round(float(sec) * 5.0 / 6.0))
    return max(int(lo), min(int(hi), v))


def pick_enum(expose, keys, want):
    """在 expose 里找标签含关键字的 enum，取选项里包含 want 的那一项。"""
    for e in expose or []:
        if e.get("type") != "enum":
            continue
        label = str(e.get("label") or "")
        if any(k in label for k in keys):
            for o in (e.get("options") or []):
                if want in str(o):
                    return e["key"], o
    return None, None


def api_of(addr, kind, want_id=None):
    d = comfy_api._call(addr, "/drama/api/apis", timeout=30) or {}
    apis = d.get("apis") or []
    defaults = d.get("defaults") or {}
    if want_id:
        hit = [a for a in apis if a.get("id") == want_id]
        if not hit:
            raise RuntimeError("找不到 API：%s" % want_id)
        a = hit[0]
        if a.get("kind") != kind:
            raise RuntimeError("API %s 是 %s，不是 %s" % (want_id, a.get("kind"), kind))
        return a
    hit = [a for a in apis if a.get("kind") == kind and a.get("default")]
    if not hit:
        hit = [a for a in apis if a.get("kind") == kind]
    if not hit:
        raise RuntimeError("ComfyUI 里没有 %s 类的 API（去画布设置里加一套）" % kind)
    return hit[0]


# -------------------------------------------------- 读「本地全自动短剧SKILL控制设置」
PERSON_PREFIX_DEFAULT = (
    "画面比例 4：3 ，专业影棚写实肖像，干净浅灰白色纯色背景，拼接构图：画面左侧是大幅脸部特写，"
    "中间是同一个人物的无头全身像，颈部平整截断，无头，从肩膀到脚。画面右侧是同一人物的无头背面照，"
    "无头，从肩膀到脚。光影色调完全统一。超高清，8K，锐利对焦，写实人像摄影，干净背景。"
)

SKILL_FALLBACK = {
    "asset": {"lang": "zh", "ratio": "4:3 (Standard)", "mp": "1.5MP",
              "personPrefix": PERSON_PREFIX_DEFAULT},
    "video": {"lang": "zh", "ratio": "16:9 (Widescreen)", "mp": "0.8MP"},
}


def read_skill_settings(addr):
    """读不到（老插件 / 路由没有）就退回内置默认，装配不中断。"""
    try:
        d = comfy_api._call(addr, "/drama/api/skill-settings", timeout=20) or {}
    except Exception as e:
        log("   [!] 读 SKILL 设置失败：%s → 用内置默认" % e)
        return json.loads(json.dumps(SKILL_FALLBACK))
    s = d.get("settings") if isinstance(d, dict) else None
    if not isinstance(s, dict) or not isinstance(s.get("asset"), dict):
        log("   [!] 没有 SKILL 设置 → 用内置默认")
        return json.loads(json.dumps(SKILL_FALLBACK))
    out = json.loads(json.dumps(SKILL_FALLBACK))
    for grp in ("asset", "video"):
        for k in ("lang", "ratio", "mp"):
            if isinstance(s.get(grp), dict) and k in s[grp]:
                out[grp][k] = s[grp][k]
    if isinstance(s.get("asset"), dict) and "personPrefix" in s["asset"]:
        out["asset"]["personPrefix"] = str(s["asset"]["personPrefix"] or "")
    return out


def apply_person_prefix(text, prefix):
    """把设置里的人物参考图前置提示词加到人物资产提示词最前面（重复调用不叠加）。"""
    p = str(prefix or "").strip()
    t = str(text or "").strip()
    if not p:
        return t
    if not t or t.startswith(p):
        return t
    return p + "\n" + t


def prompt_for(item, lang):
    """按设置的语言挑提示词；缺那一版就退回另一版，并明确记日志。"""
    en = str(item.get("prompt") or "").strip()
    zh = str(item.get("promptZh") or "").strip()
    if lang == "en":
        return en or zh
    return zh or en


def pick_mp_key(expose):
    for e in expose or []:
        label = str(e.get("label") or "")
        if any(k in label for k in ("百万像素", "分辨率", "megapixel", "MP")):
            return e.get("key")
    return None


def mp_value(text):
    m = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    if not m:
        return None
    v = float(m.group(1))
    return v if v > 0 else None


# ------------------------------------------------------------------ 装配
BANNED_SUBJECT_WORDS = ("无参考图", "由文字描述定义", "弱参照",
                        "出图后按实际外观校准", "对应资产 ")

# minimax-h3-prompt v2.0.0（阶段 C 新规范）的硬格式：这些不该再出现
TAIL_BLOCK_RE = re.compile(r"^\s*(Negative|【禁止项】|【强制声明】)\s*[:：]?")
TIMECODE_RE = re.compile(r"(\b\d{1,2}:\d{2}(?::\d{2})?\b"
                         r"|\[\s*\d+(?:\.\d+)?\s*[-–~]\s*\d+(?:\.\d+)?\s*(?:s|秒)?\s*\]"
                         r"|前\s*\d+\s*秒)")
CARRIER_ZH = ("仍然", "依旧", "依然", "如前")
CARRIER_EN = ("as before", "remains unchanged", "remains the same",
              "still remains", "the same as the previous")


def lint_prompts(board, lang="zh"):
    """H3 提示词自检：Subject 写法、参考图编号、新规范硬格式。

    ① 有参考图的 Subject 不许说「无参考图 / 弱参照 / 由文字描述定义」——这些词让模型
       以为没图、自己发明主角（2026-11-26 实测翻车句式）；
    ② `<Picture N>` 的 N 不能超过本段 refs 的图片数量（编号 = refs 顺序，越界就是空槽）；
    ③ minimax-h3-prompt v2.0.0：不许有 `Negative:` / `【禁止项】` / `【强制声明】` 尾块，
       `[Shot N]` 里不许有时间码，不许「仍然 / 依旧 / 如前 / as before」式跨段指代（台词行跳过）；
    ④ 中文正文送模型（2026-11-26 用户要求）：有 `<d>` 台词就必须有英文 `says:` 说话人标签，
       写成「某某（S2）说：」会丢说话人绑定；
    ⑤ 拆段拆镜最小粒度：短台词 / 微动作不许单独成段，微表情不许一镜一句（2026-11-27）；
    ⑥ 语速容量（2026-11-27 用户钦定）：正常叙事 3～4 字/秒（按 3.5 排）、吵架急促 4.5～5 字/秒；
       超过 5 字/秒 = 塞不下听不清，低于 2 字/秒 = 墨迹拖沓（先并段）；
    ⑦ 景别点名（2026-11-27 用户要求；2026-11-30 改口径）：`[Shot N]` 开头的景别 / 入镜范围句必须带
       `S<编号>+名字`（如 `S1王伯当`）或 `<Subject N>` 或角色名，不许只写「正面近景，胸口以上入镜」。
    ⑧ 风格句（2026-11-27 用户要求）：`retention_analysis` 首句必须有风格句；用户填了画风就照抄，
       用户没填就写实默认「真人实拍电影质感」，不许自己改成二次元 / 国漫 / 三渲二。
    ⑨ 禁代词（2026-11-30 用户要求）：`[Shot N]` 里不许用「他 / 她 / 对方 / 对面人物 / 这人 / 那人」指人，
       一律写死 `S编号+名字`（如 `S2吕骁脸色骤变，S2吕骁右手往身侧一收`）——代词是模型混淆人物的头号原因。
       台词行不查（台词里的「他」是角色在说话）。
    ⑩ 台词与 says: 同行（2026-11-30 12:20 用户钦定）：`S1王伯当 says:<d>[Chinese]台词</d>`，
       ` says:` 后面直接跟 `<d>…</d>`，不许在 `says:` 后换行、不许把台词另起一段。
    ⑪ 镜头之间空一行（2026-11-30 12:20 用户钦定）：`[Shot N]` 与 `[Shot N]` 之间必须有一个空行，
       一镜一段；`detailed_description:` 后面不许空行（第一个字就得是 `[Shot`）。
    ⑫ 一段最多 4 个 Shot（2026-11-30 用户钦定）：第 5 镜就算多，先并镜，并完还超才按语速上限拆段。
    ⑬ 同一人连说不拆镜（2026-11-30 用户钦定）：同一人连续台词合计 ≤30 字必须写在同一镜，
       中间不许插别人镜头 / 别人动作；别人的反应镜只放在他说完之后（超 30 字才许换镜）。
    ⑭ 无台词镜静音闸（2026-11-30 用户钦定）：没有 `says:` / `<d>` 的 `[Shot N]`，句末必须原样挂
       `【Important: NO dialogue in this shot, mouth closed, no lip movement, do NOT repeat previous line】`；
       有台词的镜不许挂；写法必须一字不改。
    只报不改，提示词归 AI 按 SKILL.md 阶段 C 重写。
    """
    bad = []
    NAMES[:] = [a.get("name") for a in (board.get("assets") or []) if a.get("name")]
    for seg in board.get("segments") or []:
        sid = seg.get("id") or "?"
        nref = len(seg.get("refs") or [])
        for key in ("promptZh", "prompt"):
            txt = seg.get(key) or ""
            for line in txt.splitlines():
                # 2026-11-30：台词改成与 says: 同行后，一行里既有描述也有 <d>台词</d>。
                # 检查时把 <d>…</d> 挖掉再判断，别把整行当台词跳过（否则时间码 / 跨段指代查不到）。
                text_only = re.sub(r"<d>.*?</d>", "", line, flags=re.S | re.I)
                is_dialogue = not text_only.strip()
                if "<subject" in line.lower():
                    hit = [w for w in BANNED_SUBJECT_WORDS if w in line]
                    if hit and ("<picture" in line.lower() or "参考图" in line):
                        bad.append("%s/%s：%s（%s）" % (sid, key, line.strip()[:90], "、".join(hit)))
                    if nref:
                        pics = [int(x) for x in re.findall(r"<Picture\s*(\d+)>", line, re.I)]
                        if pics and max(pics) > nref:
                            bad.append("%s/%s：<Picture %d> 超出本段 refs 数量 %d（编号按 refs 顺序）"
                                       % (sid, key, max(pics), nref))
                if is_dialogue:
                    continue
                if TAIL_BLOCK_RE.match(text_only):
                    bad.append("%s/%s：还有 %s 尾块（新规范已取消，禁止项并进 detailed_description 首句）"
                               % (sid, key, text_only.strip()[:40]))
                if "[shot" in text_only.lower():
                    mt = TIMECODE_RE.search(text_only)
                    if mt:
                        bad.append("%s/%s：[Shot] 里写了时长「%s」（Shot 内不许写时间码）"
                                   % (sid, key, mt.group(0)))
                if key == "promptZh":
                    hit = [w for w in CARRIER_ZH if w in text_only]
                else:
                    low = text_only.lower()
                    hit = [w for w in CARRIER_EN if w in low]
                if hit:
                    bad.append("%s/%s：跨段指代「%s」（每段独立，开场站位必须重写）"
                               % (sid, key, "、".join(hit)))
            # ④ 中文正文送模型：台词仍要英文说话人标签，不能写成「某某说：」
            if "<d>" in txt.lower() and "says:" not in txt.lower():
                bad.append("%s/%s：有台词但没有英文说话人标签（写 `S1王伯当 says:` 再接 "
                           "`<d>[Chinese]…</d>`，别写「某某说：」）" % (sid, key))

    # ④ 五块式结构（2026-11-27 晚用户要求）：块名/顺序固定，detailed_description 一上去就是 [Shot
    for seg in board.get("segments") or []:
        sid = seg.get("id") or "?"
        txt = prompt_for(seg, lang).strip()
        if not txt:
            continue
        blocks = split_h3_blocks(txt)
        for dep in DEPRECATED_BLOCKS:
            if dep in blocks:
                bad.append("%s：还有已取消的 %s 块（2026-11-27 起只输出五块：身份/音色/开场进 subject_definitions，概要由 [Shot] 讲完）"
                           % (sid, dep.rstrip(":")))
        missing = [b.rstrip(":") for b in REQUIRED_BLOCKS if b not in blocks]
        if missing:
            bad.append("%s：缺块 %s（固定五块 subject_definitions → retention_analysis → "
                       "detailed_description → overall_soundscape → non_diegetic_music）"
                       % (sid, "、".join(missing)))
            continue
        seen = [b for b in blocks if b in REQUIRED_BLOCKS]
        if seen != list(REQUIRED_BLOCKS):
            bad.append("%s：五块顺序不对（实际 %s）"
                       % (sid, " → ".join(b.rstrip(":") for b in seen)))
        # ⑩ 台词与 says: 同行（2026-11-30 12:20 用户钦定）：旧写法是 `says:` 结尾换行、
        #    下一行才写 `<d>[Chinese]…</d>`，用户要求并到同一行：`S1王伯当 says:<d>[Chinese]台词</d>`。
        # ⑪ 镜头之间空一行（2026-11-30 12:20 用户钦定）：`[Shot N]` 两两之间必须有空行，
        #    `detailed_description:` 后面也不许多空一行（第一个字就得是 `[Shot`）。
        raw_dd = blocks["detailed_description:"]
        if raw_dd and not raw_dd[0].strip():
            bad.append("%s：detailed_description 后面多了空行（第一个字就得是 `[Shot`）" % sid)
        prev_shot = None
        for i, ln in enumerate(raw_dd):
            low_ln = ln.lower()
            if "<d>" in low_ln:
                pos = low_ln.index("<d>")
                if "says:" not in low_ln[:pos]:
                    bad.append("%s：台词另起了一行「%s…」——`says:` 后面直接跟 `<d>[Chinese]…</d>`，"
                               "同一个行内，不许换行" % (sid, ln.strip()[:40]))
            if ln.strip().lower().startswith("[shot"):
                if prev_shot is not None and i - prev_shot == 1:
                    bad.append("%s：两镜紧贴（第 %d 行后没空行）——一镜一段，`[Shot N]` 之间空一行"
                               % (sid, prev_shot + 1))
                prev_shot = i
        shots = [l.strip() for l in blocks["detailed_description:"] if l.strip()]
        if not shots or not shots[0].lower().startswith("[shot"):
            bad.append("%s：detailed_description 第一行不是 [Shot N]"
                       "（风格/画幅/禁止项要放进 retention_analysis）" % sid)
        ret = "\n".join(blocks["retention_analysis:"])
        subj = "\n".join(blocks["subject_definitions:"])
        subj_low = subj.lower()
        if "无字幕" not in ret and "no on-screen text" not in ret.lower():
            bad.append("%s：retention_analysis 缺无字幕声明" % sid)

        # ⑧ 风格句（2026-11-27 用户要求）：用户填了画风就照抄，没填写实默认「真人实拍电影质感」。
        #    这里只查「有没有风格句」，不查风格内容——风格归属是用户定的，脚本不评判画风对不对。
        ret_low = ret.lower()
        if not any(w in ret for w in ("风格", "质感", "画质", "渲染", "写实", "二次元", "动画", "动漫")) \
                and not any(w in ret_low for w in ("style", "texture", "look", "render", "cinematic")):
            bad.append("%s：retention_analysis 缺风格句——用户填了画风就原样照抄（如「国漫 3D 动画三渲二风格，"
                       "虚幻 5 引擎质感」），用户没填就写实默认「真人实拍电影质感」" % sid)
        if "本段开场" not in txt and "opening" not in txt.lower():
            bad.append("%s：缺「本段开场」（每段重写站位与姿势，写在场景条末尾）" % sid)
        if "音色" in ret or "voice (" in ret.lower():
            bad.append("%s：retention_analysis 里还有音色行（音色要写进该人物自己的 "
                       "subject_definitions 条里）" % sid)
        subj_items = [l for l in blocks["subject_definitions:"] if SUBJECT_HEAD_RE.match(l.strip())]
        if not subj_items:
            bad.append("%s：subject_definitions 里没有 <Subject N> 条目" % sid)
        if "说话人" not in subj and "speaker" not in subj_low:
            bad.append("%s：subject_definitions 没写说话人（每条人物要写「S1是说话人…固定音色：…」"
                       "或「S2不是说话人，无台词」）" % sid)
        spk = sorted(set(re.findall(r"\((S\d+)\)\s*says:", txt))
                     | set(re.findall(r"(?<![A-Za-z0-9])(S\d+)\s*[^\s，。；]{0,12}\s*says:", txt)))
        if spk and "音色" not in subj and "voice" not in subj_low:
            bad.append("%s：有台词但 subject_definitions 里没有固定音色句（说话人条必须带）" % sid)
        for word in ("fully_preserved", "continuity_in"):
            if word in txt:
                bad.append("%s：还有 %s（五块式已取消）" % (sid, word))

        # ⑤ 拆段拆镜最小粒度（2026-11-27 用户要求）：一句话 / 一个微动作不许单独成段，
        #    也不许把一个微表情拆成一镜一句。
        sec = 0
        try:
            sec = int(seg.get("sec") or 0)
        except Exception:
            sec = 0
        dlg = "".join(re.findall(r"<d>\s*\[Chinese\](.*?)</d>", txt, re.S))
        dlg_len = len(re.sub(r"\s+", "", dlg))
        real_shots = [l for l in shots if l.lower().startswith("[shot")]
        if dlg_len and dlg_len <= 6 and len(real_shots) <= 1 and sec < 10:
            bad.append("%s：疑似「一句短台词单独成段」（台词仅 %d 字、%d 镜、%d 秒）——"
                       "按铁律 25 并进相邻段" % (sid, dlg_len, len(real_shots), sec))
        if not dlg_len and len(real_shots) <= 1 and sec and sec < 7:
            bad.append("%s：疑似「一个微动作单独成段」（%d 镜、%d 秒、无台词）——"
                       "按铁律 25 并进相邻段" % (sid, len(real_shots), sec))
        if len(real_shots) >= 2 and sec:
            avg = float(sec) / len(real_shots)
            if avg < 2.5:
                bad.append("%s：镜头切碎了（%d 镜 / %d 秒，平均 %.1f 秒/镜）——"
                           "微表情 / 眼神 / 小动作并进同一镜，别一镜一句" % (sid, len(real_shots), sec, avg))

        # ⑫ 一段最多 4 个 Shot（2026-11-30 用户钦定）：第 5 镜就是剧情没压缩，先并镜再谈拆段。
        # ⑬ 同一人连说不拆镜（2026-11-30 用户钦定）：同一人连续台词 ≤30 字必须挤进同一镜，
        #    中间不许插别人镜头（反打对方反应 / 别人动作都不行）；别人的反应镜只放在他说完之后。
        if len(real_shots) > 4:
            bad.append("%s：一段 %d 个 Shot（上限 4）——先把同一人的连续台词并进一镜，"
                       "并完还超就说明这段该按语速上限拆段，不许靠加镜把一句话摊开"
                       % (sid, len(real_shots)))
        shot_spk = {}
        for idx, line in enumerate(real_shots):
            mm = re.search(r"(?<![A-Za-z0-9])(S\d+)[^，。；,;:：]{0,14}says:", line)
            if not mm:
                continue
            d = "".join(re.findall(r"<d>\s*\[Chinese\](.*?)</d>", line, re.S))
            # 只数字，不算标点：用户说的「30 字以内」指台词字数
            n = len(re.sub(r"[\s，。！？、；：,.!?;:\"'“”‘’…—\-（）()]", "", d))
            shot_spk[idx] = (mm.group(1), n)
        # 1) 同一人连说被切到相邻两镜（中间没人插话）——30 字以内必须并成一镜
        for idx in sorted(shot_spk):
            if idx + 1 not in shot_spk:
                continue
            spk, n1 = shot_spk[idx]
            spk2, n2 = shot_spk[idx + 1]
            if spk != spk2:
                continue
            if n1 + n2 <= 30:
                bad.append("%s：%s 连说 %d 字被切成相邻两镜（第 %d、%d 镜）——同一人 30 字以内"
                           "必须写在同一个 [Shot N] 里，一口气说完，不要为换角度切镜"
                           % (sid, spk, n1 + n2, idx + 1, idx + 2))
        # 2) 同一人说话中间夹了无台词的镜（对方的反打反应 / 别人的动作）——不许插
        by_spk = {}
        for idx, (spk, _n) in shot_spk.items():
            by_spk.setdefault(spk, []).append(idx)
        for spk, idxs in by_spk.items():
            idxs.sort()
            for a, b in zip(idxs, idxs[1:]):
                if b - a <= 1:
                    continue
                silent = [i for i in range(a + 1, b) if i not in shot_spk]
                if silent:
                    bad.append("%s：%s 说话中间夹了无台词的镜（第 %d–%d 镜之间的第 %s 镜）——"
                               "一人连说不插他人动作 / 反应镜，别人的反应只放在他说完之后"
                               % (sid, spk, a + 1, b + 1,
                                  "、".join(str(i + 1) for i in silent)))
                    break

        # ⑭ 无台词镜句末静音闸（2026-11-30 用户钦定）：没有 `says:` / `<d>` 的镜，句末必须原样挂
        #    【Important: NO dialogue in this shot, mouth closed, no lip movement, do NOT repeat previous line】；
        #    有台词的镜一律不许挂（两样同时出现就是写错）。写法必须一字不改，便于模型识别。
        for line in real_shots:
            low = line.lower()
            has_dlg = ("says:" in low) or ("<d>" in low)
            has_gate = NO_DLG_GATE_KEY in low
            try:
                no = int(re.match(r"\s*\[shot\s*(\d+)\]", line, re.I).group(1))
            except Exception:
                no = 0
            if has_dlg and has_gate:
                bad.append("%s：第 %d 镜有台词却挂了静音闸——有台词的镜不许加，会跟台词打架"
                           % (sid, no))
            elif not has_dlg and not has_gate:
                bad.append("%s：第 %d 镜没有台词，句末缺静音闸——原样补上 `%s`"
                           % (sid, no, NO_DLG_GATE))
            elif has_gate and NO_DLG_GATE not in line:
                bad.append("%s：第 %d 镜的静音闸写法不一致——原样照抄 `%s`（全角【】、大小写照抄）"
                           % (sid, no, NO_DLG_GATE))

        # ⑥ 语速（2026-11-27 用户钦定）：正常叙事 3～4 字/秒（按 3.5 排），吵架 / 急促 4.5～5 字/秒。
        #    超出 5 字/秒 = 塞不下（观众听不清）；低于 2 字/秒 = 拉长空等（墨迹拖沓，先并段）。
        if dlg_len and sec:
            rate = float(dlg_len) / sec
            if rate > 5.0:
                bad.append("%s：台词太挤（%d 字 / %d 秒 = %.1f 字/秒，上限 5.0）——"
                           "要么加时长、要么按吵架档 4.5～5 重排、要么真的装不下才拆段"
                           % (sid, dlg_len, sec, rate))
            elif rate < 2.0 and sec >= 8:
                bad.append("%s：台词太稀（%d 字 / %d 秒 = %.1f 字/秒，正常档 3.5）——"
                           "墨迹拖沓，先把相邻短段并进来 / 补台词，别靠拉长时间空等"
                           % (sid, dlg_len, sec, rate))

        # ⑦ 景别必须点名主体（2026-11-27 用户要求；2026-11-30 改口径为「S编号+名字」）：
        #    写「正面近景，胸口以上入镜」而不说是谁，等于把「挑哪张脸」交给模型。
        #    景别 / 入镜范围句里必须有 S<编号>[名字]、<Subject N> 或角色名。
        # ⑨ 禁代词（2026-11-30 用户要求）：[Shot] 里不许用「他 / 她 / 对方」指人，必须写死 S编号+名字，
        #    否则模型会把人物搅在一起。台词行由上面的 is_dialogue 跳过。
        PRONOUN_RE = re.compile(r"(?<![其吉任排])[他她]|对方|对面人物|这人|那人")
        for line in real_shots:
            body = re.sub(r"^\[shot\s*\d+\]\s*", "", line.strip(), flags=re.I)
            head = "，".join(re.split(r"[，。；,;]", body)[:3])
            if any(w in body for w in ("says:",)):
                body = body.split("says:")[0]
            m_pr = PRONOUN_RE.search(body)
            if m_pr:
                bad.append("%s：Shot 里用了代词「%s」指人——一律写死 S编号+名字（如 S2吕骁），"
                           "代词会让模型混淆人物" % (sid, m_pr.group(0)))
            if not any(w in head.lower() for w in SHOT_SIZE_WORDS):
                continue
            has_sub = re.search(r"(?:^|[^A-Za-z0-9])S\d+", head) or re.search(r"<Subject\s*\d+>", head, re.I)
            has_name = any(nm and nm in head for nm in NAMES)
            if not (has_sub or has_name):
                bad.append("%s：Shot 开头没写是谁（「%s」）——景别 / 入镜范围必须点名 "
                           "S编号+名字（如 S1王伯当），不许只写「胸口以上入镜」" % (sid, head[:44]))
    return bad


# ------------------------------------------------------------------ 参考图排序
# 2026-11-26 用户要求：subject_definitions 里先人物、再场景、再道具；
# <Subject N> / <Picture N> 按同一顺序编号，refs 也按这个顺序连 H3 参考图槽位。
KIND_ORDER = {"character": 0, "scene": 1, "prop": 2}

# 2026-11-27 晚用户要求：输出结构改为五块（subject_definitions 恢复，summary 取消）
# 2026-11-27 用户要求：景别句必须点名主体，不许只写「胸口以上入镜」
# 2026-11-30 用户改口径：主体写法固定为「S编号+名字」（如 S1王伯当），并禁代词
SHOT_SIZE_WORDS = ("近景", "特写", "中景", "过肩", "入镜", "close-up", "medium shot",
                   "wide shot", "two-shot", "over-the-shoulder")
NAMES = []

# 2026-11-30 用户钦定：没有台词的 [Shot N] 句末必须原样挂这句静音闸（中英两版都挂）
NO_DLG_GATE = ("【Important: NO dialogue in this shot, mouth closed, "
               "no lip movement, do NOT repeat previous line】")
NO_DLG_GATE_KEY = "no dialogue in this shot"

REQUIRED_BLOCKS = ("subject_definitions:", "retention_analysis:", "detailed_description:",
                   "overall_soundscape:", "non_diegetic_music:")
DEPRECATED_BLOCKS = ("summary:",)
BLOCK_HEADS = REQUIRED_BLOCKS + DEPRECATED_BLOCKS


def split_h3_blocks(text):
    """把提示词按 `xxx:` 顶格块名切成 {块名: [行…]}（保持出现顺序）。"""
    out = {}
    cur = None
    for ln in str(text or "").splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*:\s*$", ln)
        if m:
            cur = m.group(1) + ":"
            out.setdefault(cur, [])
            continue
        if cur:
            out[cur].append(ln)
    return out
BLOCK_HEAD_RE = re.compile(r"^\s*(%s)" % "|".join(re.escape(b) for b in BLOCK_HEADS))
SUBJECT_HEAD_RE = re.compile(r"^\s*<Subject\s*(\d+)>")


def order_refs(refs, kind_of):
    """按 人物 → 场景 → 道具 稳定排序。返回 (新 refs, perm)，perm[新位次] = 旧位次。"""
    perm = sorted(range(len(refs)),
                  key=lambda i: (KIND_ORDER.get(str(kind_of.get(refs[i]) or ""), 9), i))
    return [refs[i] for i in perm], perm


def _remap_subject_pics(text, old2new):
    """按 old→new（0 基）重编号 <Subject N> / <Picture N> / (SN) / 裸写 S1、S2。"""
    def rep(pat, fmt):
        def f(m):
            n = int(m.group(1))
            return fmt % (old2new.get(n - 1, n - 1) + 1)
        return re.sub(pat, f, text)
    text = rep(r"<Subject\s*(\d+)>", "<Subject %d>")
    text = rep(r"<Picture\s*(\d+)>", "<Picture %d>")
    text = rep(r"\(S(\d+)\)", "(S%d)")
    # 五块式的 subject_definitions 里写「S1是说话人 / S2不是说话人」，没有括号也要跟着重编号
    text = rep(r"(?<![A-Za-z0-9])S(\d+)(?![0-9])", "S%d")
    return text


def _reorder_block_lines(body, old2new):
    """块内以 <Subject N> 开头的条目按新位次重排；条目之间的空行收掉，块尾空行保留一行。"""
    heads = [i for i, ln in enumerate(body) if SUBJECT_HEAD_RE.match(ln)]
    if not heads:
        return body
    items, tail = [], []
    for k, i in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(body)
        lines = list(body[i:end])
        trail = []
        while lines and not lines[-1].strip():
            trail.append(lines.pop())
        n = int(SUBJECT_HEAD_RE.match(lines[0]).group(1))
        items.append((old2new.get(n - 1, n - 1), i, lines))
        tail = trail or tail
    items.sort(key=lambda x: (x[0], x[1]))
    out = list(body[:heads[0]])
    for _, _, lines in items:
        out.extend(lines)
    out.extend(tail[:1])
    return out


def reorder_subjects_in_text(text, perm):
    """perm[新位次] = 旧位次：把 subject_definitions / retention_analysis 排成
    人物→场景→道具，并把 <Subject N>/<Picture N>/(SN) 重编号成新位次。
    顺序本来就对时原样返回。返回 (新文本, 是否改动)。"""
    n = len(perm)
    if n <= 1 or perm == list(range(n)):
        return text, False
    old2new = {old: new for new, old in enumerate(perm)}
    lines = text.split("\n")
    blocks, cur_name, cur_lines = [], None, []
    for ln in lines:
        m = BLOCK_HEAD_RE.match(ln)
        if m:
            blocks.append((cur_name, cur_lines))
            cur_name, cur_lines = m.group(1), [ln]
        else:
            cur_lines.append(ln)
    blocks.append((cur_name, cur_lines))
    out = []
    for name, blines in blocks:
        if name in ("subject_definitions:", "retention_analysis:") and blines:
            out.extend([blines[0]] + _reorder_block_lines(blines[1:], old2new))
        else:
            out.extend(blines)
    return _remap_subject_pics("\n".join(out), old2new), True


def build(board, addr):
    log("1) 读分镜：资产 %d 个，分镜 %d 段" % (
        len(board.get("assets") or []), len(board.get("segments") or [])))

    ratio = str(board.get("ratio") or "16:9")
    lo = int(board.get("segSecMin") or 6)
    hi = int(board.get("segSecMax") or 15)

    log("2) 探活 ComfyUI")
    ok, info = comfy_api.ping(addr)
    if not ok:
        raise RuntimeError("ComfyUI 不在线：%s" % info)
    log("   " + info)

    log("3) 读【本地全自动短剧SKILL控制设置】")
    sk = read_skill_settings(addr)
    ac, vc = sk["asset"], sk["video"]
    log("   资产图：语言=%s 比例=%s 分辨率=%s" % (ac["lang"], ac["ratio"], ac["mp"]))
    log("   人物前置词：%s" % ((ac.get("personPrefix") or "").replace("\n", " ")[:60] or "（空，不加）"))
    log("   视频：  比例=%s 分辨率=%s 提示词语言=%s（块名/结构标签仍用英文）"
        % (vc["ratio"], vc["mp"], vc["lang"]))

    log("3b) H3 提示词自检（按设置语言 %s 那一版）" % vc["lang"])
    warns = lint_prompts(board, vc["lang"])
    if warns:
        log("   [!] 有 %d 处 H3 提示词不合规（按 minimax-h3-prompt 改：Shot 里人物写「S编号+名字」如 S1王伯当、"
            "禁「他/她/对方」指人、有图写「外貌衣着形象严格参考图"
            "<Picture N>」、删 Negative 尾块、Shot 不写时间码、每段重写开场站位、禁「仍然/依旧/如前」、"
            "台词前留 `S1王伯当 says:`、音色写进 subject_definitions）：" % len(warns))
        for w in warns[:8]:
            log("       " + w)
        if len(warns) > 8:
            log("       …（另有 %d 处）" % (len(warns) - 8))
    else:
        log("   H3 提示词自检：通过")

    log("4) 读 API 注册表，确定 t2i / video 两套")
    t2i = api_of(addr, "t2i", board.get("t2iApi"))
    video = api_of(addr, "video", board.get("videoApi"))
    log("   t2i=%s(%s)  video=%s(%s)" % (
        t2i["id"], t2i["name"], video["id"], video["name"]))

    t2i_prompt_key = (t2i.get("bind") or {}).get("prompt") or ""
    vid_prompt_key = (video.get("bind") or {}).get("prompt") or ""
    vid_image_key = (video.get("bind") or {}).get("image") or ""
    if not t2i_prompt_key or not vid_prompt_key:
        raise RuntimeError("API 缺 prompt 绑定，没法填提示词")
    t2i_mp_key = pick_mp_key(t2i.get("expose"))
    vid_mp_key = pick_mp_key(video.get("expose"))
    log("5) 提示词槽位：t2i=%s  video=%s  参考图=%s；分辨率槽 t2i=%s / video=%s" % (
        t2i_prompt_key, vid_prompt_key, vid_image_key or "（这套 API 不收参考图）",
        t2i_mp_key or "无", vid_mp_key or "无"))

    # 画幅 / 分辨率一律按设置写，不按 board.ratio（设置是用户钦定的全局开关）
    t2i_ar_key, t2i_ar_val = pick_enum(
        t2i.get("expose"), ["比例", "画幅", "aspect"], ac["ratio"])
    vid_ar_key, vid_ar_val = pick_enum(
        video.get("expose"), ["比例", "画幅", "aspect"], vc["ratio"])
    if not t2i_ar_key or not vid_ar_key:
        log("   [!] 设置里的比例没在 API 枚举里找到，沿用 API 默认值")
    vid_dur_key = next((e["key"] for e in (video.get("expose") or [])
                        if any(k in str(e.get("label") or "") for k in ("时长", "秒数", "duration"))), None)
    log("6) 画幅：资产 %s→%s / 视频 %s→%s；分辨率：%s / %s；时长键=%s" % (
        ac["ratio"], t2i_ar_val, vc["ratio"], vid_ar_val,
        ac["mp"], vc["mp"], vid_dur_key))

    nodes, links = [], []
    seq = [0]

    def nid(prefix):
        seq[0] += 1
        return "%s%d" % (prefix, seq[0])

    def link(a, b):
        links.append({"id": nid("l"), "from": a, "to": b, "fromSlot": 0, "toPort": ""})

    def params_for(prompt_key, text, ar_key, ar_val, extra=None):
        p = {}
        # 只写「与本次相关的」参数：提示词 + 比例 + 额外项，其余留给 API 默认。
        # 这样改一套 API 不会把上一套的一堆旧参数带过来。
        p[prompt_key] = text
        if ar_key and ar_val:
            p[ar_key] = ar_val
        for k, v in (extra or {}).items():
            if k:
                p[k] = v
        return p

    def mp_extra(key, text):
        v = mp_value(text)
        return {key: v} if key and v is not None else {}

    assets = board.get("assets") or []
    segments = board.get("segments") or []
    asset_kind = {a.get("id"): a.get("kind") for a in assets if a.get("id")}
    asset_name = {a.get("id"): (a.get("name") or a.get("id")) for a in assets if a.get("id")}

    # 布局：最左一张完整剧本文本卡；往右依次是资产列、分镜列。
    ROW = 560          # 每个资产 / 每段占用的行高
    SCRIPT_X = 80
    AX, GX = 580, 940        # 资产：提示词卡 x / 文生图卡 x
    SX, VX = 1400, 1760             # 分镜：提示词卡 x / 视频卡 x（视频卡自己播放，不再挂输出卡）

    # 剧本卡：把用户给的整段对白原文铺在最左边，只读，方便写词时对照
    log("7) 左侧铺完整剧本文本卡")
    script = board.get("script")
    if isinstance(script, list):
        script = "\n".join(str(x) for x in script)
    script = str(script or "").strip()
    if not script:
        # 兼容只给了分段对白、没给整段剧本的 board
        script = "\n".join(str(s.get("dialogue") or s.get("lines") or "").strip()
                           for s in segments if isinstance(s, dict)).strip()
    if script:
        sh = min(900, max(520, 150 + len(script) // 2))
        nodes.append({"id": nid("s"), "type": "script", "x": SCRIPT_X, "y": 80,
                      "w": 440, "h": sh, "title": "完整剧本",
                      "params": {"text": script}})
        log("   剧本 %d 字 → 卡片高 %d" % (len(script), sh))
    else:
        log("   [!] board 里没有 script / dialogue，跳过剧本卡")

    # 资产区：每个资产 = 提示词卡 + 文生图卡，提示词卡 → 文生图卡
    log("8) 铺资产区（提示词卡 → 文生图卡）")
    asset_img = {}
    for i, a in enumerate(assets):
        aid = a.get("id")
        if not aid:
            raise RuntimeError("资产缺 id：%s" % str(a)[:80])
        aname = str(a.get("name") or aid)
        prompt_text = prompt_for(a, ac["lang"])
        if not prompt_text:
            raise RuntimeError("资产 %s 没写提示词（prompt / promptZh 都要有）" % aid)
        if str(a.get("kind") or "") == "character":
            before = prompt_text
            prompt_text = apply_person_prefix(prompt_text, ac.get("personPrefix"))
            if prompt_text != before:
                log("   %s 人物资产：已前置 %d 字" % (aid, len(str(ac.get("personPrefix") or ""))))
        y = 80 + i * ROW

        pc = nid("p")
        nodes.append({"id": pc, "type": "prompt", "x": AX, "y": y,
                      "w": 320, "h": 250, "title": aname + "提示词",
                      "params": {"text": prompt_text}})

        gc = nid("g")
        nodes.append({"id": gc, "type": "t2i", "x": GX, "y": y,
                      "w": 340, "h": 430, "title": aname, "apiId": t2i["id"],
                      "apiName": t2i["name"],
                      "params": params_for(t2i_prompt_key, prompt_text,
                                           t2i_ar_key, t2i_ar_val,
                                           mp_extra(t2i_mp_key, ac["mp"]))})
        link(pc, gc)
        asset_img[aid] = gc
        log("   %s %s → %s（标题：%s提示词 / %s）" % (aid, aname, gc, aname, aname))

    # 分镜区：每段 = 提示词卡 → 视频卡；该段引用的资产图 → 视频卡
    # 视频卡自己就能播放成片，后面不再挂「输出」卡（2026-11-26 用户要求）
    log("9) 铺分镜区（提示词卡 → 视频卡；资产图 → 视频卡）")
    if not vid_image_key:
        log("   [!] 这套 video API 不收参考图，资产图只出图、不接进视频")
    for i, s in enumerate(segments):
        sid = s.get("id")
        if not sid:
            raise RuntimeError("分镜缺 id：%s" % str(s)[:80])
        stitle = str(s.get("title") or sid)
        # 视频提示词语言跟随【视频生成设置 → 提示词语言】（2026-11-29 用户改口径）：
        # 选 zh 取 promptZh、选 en 取 prompt；缺那一版才退回另一版并告警。
        prompt_text = prompt_for(s, vc["lang"])
        want = str(s.get("promptZh") if vc["lang"] == "zh" else s.get("prompt") or "").strip()
        if prompt_text and prompt_text != want:
            log("   [!] %s 没有 %s 版正文，退回另一版送模型（按设置补 %s 版）"
                % (sid, "中文" if vc["lang"] == "zh" else "英文",
                   "promptZh" if vc["lang"] == "zh" else "prompt"))
        if not prompt_text:
            raise RuntimeError("分镜 %s 没写提示词（prompt / promptZh 都要有）" % sid)

        # 参考图与 Subject 统一排序：人物 → 场景 → 道具（2026-11-26 用户要求）
        refs = list(s.get("refs") or [])
        refs, perm = order_refs(refs, asset_kind)
        if perm != list(range(len(perm))):
            prompt_text, _ = reorder_subjects_in_text(prompt_text, perm)
            log("   %s 参考图/Subject 重排为 人物→场景→道具：%s（<Picture 1..%d> 同步重编号）"
                % (sid, "、".join(str(asset_name.get(r) or r) for r in refs), len(refs)))
        y = 80 + i * ROW

        pc = nid("p")
        nodes.append({"id": pc, "type": "prompt", "x": SX, "y": y,
                      "w": 320, "h": 250, "title": "Minimax H3提示词",
                      "params": {"text": prompt_text}})

        extra = mp_extra(vid_mp_key, vc["mp"])
        if vid_dur_key:
            extra[vid_dur_key] = gen_sec(s.get("sec") or 8, lo, hi)
        vc_node = nid("v")
        nodes.append({"id": vc_node, "type": "video", "x": VX, "y": y,
                      "w": 340, "h": 500, "title": stitle, "apiId": video["id"],
                      "apiName": video["name"],
                      "params": params_for(vid_prompt_key, prompt_text,
                                           vid_ar_key, vid_ar_val, extra)})
        link(pc, vc_node)

        if vid_image_key:
            if not refs:
                raise RuntimeError(
                    "分镜 %s 没挂 refs，H3 会拿工作流里的占位图跑（必连输入）。"
                    "请给每段填 refs（资产 id 列表）" % sid)
            for ref in refs:
                if ref not in asset_img:
                    raise RuntimeError("分镜 %s 引用了不存在的资产：%s" % (sid, ref))
                link(asset_img[ref], vc_node)

        log("   %s %s → 时长 %ss → %s（参考图 %d 张，标题：%s）" % (
            sid, stitle, extra.get(vid_dur_key), vc_node, len(refs), stitle))

    # view 交给画布前端自动 fit（free/new 接口不收 view，写了也会被忽略）
    xs = [n["x"] for n in nodes] + [n["x"] + n["w"] for n in nodes]
    ys = [n["y"] for n in nodes] + [n["y"] + n["h"] for n in nodes]
    log("   布局包围盒 %dx%d（打开时画布自动适应视图）" % (
        max(xs) - min(xs), max(ys) - min(ys)))

    doc = {
        "name": board.get("name") or board.get("title") or "短剧画布",
        # auto = 技能搭的「自动短剧画布」：运行=全部按序排队，停止=连队列一起清
        "kind": "auto",
        "view": {"x": 0, "y": 0, "k": 1},
        "nodes": nodes,
        "links": links,
    }
    log("10) 画布装配完成：节点 %d 个（提示词 %d / 生成 %d / 剧本 %d），连线 %d 条" % (
        len(nodes),
        len([n for n in nodes if n["type"] == "prompt"]),
        len([n for n in nodes if n["type"] in ("t2i", "i2i", "video")]),
        len([n for n in nodes if n["type"] == "script"]),
        len(links)))
    return doc


# ------------------------------------------------------------------ 提交
def submit(addr, doc, overwrite=True):
    log("11) 提交到 ComfyUI：/drama/api/free/new（kind=%s）" % doc.get("kind", "free"))
    payload = {
        "name": doc["name"],
        "kind": doc.get("kind", "free"),
        "nodes": doc["nodes"],
        "links": doc["links"],
        "view": doc["view"],
        "overwrite": bool(overwrite),
    }
    res = comfy_api._call(
        addr, "/drama/api/free/new",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, timeout=60) or {}
    if res.get("error"):
        raise RuntimeError("建画布失败：%s" % res["error"])
    cid = ((res.get("canvas") or {}).get("id")) or doc["name"]
    log("12) 建好：%s（%s 节点，类型=%s）" % (
        cid, (res.get("canvas") or {}).get("snapshot"),
        (res.get("canvas") or {}).get("kind", doc.get("kind", "free"))))
    # ?mode=free 让页面直接进自由画布，不受浏览器上次模式影响
    return cid, "%s/drama/canvas?mode=free" % comfy_api.normalize(addr)


def probe(addr):
    ok, info = comfy_api.ping(addr)
    print("ComfyUI:", "在线" if ok else "离线", info)
    if not ok:
        return
    d = comfy_api._call(addr, "/drama/api/apis", timeout=30) or {}
    print("defaults:", d.get("defaults"))
    for a in d.get("apis") or []:
        print("  %-24s %-10s %s" % (a.get("id"), a.get("kind"), a.get("name")))
    s = read_skill_settings(addr)
    a, v = s["asset"], s["video"]
    print("SKILL 控制设置: 资产=%s/%s/%s 人物前置词=%d字 / 视频=%s/%s/%s" % (
        a["lang"], a["ratio"], a["mp"], len(str(a.get("personPrefix") or "")),
        v["lang"], v["ratio"], v["mp"]))


def main():
    ap = argparse.ArgumentParser(description="把提示词装配成 ComfyUI 自由画布")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("template", help="打印空白 board.json 模板")

    p = sub.add_parser("probe", help="探活 + 列可用 API")
    p.add_argument("--addr", default=DEFAULT_ADDR)

    b = sub.add_parser("build", help="装配并提交画布")
    b.add_argument("--board", required=True, help="board.json 路径")
    b.add_argument("--addr", default=DEFAULT_ADDR)
    b.add_argument("--dry", action="store_true", help="只打印画布，不提交")
    b.add_argument("--no-overwrite", action="store_true", help="同名画布不覆盖")
    b.add_argument("--quiet", action="store_true", help="关掉逐步调试输出")

    args = ap.parse_args()
    cmd = args.cmd or "template"

    if cmd == "template":
        print(json.dumps(template(), ensure_ascii=False, indent=2))
        return

    if cmd == "probe":
        probe(args.addr)
        return

    global DEBUG
    if args.quiet:
        DEBUG = False
    with open(args.board, encoding="utf-8") as f:
        board = json.load(f)

    doc = build(board, comfy_api.normalize(args.addr))
    if args.dry:
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return
    cid, url = submit(comfy_api.normalize(args.addr), doc,
                      overwrite=not args.no_overwrite)
    print(json.dumps({"ok": True, "canvas": cid, "url": url,
                      "name": doc["name"], "nodes": len(doc["nodes"]),
                      "links": len(doc["links"])}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
