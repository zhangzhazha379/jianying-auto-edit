# -*- coding: utf-8 -*-
"""按完整 draft_content.json 近似合成预览帧（检查构图、字幕、形状位置）。
视频/图片：素材按画布等比装进去 × clip.scale，中心在 transform；形状：shape_size × scale；
文字：styles 里的字号（12 号 ≈ 75px@1080 宽）× scale，位置/缩放/透明度关键帧线性插值。不画动画。"""
import io, json, os, subprocess
from PIL import Image, ImageDraw, ImageFont

SC = 0.5
W, H = int(1080 * SC), int(1920 * SC)
_cache = {}


def _frame(p, t):
    if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        if p not in _cache:
            _cache[p] = Image.open(p).convert("RGBA")
        return _cache[p]
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", p, "-frames:v", "1", "-vf", "scale=-2:1280",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    return Image.open(io.BytesIO(r.stdout)).convert("RGBA")


def _kf(seg, prop, rel, default):
    for k in seg.get("common_keyframes", []):
        if k["property_type"] == prop and k["keyframe_list"]:
            pts = sorted((x.get("time_offset", 0) / 1e6, x["values"][0]) for x in k["keyframe_list"])
            if rel <= pts[0][0]: return pts[0][1]
            for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
                if rel <= t1: return v0 + (v1 - v0) * (rel - t0) / max(1e-6, t1 - t0)
            return pts[-1][1]
    return default


def _rgb(c):
    if isinstance(c, str):
        c = c.lstrip("#"); return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(int(round(v * 255)) for v in c[:3])


def render(C, times, out, cols=8):
    mats = {}
    for k, v in C["materials"].items():
        if isinstance(v, list):
            for m in v:
                if isinstance(m, dict) and "id" in m: mats[m["id"]] = (k, m)
    frames = []
    for tt in times:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        order = [t for t in C["tracks"] if t["type"] == "video"] + [t for t in C["tracks"] if t["type"] == "sticker"] + \
                [t for t in C["tracks"] if t["type"] == "text"]
        for t in order:
            for s in t["segments"]:
                a = s["target_timerange"]["start"] / 1e6; b = a + s["target_timerange"]["duration"] / 1e6
                if not (a <= tt < b) or s.get("visible") is False: continue
                rel = tt - a; k, m = mats[s["material_id"]]; c = s.get("clip") or {}
                sc = _kf(s, "KFTypeScaleX", rel, c.get("scale", {}).get("x", 1.0))
                x = _kf(s, "KFTypePositionX", rel, c.get("transform", {}).get("x", 0.0))
                y = _kf(s, "KFTypePositionY", rel, c.get("transform", {}).get("y", 0.0))
                al = _kf(s, "KFTypeGlobalAlpha", rel, c.get("alpha", 1.0))
                cx, cy = W / 2 + x * W / 2, H / 2 - y * H / 2
                if t["type"] == "video":
                    im = _frame(m["path"], (s.get("source_timerange") or {}).get("start", 0) / 1e6 + rel)
                    iw, ih = im.size; f = min(W / iw, H / ih) * sc
                    im = im.resize((max(1, int(iw * f)), max(1, int(ih * f))))
                    img.paste(im, (int(cx - im.size[0] / 2), int(cy - im.size[1] / 2)), im)
                elif k == "shapes":
                    w, h = [v * sc * SC for v in m["shape_size"]]
                    fr = m["fill_render_style"]; col = fr["color"]["solid"]["color"]
                    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
                    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=(m.get("roundness") or [0])[0] * SC,
                                        fill=_rgb(col) + (int(255 * fr.get("alpha", 1) * al),),
                                        outline=_rgb(m.get("border_color", "#FFFFFF")) + (255,) if m.get("border_width") else None,
                                        width=max(1, int(m.get("border_width", 0) * SC)))
                    img = Image.alpha_composite(img, ov)
                elif k == "texts":
                    cont = json.loads(m["content"]); text = cont["text"]
                    cols_ = [(255, 255, 255)] * len(text); sizes = [12.0] * len(text); fonts = [m.get("font_path")] * len(text)
                    for st in cont["styles"]:
                        r0, r1 = st.get("range", [0, len(text)])
                        for i in range(r0, min(r1, len(text))):
                            cols_[i] = _rgb(st.get("fill", {}).get("content", {}).get("solid", {}).get("color", [1, 1, 1]))
                            sizes[i] = st.get("size", 12.0); fonts[i] = st.get("font", {}).get("path") or fonts[i]
                    lines = text.split("\n"); ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
                    gal = m.get("global_alpha", 1.0) * al
                    fs0 = max(8, int(max(sizes) * 75 / 12 * sc * SC)); idx = 0
                    for li, line in enumerate(lines):
                        fnts = [ImageFont.truetype(fonts[idx + j], max(8, int(sizes[idx + j] * 75 / 12 * sc * SC))) for j in range(len(line))]
                        tw = sum(d.textlength(ch, font=f) for ch, f in zip(line, fnts))
                        ox = cx - tw / 2; oy = cy - fs0 * 0.6 * len(lines) + li * fs0 * 1.2
                        for j, ch in enumerate(line):
                            f = fnts[j]; cw = d.textlength(ch, font=f)
                            d.text((ox + 2, oy + 2), ch, font=f, fill=(0, 0, 0, int(170 * gal)))
                            d.text((ox, oy), ch, font=f, fill=cols_[idx + j] + (int(255 * gal),)); ox += cw
                        idx += len(line) + 1
                    img = Image.alpha_composite(img, ov)
        ImageDraw.Draw(img).text((6, 6), f"{tt:.2f}s", fill=(0, 255, 0, 255))
        frames.append(img.convert("RGB"))
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * W, rows * H), (40, 40, 40))
    for i, f in enumerate(frames): sheet.paste(f, ((i % cols) * W, (i // cols) * H))
    sheet.save(out, quality=85)
    return out
