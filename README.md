# jianying-auto-edit · 剪映自动剪辑工具包

用 Python 直接生成**剪映专业版（JianyingPro 11.x）草稿**：把口播/采访短视频的剪辑、字幕包装、入场动画、音效和 BGM 按固定风格写进草稿，打开剪映就能继续微调和导出。

风格来自对真实成片草稿的分析（竖屏 9:16 医生科普口播、病例讲解、患者采访、医美体验 vlog），详见 [docs/剪辑风格总结.md](docs/剪辑风格总结.md) 和 [docs/工作流程笔记.md](docs/工作流程笔记.md)。

> 本仓库只放通用部分：核心库、风格文档、字幕/动画/音效预设数据。针对具体病例的剪辑脚本、素材、成片和预览图都不在这里。

## 目录

| 文件 | 作用 |
|---|---|
| `jy_builder.py` | 草稿生成器。`Draft` 类：建轨道、放视频/图片、字幕、音效、BGM，`save()` 写出 `draft_content.json` + `draft_meta_info.json`，并登记到剪映草稿列表 |
| `jy_preset.py` | 把剪映「组合预设」套到新文字上：替换文字槽位、按开口时间拉伸动画时间轴、按字数缩放防出画、关键词高亮配色 |
| `jy_minimal.py` | 剪映关闭草稿后留下的明文「精简草稿」(`Timelines/<id>/template.json`) → 补全成完整草稿，用来在用户手调过的版本上继续加工 |
| `jy_preview.py` | 不开剪映，按草稿 JSON 近似合成预览帧（检查构图、字幕、形状位置） |
| `check_draft.py` | 校验生成的草稿：轨道重叠、引用缺失、素材文件是否存在 |
| `extract_ref1129.py` | 从参考草稿的 template.json 抽取可复用的原始对象（字幕、动画、遮罩、转场、音效）→ `ref_1129_lib.json` |

### 字幕包装 / 风格预设数据

| 文件 | 内容 |
|---|---|
| `风格预设_原始数据.json` | 16 套文字预设（口播主字幕、部分高亮、整句高亮、关键词放大/二次弹出、科普/案例免责声明、医生名片、案例顶部标题、采访提问/回答/章节/片头……）+ 49 个音效素材的原始参数 |
| `lib_raw.json` | 入场/出场动画、转场的原始对象 |
| `ref_1027_templates.json` | 「10月27日」病例口播的卡片、标签、形状、模糊、关键帧模板 |
| `ref_1129_lib.json` | 「11月29日」科普口播的字幕材质、动画、遮罩、转场、特效、音效对象 |
| `sfx_files.json` / `music.json` | 音效名 → 本地文件、BGM 素材参数 |

## 快速上手

```python
from jy_builder import Draft

D = Draft("示例_口播")                      # 1080×1920，30fps
v = D.track("video")
t = D.track("text")
a = D.track("audio")

D.add_video(v, r"D:\素材\C0001.MP4", src_in=3.2, src_out=7.8, start=0.0, scale=1.3, x=0.2)
D.add_text(t, "口播-主字幕(部分高亮)", "正颌手术到底要不要做", 0.0, 2.2,
           highlights=[("正颌手术", "#FFF589")])
D.add_sfx(a, "啵1", 0.0)
D.save()                                     # 写入剪映草稿目录并登记
```

套用组合预设（一组字幕 + 动画 + 音效）：

```python
import jy_preset
jy_preset.apply(D, "<组合预设名>", lines=["第一句", "第二句"], starts=[0.0, 1.4], end=3.0,
                highlights=[("第二句", "#FFDE00")])
```

在用户手调过的草稿上继续改（不覆盖原草稿，另存新草稿）：

```python
import jy_minimal
C = jy_minimal.load_minimal(jy_minimal.find_template(草稿文件夹))
jy_minimal.complete(C, 原完整版草稿json, pool_files)
```

## 环境

- Windows + 剪映专业版 11.x
- Python 3.10+，依赖见 `requirements.txt`（`pyJianYingDraft` 只用来取 `draft_meta_info.json` 模板；`Pillow` 用于预览）
- `ffmpeg` / `ffprobe` 在 PATH 里（读取素材时长、分辨率）
- 语音转写（可选）：faster-whisper `large-v3-turbo`，int8 CPU

## 注意

- 路径写死在脚本顶部（`DRAFT_ROOT`、`JY`、`PRESET_ROOT`），默认是 `C:\Users\Administrator\AppData\Local\JianyingPro\...`，换电脑要改。
- 字体、音效、BGM 都引用剪映本地缓存里的资源 ID，仓库里不含这些文件；需要在剪映里至少用过一次，缓存里才有。
- 新草稿要登记到 `root_meta_info.json` 才会出现在剪映列表里；剪映运行时会用内存覆盖这个文件，所以最好在剪映关闭时生成，或生成后重启剪映。
