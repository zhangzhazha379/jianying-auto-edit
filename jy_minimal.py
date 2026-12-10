# -*- coding: utf-8 -*-
"""剪映「精简草稿」→ 完整 draft_content.json

剪映 11.x 的 draft_content.json 加密；草稿关闭后会写一份明文 Timelines/<id>/template.json，但它是精简格式
（is_minimal_draft=true）：
  · 等于默认值的字段不写（speed、起点 0、缩放 1、透明度 1、visible…）
  · 素材路径是相对的（materials/video/X.MP4）
  · 同一个素材每被引用一次就重复写一份（内容相同）
用法：
    C = load_minimal(find_template(草稿文件夹))
    complete(C, ORIG, pool_files)   # ORIG = 这条片子以前的完整版 json（我生成的）
补全规则：按「轨道类型 + 起点 + 内容 + 素材起点」把用户的片段和 ORIG 配对；
  用户写了的字段一律以用户为准；片段上的数值默认值（缩放/位置/音量/变速…）补标准默认值；
  其余缺的键从配对的 ORIG 对象补（列表补 []）。用户新加的东西配不上原片段时，找同类最像的对象补。
"""
import os, json, copy, glob

SEG_DEF = {"speed": 1.0, "visible": True, "volume": 1.0, "uniform_scale": {"on": True, "value": 1.0}}
CLIP_DEF = {"scale": {"x": 1.0, "y": 1.0}, "rotation": 0.0, "transform": {"x": 0.0, "y": 0.0},
            "flip": {"vertical": False, "horizontal": False}, "alpha": 1.0}


def find_template(folder, allow_locked=False):
    if os.path.exists(os.path.join(folder, ".locked")) and not allow_locked:
        raise SystemExit("草稿还在剪映里开着（有 .locked）。请先在剪映里关闭这个草稿，剪映才会写出最新的明文时间线。")
    cands = glob.glob(os.path.join(folder, "Timelines", "*", "template.json"))
    if not cands:
        raise SystemExit("没找到明文时间线（Timelines\\*\\template.json）：" + folder)
    return max(cands, key=os.path.getmtime)


def load_minimal(path):
    C = json.load(open(path, encoding="utf-8"))
    for k, v in C["materials"].items():
        if isinstance(v, list) and v and isinstance(v[0], dict) and "id" in v[0]:
            seen, keep = set(), []
            for m in v:
                if m["id"] not in seen:
                    seen.add(m["id"]); keep.append(m)
            C["materials"][k] = keep
    return C


def mat_index(d):
    mats = {}
    for k, v in d["materials"].items():
        if isinstance(v, list):
            for m in v:
                if isinstance(m, dict) and "id" in m:
                    mats.setdefault(m["id"], (k, m))
    return mats


def seg_name(ttype, kind, m):
    if ttype == "text":
        try:
            return json.loads(m["content"])["text"]
        except Exception:
            return m.get("name", "")
    if m.get("type") == "music":
        return "music:" + (m.get("name") or "")
    return os.path.basename(m.get("path", "") or "") or m.get("name", "") or kind


def seg_index(d):
    mats = mat_index(d)
    out = []
    for ti, t in enumerate(d["tracks"]):
        for s in t["segments"]:
            k, m = mats.get(s["material_id"], ("?", {}))
            out.append(dict(ti=ti, type=t["type"], start=s["target_timerange"].get("start", 0) / 1e6,
                            src=(s.get("source_timerange") or {}).get("start", 0) / 1e6,
                            name=seg_name(t["type"], k, m), kind=k, mtype=m.get("type"), seg=s, mat=m))
    return out, mats


def _fill(u, o, cnt):
    for k, v in o.items():
        if k not in u:
            u[k] = [] if isinstance(v, list) else copy.deepcopy(v); cnt[0] += 1
        elif isinstance(v, dict) and isinstance(u[k], dict):
            _fill(u[k], v, cnt)
        elif isinstance(v, list) and isinstance(u[k], list) and len(v) == len(u[k]) and \
                all(isinstance(a, dict) and isinstance(b, dict) for a, b in zip(u[k], v)):
            for a, b in zip(u[k], v):
                if k == "animations":
                    a.setdefault("start", 0)
                _fill(a, b, cnt)


