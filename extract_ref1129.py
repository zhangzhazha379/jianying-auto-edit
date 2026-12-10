# -*- coding: utf-8 -*-
"""从 11月29日 (1) 草稿的时间线 template.json 提取可复用的原始对象 → ref_1129_lib.json
（字幕材质/片段、各入场动画、遮罩、转场、特效、音效素材）"""
import json, os, sys
sys.stdout.reconfigure(encoding="utf-8")
SRC = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.draft\11月29日 (1)\Timelines\B9B577F3-6B37-434a-8CA1-12C2A72DD572\template.json"
CACHE_MUSIC = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data\Cache\music"
d = json.load(open(SRC, encoding="utf-8"))
m = d["materials"]
idx = {x["id"]: (k, x) for k, v in m.items() if isinstance(v, list) for x in v if isinstance(x, dict) and "id" in x}
lib = {"texts": {}, "anims": {}, "audios": {}, "masks": {}, "transitions": {}, "video_effects": {}, "video_segs": {}}
for ti, t in enumerate(d["tracks"]):
    for s in t["segments"]:
        k, mat = idx.get(s["material_id"], (None, {}))
        anims = []
        for r in s.get("extra_material_refs", []):
            kk, xx = idx.get(r, (None, {}))
            if kk == "material_animations":
                for a in xx.get("animations", []):
                    key = ("video" if t["type"] == "video" else "sticker") + "|" + a.get("type", "in") + "|" + a["name"]
                    lib["anims"][key] = a
                    anims.append(key)
            elif kk == "common_mask":
                lib["masks"][xx["name"]] = xx
            elif kk == "transitions":
                lib["transitions"][xx["name"]] = xx
        if t["type"] == "text":
            txt = json.loads(mat["content"])["text"]
            lib["texts"][txt] = {"mat": mat, "seg": s, "anims": anims, "track": ti}
        elif t["type"] == "audio":
            a = dict(mat)
            fn = os.path.basename(a.get("path", ""))
            a["abs_path"] = os.path.join(CACHE_MUSIC, fn).replace("\\", "/")
            a["exists"] = os.path.exists(a["abs_path"])
            lib["audios"][a["name"]] = a
        elif t["type"] == "effect":
            lib["video_effects"][mat["name"]] = {"mat": mat, "seg": s}
        elif t["type"] == "video" and ti > 0:
            lib["video_segs"][os.path.basename(mat.get("path", "")) + "@%.2f" % (s["target_timerange"].get("start", 0) / 1e6)] = {"mat": mat, "seg": s, "anims": anims}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ref_1129_lib.json")
json.dump(lib, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(out)
for k, v in lib.items():
    print(k, len(v), list(v)[:30])
print("missing sfx:", [n for n, a in lib["audios"].items() if not a["exists"]])
