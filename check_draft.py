# -*- coding: utf-8 -*-
"""校验生成的剪映草稿：轨道重叠、引用缺失、素材文件是否存在"""
import json, os, sys
root = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.draft"
if len(sys.argv) < 2:
    sys.exit("用法: python check_draft.py <草稿文件夹名>")
p = os.path.join(root, sys.argv[1])
d = json.load(open(os.path.join(p, "draft_content.json"), encoding="utf-8"))
ids = {it["id"] for v in d["materials"].values() if isinstance(v, list) for it in v}
bad = 0
for ti, t in enumerate(d["tracks"]):
    segs = sorted(t["segments"], key=lambda s: s["target_timerange"]["start"])
    for a, b in zip(segs, segs[1:]):
        ea = a["target_timerange"]["start"] + a["target_timerange"]["duration"]
        if b["target_timerange"]["start"] < ea - 1000:
            print("重叠", ti, t["type"], a["target_timerange"], b["target_timerange"]); bad += 1
    for s in segs:
        if s["material_id"] not in ids: print("缺素材", s["material_id"]); bad += 1
        for r in s["extra_material_refs"]:
            if r not in ids: print("缺引用", r); bad += 1
        if s.get("track_render_index") != ti: print("render index 不对", ti); bad += 1
    print(ti, t["type"], len(segs))
# 文字样式范围必须从0开始、首尾相接、覆盖全部字符（否则剪映会用默认大字号显示）
for t in d["materials"]["texts"]:
    c = json.loads(t["content"])
    n = len(c["text"]); pos = 0
    for s in sorted(c["styles"], key=lambda s: s["range"][0]):
        a, b = s["range"]
        if a != pos or b <= a: print("样式范围错误", repr(c["text"]), [x["range"] for x in c["styles"]]); bad += 1; break
        pos = b
    else:
        if pos != n: print("样式没覆盖全部文字", repr(c["text"]), [x["range"] for x in c["styles"]]); bad += 1
for v in d["materials"]["videos"]:
    if not os.path.exists(v["path"]): print("缺文件", v["path"]); bad += 1
for a in d["materials"]["audios"]:
    if not os.path.exists(a["path"]): print("缺音频", a["path"]); bad += 1
print("问题数:", bad, "| 时长 %.1fs" % (d["duration"] / 1e6))
