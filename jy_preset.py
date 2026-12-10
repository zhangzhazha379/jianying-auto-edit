# -*- coding: utf-8 -*-
"""
把剪映「组合预设」(User Data/Presets/Combination/Presets) 套到文字上：
  - 读取预设里的文字片段、动画、音效、关键帧
  - 按「去重后的文字」作为可替换槽位（？、引号等符号槽位保持不变）
  - 把预设的时间轴按说话时间做分段线性拉伸（每一句出现时间 = 该句开口时间）
  - 换字后按字数自动缩放，防止出画；配色按高亮词或按比例映射
"""
import os, json, copy, uuid, glob

PRESET_ROOT = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data\Presets\Combination\Presets"
JY = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data"
HERE = os.path.dirname(os.path.abspath(__file__))
FIXED_CHARS = set("？?“”\"'「」『』 \n　,.，。!！·VS")
SFX_SUBS = {"空灵水滴声音效": "空灵的水滴声", "空灵水滴回响声音效": "水滴回响声音效", "综艺 沙锤": "综艺悬疑 沙锤长",
            "发条旋钮转动齿轮": "一滴水滴声", "发条转动": "一滴水滴声"}

_font_idx = None
_audio_idx = None


def _uid():
    return str(uuid.uuid4()).upper()


def font_index():
    global _font_idx
    if _font_idx is None:
        _font_idx = {}
        for p in glob.glob(os.path.join(JY, "Cache", "effect", "*", "*", "*")):
            if p.lower().endswith((".ttf", ".otf", ".ttc")):
                _font_idx[p.split(os.sep)[-3]] = p.replace("\\", "/")
    return _font_idx


def audio_index():
    global _audio_idx
    if _audio_idx is None:
        _audio_idx = {}
        pats = [os.path.join(JY, "Projects", "com.lveditor.draft", "*", "materials", "audio", "*"),
                os.path.join(JY, "Cache", "music", "*"), os.path.join(JY, "Cache", "**", "*.mp3")]
        for pat in pats:
            for p in glob.glob(pat, recursive=True):
                _audio_idx.setdefault(os.path.basename(p).lower(), p)
    return _audio_idx


def _local_effect(a):
    """预设是别人电脑导出的，动画路径不存在时，到本机剪映缓存里按资源ID找"""
    cache = os.path.join(JY, "Cache", "effect")
    for key in (a.get("resource_id"), a.get("id"), a.get("third_resource_id")):
        if not key:
            continue
        d = os.path.join(cache, str(key))
        if os.path.isdir(d):
            subs = [x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))]
            if subs:
                return os.path.join(d, subs[0]).replace("\\", "/")
    return None


def is_fixed(text):
    t = text.strip()
    return len(t) == 0 or all(c in FIXED_CHARS for c in t)


def load(name):
    p = os.path.join(PRESET_ROOT, name, "preset_draft", "draft_content.json")
    d = json.load(open(p, encoding="utf-8"))
    if d.get("materials", {}).get("drafts"):
        d = d["materials"]["drafts"][0]["draft"]
    m = d["materials"]
    idx = {it["id"]: (k, it) for k, v in m.items() if isinstance(v, list) for it in v if isinstance(it, dict) and "id" in it}
    texts, audios = [], []
    for ti, t in enumerate(d["tracks"]):
        for s in t["segments"]:
            k, mat = idx.get(s["material_id"], (None, None))
            if mat is None:
                continue
            tr = s.get("target_timerange") or {}
            st = tr.get("start") or 0
            du = tr.get("duration") or 0
            if t["type"] == "text" and k == "texts":
                c = json.loads(mat["content"])
                texts.append({"seg": s, "mat": mat, "content": c, "st": st, "du": du, "track": ti,
                              "refs": [idx[r] for r in s.get("extra_material_refs", []) if r in idx]})
            elif t["type"] == "audio" and k == "audios":
                audios.append({"seg": s, "mat": mat, "st": st, "du": du})
    texts.sort(key=lambda x: (x["st"], x["track"]))
    slots = []
    for x in texts:
        if not is_fixed(x["content"]["text"]) and x["content"]["text"] not in slots:
            slots.append(x["content"]["text"])
    return {"name": name, "dur": d.get("duration") or max([x["st"] + x["du"] for x in texts] + [1]),
            "texts": texts, "audios": audios, "slots": slots}


def _fill(style):
    try:
        return tuple(round(v, 3) for v in style["fill"]["content"]["solid"]["color"][:3])
    except Exception:
        return None


