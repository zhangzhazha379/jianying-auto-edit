# -*- coding: utf-8 -*-
"""
剪映草稿生成器（按用户真实草稿的 11.x 格式克隆对象）
- 文字样式 / 动画 / 音效 全部取自用户草稿里提取的原始参数（风格预设_原始数据.json + lib_raw.json + sfx_files.json + music.json）
- 生成的是明文 draft_content.json + draft_meta_info.json，剪映打开后会自行转换保存
"""
import json, os, uuid, copy, time, subprocess

US = 1_000_000
DRAFT_ROOT = r"C:\Users\Administrator\AppData\Local\JianyingPro\User Data\Projects\com.lveditor.draft"
HERE = os.path.dirname(os.path.abspath(__file__))


def uid():
    return str(uuid.uuid4()).upper()


def us(sec):
    return int(round(sec * US))


def fwd(p):
    return p.replace("\\", "/")


def hex_rgb(h):
    h = h.lstrip("#")
    return [round(int(h[i:i + 2], 16) / 255, 6) for i in (0, 2, 4)]


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                       capture_output=True, text=True, encoding="utf-8")
    d = json.loads(r.stdout or "{}")
    v = [s for s in d.get("streams", []) if s.get("codec_type") == "video"]
    vs = v[0] if v else {}
    rot = 0
    for sd in vs.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = vs.get("width"), vs.get("height")
    if abs(rot) in (90, 270):
        w, h = h, w
    has_audio = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    return {"dur": float(d.get("format", {}).get("duration", 0)), "w": w, "h": h, "audio": has_audio}


def image_size(path):
    from PIL import Image, ImageOps
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    return im.size