def complete(C, O, pool_files=(), log=print):
    U_idx, U_mats = seg_index(C)
    O_idx, O_mats = seg_index(O)
    used, pairs, loose = set(), [], []
    for a in U_idx:
        c = [(abs(b["start"] - a["start"]) + abs(b["src"] - a["src"]), i) for i, b in enumerate(O_idx)
             if i not in used and b["type"] == a["type"] and b["name"] == a["name"]
             and abs(b["start"] - a["start"]) < 0.12 and abs(b["src"] - a["src"]) < 0.12]
        if c:
            i = min(c)[1]; used.add(i); pairs.append((a, O_idx[i]))
        else:
            loose.append(a)
    # 用户新加/改过内容的片段：找同类最像的（同轨道类型、同素材种类和 type，优先同名）
    loose_pairs = []
    for a in loose:
        c = [b for b in O_idx if b["type"] == a["type"] and b["kind"] == a["kind"] and b["mtype"] == a["mtype"]]
        c = [b for b in c if b["name"] == a["name"]] or c
        if c:
            loose_pairs.append((a, c[0]))
    log(f"片段配对 {len(pairs)}/{len(U_idx)}，按同类补 {len(loose_pairs)}，无参照 {len(loose) - len(loose_pairs)}")
    cnt = [0]
    for a, b in pairs + loose_pairs:
        us_, os_ = a["seg"], b["seg"]
        for k, v in SEG_DEF.items():
            if k in os_ and k not in us_:
                us_[k] = copy.deepcopy(v); cnt[0] += 1
        for tr in ("target_timerange", "source_timerange"):
            if isinstance(us_.get(tr), dict) and "start" not in us_[tr]:
                us_[tr]["start"] = 0
        if "clip" in os_:
            c_ = us_.setdefault("clip", {})
            for k, v in CLIP_DEF.items():
                if k not in c_:
                    c_[k] = copy.deepcopy(v)
                elif isinstance(v, dict):
                    for kk, vv in v.items():
                        c_[k].setdefault(kk, vv)
        for kf_ in us_.get("common_keyframes", []):
            for x in kf_.get("keyframe_list", []):
                x.setdefault("time_offset", 0)
        us_.setdefault("track_render_index", 0)
        _fill(us_, {k: v for k, v in os_.items() if k not in ("render_index", "track_render_index")}, cnt)
    seg_fill = cnt[0]
    # 素材：主素材 + extra_material_refs 按种类顺序配对
    mp = {}
    for a, b in pairs + loose_pairs:
        mp.setdefault(a["seg"]["material_id"], b["seg"]["material_id"])
        ug, og = {}, {}
        for r in a["seg"].get("extra_material_refs", []):
            ug.setdefault(U_mats.get(r, ("?",))[0], []).append(r)
        for r in b["seg"].get("extra_material_refs", []):
            og.setdefault(O_mats.get(r, ("?",))[0], []).append(r)
        for k in ug:
            for ur, orr in zip(ug[k], og.get(k, [])):
                mp.setdefault(ur, orr)
    cnt = [0]
    for uid_, (k, um) in U_mats.items():
        oid = mp.get(uid_)
        if oid is None:                          # 没被片段引用到配对的素材：找同类同名
            c = [m for kk, m in O_mats.values() if kk == k and m.get("type") == um.get("type")]
            c = [m for m in c if m.get("name") == um.get("name")] or c
            om = c[0] if c else None
        else:
            om = O_mats.get(oid, (None, None))[1]
        if om is not None:
            if um.get("path") and not os.path.isabs(um["path"]) and om.get("path") and \
                    os.path.basename(om["path"]).lower() == os.path.basename(um["path"]).lower():
                um["path"] = om["path"]
            _fill(um, om, cnt)
    # 剩下的相对路径：按文件名在素材池里找（必须唯一）
    pool = {}
    for p in pool_files:
        if os.path.isfile(p):
            pool.setdefault(os.path.basename(p).lower(), set()).add(os.path.normcase(os.path.abspath(p)))
    for k in ("videos", "audios"):
        for m in C["materials"].get(k, []):
            p = m.get("path") or ""
            if p and not os.path.isabs(p):
                hits = pool.get(os.path.basename(p).lower(), set())
                if len(hits) != 1:
                    raise SystemExit(f"素材找不到或不唯一：{p} → {hits}")
                m["path"] = next(iter(hits)).replace("\\", "/")
            if m.get("path") and not os.path.exists(m["path"]):
                raise SystemExit("素材文件不存在：" + m["path"])
    for k, v in O.items():
        if k not in C:
            C[k] = copy.deepcopy(v)
    C["is_minimal_draft"] = False
    for t in C["tracks"]:
        t.setdefault("attribute", 0); t.setdefault("flag", 0)
    log(f"补回省略字段：片段 {seg_fill} 处，素材 {cnt[0]} 处；素材路径都已是绝对路径")
    return C