def _set_fill(style, hexcol):
    h = hexcol.lstrip("#")
    rgb = [round(int(h[i:i + 2], 16) / 255, 6) for i in (0, 2, 4)]
    style.setdefault("fill", {}).setdefault("content", {})["render_type"] = "solid"
    style["fill"]["content"].setdefault("solid", {})["color"] = rgb


def _restyle(content, new_text, highlights, accent_default, color_override):
    styles = content["styles"]
    old = content["text"]
    Lp = max(1, len(old))
    per = [None] * Lp
    for st in styles:
        a, b = st.get("range", [0, Lp])
        for i in range(max(0, a), min(Lp, b)):
            per[i] = st
    first = styles[0]
    per = [p or first for p in per]
    white = (1.0, 1.0, 1.0)
    base = next((s for s in styles if _fill(s) == white), first)
    accent = next((s for s in styles if _fill(s) not in (white, None)), None)
    n = len(new_text)
    out = []
    if highlights:
        mark = [False] * n
        for sub in highlights:
            i = new_text.find(sub)
            if i >= 0:
                for k in range(i, i + len(sub)):
                    mark[k] = True
        for i in range(n):
            if mark[i]:
                if accent is not None and accent is not base:
                    out.append(copy.deepcopy(accent))
                else:
                    s = copy.deepcopy(base); _set_fill(s, accent_default); out.append(s)
            else:
                out.append(copy.deepcopy(base))
    elif len(styles) > 1:
        for i in range(n):
            out.append(copy.deepcopy(per[min(Lp - 1, int(i * Lp / max(1, n)))]))
    else:
        out = [copy.deepcopy(first) for _ in range(n)]
    if color_override:
        for s in out:
            _set_fill(s, color_override)
    merged = []
    for i, s in enumerate(out):
        key = json.dumps({k: v for k, v in s.items() if k != "range"}, sort_keys=True, ensure_ascii=False)
        if merged and merged[-1][0] == key:
            merged[-1][3] = i + 1          # 延长这一段的结束位置（之前误写成了起始位置，导致范围反了）
        else:
            merged.append([key, s, i, i + 1])
    res = []
    for key, s, a, b in merged:
        s = copy.deepcopy(s); s["range"] = [a, b]; res.append(s)
    return res


def _fix_fonts(styles):
    fi = font_index()
    for s in styles:
        f = s.get("font") or {}
        if f.get("path") and not os.path.exists(f["path"]) and str(f.get("id")) in fi:
            f["path"] = fi[str(f["id"])]