class Draft:
    def __init__(self, name, width=1080, height=1920, fps=30.0):
        self.name, self.W, self.H, self.fps = name, width, height, fps
        lib = json.load(open(os.path.join(HERE, "lib_raw.json"), encoding="utf-8"))
        self.anims = lib["anims"]
        self.transitions = lib["transitions"]
        self.presets = json.load(open(os.path.join(HERE, "风格预设_原始数据.json"), encoding="utf-8"))["presets"]
        self.sfx_files = json.load(open(os.path.join(HERE, "sfx_files.json"), encoding="utf-8"))
        self.sfx_raw = json.load(open(os.path.join(HERE, "风格预设_原始数据.json"), encoding="utf-8"))["assets"]["sfx"]
        self.music = json.load(open(os.path.join(HERE, "music.json"), encoding="utf-8"))
        self.mat = {k: [] for k in ["videos", "audios", "texts", "stickers", "canvases", "transitions", "audio_effects",
                                    "audio_fades", "beats", "material_animations", "placeholder_infos", "speeds",
                                    "drafts", "sound_channel_mappings", "shapes", "material_colors", "loudnesses",
                                    "vocal_separations", "effects", "video_effects", "time_marks"]}
        self.tracks = []          # list of dict
        self._vid_mats = {}       # (path, crop) -> material
        self.duration = 0

    # ---------------- tracks ----------------
    def track(self, ttype, name=None):
        t = {"id": uid(), "type": ttype, "attribute": 0, "flag": 0, "is_default_name": True, "segments": []}
        self.tracks.append(t)
        return t

    def _tri(self, t):
        return self.tracks.index(t)

    def _lane(self, track, start_us, dur_us):
        """同一轨道时间重叠时，自动换到紧挨着的同类型副轨（没有就新建）"""
        def free(t):
            for s in t["segments"]:
                a = s["target_timerange"]["start"]; b = a + s["target_timerange"]["duration"]
                if start_us < b - 1000 and a < start_us + dur_us - 1000:
                    return False
            return True
        chain = track.setdefault("_lanes", [track])
        for t in chain:
            if free(t):
                return t
        nt = {"id": uid(), "type": track["type"], "attribute": 0, "flag": 0, "is_default_name": True, "segments": []}
        self.tracks.insert(self._tri(chain[-1]) + 1, nt)
        chain.append(nt)
        return nt

    # ---------------- common refs ----------------
    def _ref(self, kind, obj):
        obj = dict(obj)
        obj["id"] = uid()
        self.mat[kind].append(obj)
        return obj["id"]

    def _video_refs(self, speed=1.0):
        return [self._ref("speeds", {"type": "speed", "speed": speed, "mode": 0}),
                self._ref("placeholder_infos", {"type": "placeholder_info", "meta_type": "none"}),
                self._ref("canvases", {"type": "canvas_color", "color": "", "blur": 0.0}),
                self._ref("sound_channel_mappings", {"type": "none"}),
                self._ref("material_colors", {}),
                self._ref("vocal_separations", {"type": "vocal_separation"})]

    def _anim_ref(self, anims, seg_dur_us, mtype):
        lst = []
        for name, typ, dur in anims:
            key = f"{mtype}|{typ}|{name}"
            if key not in self.anims:
                raise KeyError("没有这个动画: " + key)
            a = copy.deepcopy(self.anims[key])
            d = us(dur) if dur else a["duration"]
            d = min(d, seg_dur_us)
            a["duration"] = d
            a["start"] = 0 if typ == "in" else max(0, seg_dur_us - d)
            lst.append(a)
        o = {"type": "sticker_animation", "animations": lst, "multi_language_current": "none"}
        return self._ref("material_animations", o)

    # ---------------- video / photo ----------------
    def video_material(self, path, crop=None):
        key = (path, json.dumps(crop))
        if key in self._vid_mats:
            return self._vid_mats[key]
        ext = os.path.splitext(path)[1].lower()
        is_photo = ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".heic")
        if is_photo:
            w, h = image_size(path); dur = 10800 * US; has_audio = False
        else:
            p = probe(path); w, h = p["w"], p["h"]; dur = us(p["dur"]); has_audio = p["audio"]
        m = {"id": uid(), "unique_id": uuid.uuid4().hex, "type": "photo" if is_photo else "video", "duration": dur,
             "path": fwd(path), "has_audio": has_audio, "width": w, "height": h, "category_name": "local",
             "material_id": "", "material_name": os.path.basename(path), "crop": {}, "crop_ratio": "free",
             "crop_scale": 1.0, "stable": {"time_range": {}}, "matting": {"path": ""},
             "check_flag": 62978047 if is_photo else 62973951,
             "video_algorithm": {"path": "", "story_video_modify_video_config": {}},
             "local_material_id": str(uuid.uuid4()), "beauty_face_auto_preset": {},
             "video_mask_stroke": {"resource_id": "", "path": "", "type": ""},
             "video_mask_shadow": {"resource_id": "", "path": ""}}
        if crop:
            x0, y0, x1, y1 = crop
            m["crop"] = {"upper_left_x": x0, "upper_left_y": y0, "upper_right_x": x1, "upper_right_y": y0,
                         "lower_left_x": x0, "lower_left_y": y1, "lower_right_x": x1, "lower_right_y": y1}
        self.mat["videos"].append(m)
        self._vid_mats[key] = m
        return m

    def add_video(self, track, path, src_in, src_out, start, *, scale=1.0, x=0.0, y=0.0, volume=1.0,
                  crop=None, anims=(), transition=None, rotation=0.0):
        m = self.video_material(path, crop)
        dur = us(src_out - src_in)
        if self._tri(track) > 0:
            track = self._lane(track, us(start), dur)
        refs = self._video_refs()
        seg = {"id": uid(),
               "source_timerange": {"start": us(src_in) if m["type"] == "video" else 0, "duration": dur},
               "target_timerange": {"start": us(start), "duration": dur},
               "render_timerange": {}, "volume": volume if m["type"] == "video" else 0.0, "speed": 1.0,
               "clip": {"scale": {"x": scale, "y": scale}, "rotation": rotation, "transform": {"x": x, "y": y},
                        "flip": {"vertical": False, "horizontal": False}, "alpha": 1.0},
               "uniform_scale": {"on": True, "value": 1.0}, "material_id": m["id"], "extra_material_refs": refs,
               "enable_hsl": False, "hdr_settings": {"mode": 1}, "responsive_layout": {},
               "enable_adjust_mask": False, "source": "segmentsourcenormal", "visible": True,
               "track_render_index": self._tri(track)}
        if self._tri(track) > 0:
            seg["render_index"] = 11000 + self._tri(track)
        refs.append(self._anim_ref(list(anims), dur, "video"))
        if transition:
            name, tdur = transition
            t = copy.deepcopy(self.transitions[name])
            t["duration"] = us(tdur)
            refs.append(self._ref("transitions", t))
        track["segments"].append(seg)
        self.duration = max(self.duration, us(start) + dur)
        return seg

    # ---------------- audio ----------------
    def add_sfx(self, track, name, start, volume=1.0, max_dur=None):
        raw = self.sfx_raw[name]
        path = self.sfx_files[name]
        dur = raw.get("duration") or us(1)
        if max_dur:
            dur = min(dur, us(max_dur))
        m = {"id": uid(), "type": "sound", "name": name, "duration": raw.get("duration"), "path": fwd(path),
             "category_name": "收藏", "app_id": 1775, "source_platform": 1, "effect_id": raw.get("effect_id"),
             "resource_id": raw.get("effect_id"), "category_id": "-100", "similiar_music_info": {},
             "tts_benefit_info": {"benefit_type": "none"}}
        self.mat["audios"].append(m)
        self._audio_seg(track, m, 0, dur, start, volume)

    def add_music(self, track, name, src_in, start, dur, volume=0.2, fade_in=0.0, fade_out=1.0):
        info = self.music[name]
        raw = info["raw"]
        m = {"id": uid(), "type": "music", "name": name, "duration": raw.get("duration"), "path": fwd(info["path"]),
             "category_name": "收藏", "music_id": raw.get("music_id"), "app_id": 1775,
             "resource_id": raw.get("music_id"), "category_id": "-100", "music_source": "pgc",
             "similiar_music_info": {}, "tts_benefit_info": {"benefit_type": "none"}}
        self.mat["audios"].append(m)
        self._audio_seg(track, m, us(src_in), us(dur), start, volume, fade=(us(fade_in), us(fade_out)))

    def _audio_seg(self, track, m, src_in_us, dur_us, start, volume, fade=None):
        track = self._lane(track, us(start), dur_us)
        refs = [self._ref("speeds", {"type": "speed", "speed": 1.0, "mode": 0}),
                self._ref("placeholder_infos", {"type": "placeholder_info", "meta_type": "none"})]
        if fade and (fade[0] or fade[1]):
            refs.append(self._ref("audio_fades", {"type": "audio_fade", "fade_in_duration": fade[0],
                                                  "fade_out_duration": fade[1], "fade_type": 0}))
        refs += [self._ref("beats", {"type": "beats", "ai_beats": {"melody_percents": [0.0]}}),
                 self._ref("sound_channel_mappings", {"type": "none"}),
                 self._ref("vocal_separations", {"type": "vocal_separation"})]
        seg = {"id": uid(), "source_timerange": {"start": src_in_us, "duration": dur_us},
               "target_timerange": {"start": us(start), "duration": dur_us}, "render_timerange": {},
               "volume": volume, "speed": 1.0, "material_id": m["id"], "extra_material_refs": refs,
               "enable_lut": False, "enable_adjust": False, "enable_hsl": False,
               "track_render_index": self._tri(track), "responsive_layout": {}, "enable_adjust_mask": False,
               "source": "segmentsourcenormal", "visible": True}
        track["segments"].append(seg)
        self.duration = max(self.duration, us(start) + dur_us)

    # ---------------- text ----------------
    def add_text(self, track, preset, text, start, dur, *, x=None, y=None, scale=None, rotation=None,
                 color=None, size=None, highlights=(), anims=(), keep_ranges=False, mtype=None):
        """preset: 预设名；highlights: [(子串, '#色值'), ...] 局部变色；color/size: 覆盖整体颜色/字号"""
        P = self.presets[preset]
        mat = copy.deepcopy(P["material"])
        content = copy.deepcopy(P["content"])
        base_style = copy.deepcopy(content["styles"][0])
        base_style.pop("range", None)
        if color:
            base_style.setdefault("fill", {}).setdefault("content", {}).setdefault("solid", {})["color"] = hex_rgb(color)
            base_style["fill"]["content"]["render_type"] = "solid"
        if size:
            base_style["size"] = size
        n = len(text)
        if keep_ranges:
            styles = content["styles"]
            # 按原样式段落比例套到新文字上（片头标题这类分段配色）
            new = []
            cuts = keep_ranges
            for i, st in enumerate(styles):
                s = copy.deepcopy(st)
                a, b = cuts[i]
                s["range"] = [a, b]
                new.append(s)
            content["styles"] = new
        else:
            colors = [None] * n
            for sub, c in highlights:
                i = text.find(sub)
                if i >= 0:
                    for k in range(i, i + len(sub)):
                        colors[k] = c
            styles = []
            k = 0
            while k < n:
                j = k
                while j < n and colors[j] == colors[k]:
                    j += 1
                s = copy.deepcopy(base_style)
                if colors[k]:
                    s.setdefault("fill", {}).setdefault("content", {}).setdefault("solid", {})["color"] = hex_rgb(colors[k])
                    s["fill"]["content"]["render_type"] = "solid"
                s["range"] = [k, j]
                styles.append(s)
                k = j
            content["styles"] = styles
        content["text"] = text
        for k in ["recognize_task_id", "recognize_text", "recognize_model", "words", "current_words", "group_id",
                  "fixed_width", "fixed_height", "add_type", "subtitle_keywords", "base_content", "text_to_audio_ids"]:
            mat.pop(k, None)
        mat["id"] = uid()
        mat["content"] = json.dumps(content, ensure_ascii=False)
        if mtype:
            mat["type"] = mtype
        self.mat["texts"].append(mat)
        seg0 = P["segment"]
        clip0 = seg0.get("clip") or {}
        sc = scale if scale is not None else (clip0.get("scale") or {}).get("x", 1.0)
        rot = rotation if rotation is not None else clip0.get("rotation", 0.0)
        tx = x if x is not None else (clip0.get("transform") or {}).get("x", 0.0)
        ty = y if y is not None else (clip0.get("transform") or {}).get("y", 0.0)
        d = us(dur)
        track = self._lane(track, us(start), d)
        refs = [self._anim_ref(list(anims), d, "sticker")]
        seg = {"id": uid(), "target_timerange": {"start": us(start), "duration": d}, "render_timerange": {},
               "clip": {"scale": {"x": sc, "y": sc}, "rotation": rot, "transform": {"x": tx, "y": ty},
                        "flip": {"vertical": False, "horizontal": False}, "alpha": 1.0},
               "uniform_scale": {"on": True, "value": 1.0}, "material_id": mat["id"], "extra_material_refs": refs,
               "render_index": 14000 + self._tri(track), "enable_lut": False, "enable_adjust": False,
               "enable_hsl": False, "track_render_index": self._tri(track), "responsive_layout": {},
               "enable_adjust_mask": False, "source": "segmentsourcenormal", "visible": True}
        track["segments"].append(seg)
        self.duration = max(self.duration, us(start) + d)
        return seg

    # ---------------- save ----------------
    def save(self, overwrite=False):
        folder = os.path.join(DRAFT_ROOT, self.name)
        if os.path.exists(folder):
            if not overwrite:
                raise FileExistsError(folder)
        os.makedirs(folder, exist_ok=True)
        tracks = [t for t in self.tracks if t["segments"]]
        for i, t in enumerate(tracks):
            t.pop("_lanes", None)
            t["segments"].sort(key=lambda s: s["target_timerange"]["start"])
            for sg in t["segments"]:
                sg["track_render_index"] = i
                if t["type"] == "video" and i > 0:
                    sg["render_index"] = 11000 + i
                elif t["type"] == "text":
                    sg["render_index"] = 14000 + i
        now = int(time.time())
        draft_id = uid()
        content = {
            "canvas_config": {"width": self.W, "height": self.H, "ratio": "original", "background": None},
            "color_space": 0,
            "config": {"adjust_max_index": 1, "attachment_info": [], "combination_max_index": 1, "export_range": None,
                       "extract_audio_last_index": 1, "lyrics_recognition_id": "", "lyrics_sync": True,
                       "lyrics_taskinfo": [], "maintrack_adsorb": True, "material_save_mode": 0,
                       "multi_language_current": "none", "multi_language_list": [], "multi_language_main": "none",
                       "multi_language_mode": "none", "original_sound_last_index": 1, "record_audio_last_index": 1,
                       "sticker_max_index": 1, "subtitle_keywords_config": None, "subtitle_recognition_id": "",
                       "subtitle_sync": True, "subtitle_taskinfo": [], "system_font_list": [],
                       "video_mute": False, "zoom_info_params": None},
            "cover": None, "create_time": now, "duration": self.duration, "extra_info": None, "fps": self.fps,
            "free_render_index_mode_on": False, "group_container": None, "id": draft_id,
            "keyframe_graph_list": [],
            "keyframes": {"adjusts": [], "audios": [], "effects": [], "filters": [], "handwrites": [],
                          "stickers": [], "texts": [], "videos": []},
            "last_modified_platform": {"app_id": 3704, "app_source": "lv", "app_version": "11.8.0", "os": "windows"},
            "platform": {"app_id": 3704, "app_source": "lv", "app_version": "11.8.0", "os": "windows"},
            "materials": self.mat, "mutable_config": None, "name": "", "new_version": "164.0.0",
            "relationships": [], "render_index_track_mode_on": True, "retouch_cover": None, "source": "default",
            "static_cover_image_path": "", "time_marks": None, "tracks": tracks, "update_time": now,
            "version": 360000,
        }
        with open(os.path.join(folder, "draft_content.json"), "w", encoding="utf-8") as f:
            json.dump(content, f, ensure_ascii=False)
        import pyJianYingDraft
        meta_t = os.path.join(os.path.dirname(pyJianYingDraft.__file__), "assets", "draft_meta_info.json")
        meta = json.load(open(meta_t, encoding="utf-8"))
        meta.update({"draft_fold_path": fwd(folder), "draft_name": self.name, "draft_id": draft_id,
                     "draft_root_path": fwd(DRAFT_ROOT), "tm_duration": self.duration,
                     "tm_draft_create": now * US, "tm_draft_modified": now * US, "draft_new_version": "164.0.0"})
        with open(os.path.join(folder, "draft_meta_info.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)
        try:
            register_draft(folder)
        except Exception as e:  # 索引登记失败不影响草稿本身
            print("WARN register_draft:", e)
        return folder


def register_draft(folder):
    """把草稿登记进剪映草稿列表索引 root_meta_info.json（剪映不扫描新文件夹，不登记就看不到）。
    剪映运行时会用内存里的列表覆盖这个文件，所以最好在剪映关闭时登记；运行中登记需重启剪映。"""
    meta = json.load(open(os.path.join(folder, "draft_meta_info.json"), encoding="utf-8"))
    root_p = os.path.join(DRAFT_ROOT, "root_meta_info.json")
    root = json.load(open(root_p, encoding="utf-8"))
    store = root.setdefault("all_draft_store", [])
    fold = fwd(folder)
    cover = os.path.join(folder, "draft_cover.jpg")
    entry = {
        "cloud_draft_cover": False, "cloud_draft_sync": False, "draft_cloud_last_action_download": False,
        "draft_cloud_purchase_info": "", "draft_cloud_template_id": "", "draft_cloud_tutorial_info": "",
        "draft_cloud_videocut_purchase_info": "",
        "draft_cover": (fold + "\\draft_cover.jpg") if os.path.exists(cover) else "",
        "draft_fold_path": fold, "draft_id": meta["draft_id"], "draft_is_ai_shorts": False,
        "draft_is_cloud_temp_draft": False, "draft_is_infinite_canvas_draft": False, "draft_is_invisible": False,
        "draft_is_pippit_draft": False, "draft_is_web_article_video": False,
        "draft_json_file": fold + "\\draft_content.json", "draft_name": meta["draft_name"],
        "draft_new_version": meta.get("draft_new_version", "164.0.0"), "draft_root_path": fwd(DRAFT_ROOT),
        "draft_timeline_materials_size": 0, "draft_type": "", "draft_web_article_video_enter_from": "",
        "pippit_avatar_url": "", "pippit_extra_info": "", "pippit_id": "", "pippit_user_name": "",
        "streaming_edit_draft_ready": True, "tm_draft_cloud_completed": "", "tm_draft_cloud_entry_id": -1,
        "tm_draft_cloud_modified": 0, "tm_draft_cloud_parent_entry_id": -1, "tm_draft_cloud_space_id": -1,
        "tm_draft_cloud_user_id": -1, "tm_draft_create": meta["tm_draft_create"],
        "tm_draft_modified": meta["tm_draft_modified"], "tm_draft_removed": 0, "tm_duration": meta["tm_duration"],
    }
    store[:] = [e for e in store if e.get("draft_fold_path", "").replace("\\", "/").rstrip("/") != fold.rstrip("/")]
    store.insert(0, entry)
    tmp = root_p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(root, f, ensure_ascii=False)
    os.replace(tmp, root_p)
    return entry