def apply(D, name, lines, starts, end, *, highlights=None, offset=(0.0, 0.0), color=None, sfx=True,
          sfx_vol=1.0, only_slots=None, text_track=None, audio_track=None, accent="#edc65d", max_width=960):
    """lines: 每个槽位要放的文字；starts: 每个槽位出现的时间(秒)；end: 这组字幕结束时间(秒)"""
    from jy_builder import us
    P = load(name)
    slots = P["slots"]
    use = list(range(len(slots))) if only_slots is None else list(only_slots)
    if len(lines) != len(use):
        raise ValueError(f"{name}: 槽位 {len(use)} 个 {slots}，给了 {len(lines)} 句")
    slot_text = {slots[k]: lines[i] for i, k in enumerate(use)}
    slot_hl = {slots[k]: (highlights[i] if highlights else None) for i, k in enumerate(use)}
    first_st = {}
    for x in P["texts"]:
        first_st.setdefault(x["content"]["text"], x["st"])
    # 时间拉伸锚点
    t0 = us(starts[0]); t_end = us(end)
    base_p = first_st[slots[use[0]]]
    anchors = [(base_p, t0)]
    for i, k in enumerate(use[1:], 1):
        pt = first_st[slots[k]]
        mt = us(starts[i])
        if pt > anchors[-1][0] and mt > anchors[-1][1]:
            anchors.append((pt, mt))
    pend = max(P["dur"], anchors[-1][0] + 1)
    anchors.append((pend, max(t_end, anchors[-1][1] + 200000)))

    def warp(pt):
        if pt <= anchors[0][0]:
            return anchors[0][1] - (anchors[0][0] - pt)
        for (a, ma), (b, mb) in zip(anchors, anchors[1:]):
            if pt <= b:
                return int(ma + (pt - a) * (mb - ma) / max(1, (b - a)))
        return anchors[-1][1]

    used_slots = set(slots[k] for k in use)
    tt = text_track
    for x in P["texts"]:
        txt = x["content"]["text"]
        fixed = is_fixed(txt)
        if not fixed and txt not in used_slots:
            continue
        if only_slots is not None and fixed:
            continue
        st = warp(x["st"]); en = min(warp(x["st"] + x["du"]), t_end)
        if en - st < 100000:
            continue
        mat = copy.deepcopy(x["mat"]); mat["id"] = _uid()
        content = copy.deepcopy(x["content"])
        clip = copy.deepcopy(x["seg"].get("clip") or {})
        if not fixed:
            new = slot_text[txt]
            content["styles"] = _restyle(content, new, slot_hl.get(txt), accent, color)
            content["text"] = new
            size = max([s.get("size") or 8 for s in content["styles"]])
            sc = (clip.get("scale") or {}).get("x", 1.0)
            longest = max(len(l) for l in new.split("\n"))
            if 5.5 * size * sc * longest > max_width:
                ns = max_width / (5.5 * size * longest)
                clip["scale"] = {"x": ns, "y": ns}
        _fix_fonts(content["styles"])
        for k in ["recognize_task_id", "recognize_text", "words", "current_words", "fixed_width", "fixed_height",
                  "base_content", "group_id"]:
            mat.pop(k, None)
        mat["content"] = json.dumps(content, ensure_ascii=False)
        D.mat["texts"].append(mat)
        tf = clip.setdefault("transform", {"x": 0.0, "y": 0.0})
        tf["x"] = tf.get("x", 0.0) + offset[0]
        tf["y"] = tf.get("y", 0.0) + offset[1]
        dur = en - st
        refs = []
        for kind, obj in x["refs"]:
            o = copy.deepcopy(obj); o["id"] = _uid()
            if kind == "material_animations":
                for a in o.get("animations", []) or []:
                    if a.get("path") and not os.path.exists(a["path"]):
                        lp = _local_effect(a)
                        if lp:
                            a["path"] = lp
                    a["duration"] = min(a.get("duration") or 500000, dur)
                    if a.get("type") == "out":
                        a["start"] = max(0, dur - a["duration"])
                    elif a.get("type") == "in":
                        a["start"] = 0
            D.mat.setdefault(kind, []).append(o)
            refs.append(o["id"])
        kfs = copy.deepcopy(x["seg"].get("common_keyframes") or [])
        for ck in kfs:
            ck["id"] = _uid()
            for kf in ck.get("keyframe_list", []):
                kf["id"] = _uid()
        track = D._lane(tt, st, dur)
        seg = {"id": _uid(), "target_timerange": {"start": st, "duration": dur}, "render_timerange": {},
               "clip": clip, "uniform_scale": x["seg"].get("uniform_scale") or {"on": True, "value": 1.0},
               "material_id": mat["id"], "extra_material_refs": refs, "common_keyframes": kfs,
               "render_index": 14000, "enable_lut": False, "enable_adjust": False, "enable_hsl": False,
               "track_render_index": 0, "responsive_layout": {}, "enable_adjust_mask": False,
               "source": "segmentsourcenormal", "visible": True}
        track["segments"].append(seg)
        D.duration = max(D.duration, st + dur)
    # 音效
    missing = []
    if sfx and only_slots is None:
        ai = audio_index()
        sfx_files = json.load(open(os.path.join(HERE, "sfx_files.json"), encoding="utf-8"))
        for a in P["audios"]:
            mat = copy.deepcopy(a["mat"])
            path = mat.get("path") or ""
            if not os.path.exists(path):
                b = os.path.basename(path.replace("\\", "/")).lower()
                nm = (mat.get("name") or "").strip()
                path = ai.get(b) or sfx_files.get(nm) or ""
                if not path and nm in SFX_SUBS:          # 本机没有这个音效 → 换成本机有的同类音效
                    sub = SFX_SUBS[nm]
                    path = sfx_files.get(sub, "")
                    if path:
                        missing.append(f"{nm}→{sub}")
                        mat["name"] = sub
                        raw = json.load(open(os.path.join(HERE, "风格预设_原始数据.json"), encoding="utf-8"))["assets"]["sfx"].get(sub, {})
                        mat["duration"] = raw.get("duration", mat.get("duration"))
                        mat["effect_id"] = mat["resource_id"] = raw.get("effect_id", mat.get("effect_id"))
            if not path:
                missing.append(mat.get("name"))
                continue
            mat["id"] = _uid(); mat["path"] = path.replace("\\", "/")
            D.mat["audios"].append(mat)
            vol = (a["seg"].get("volume", 1.0) or 1.0) * sfx_vol
            D._audio_seg(audio_track, mat, 0, a["du"], warp(a["st"]) / 1e6, min(vol, 1.5))
    return missing
