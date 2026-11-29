# 手写画布：不靠 build 脚本，直接把一张画布交给 ComfyUI

`scripts/canvas_bridge.py build` 是标准做法。这一份是它的「说明书 + 手工版」——
换机器、改脚本、或者 agent 想直接拼 JSON 时照这个来。**先读设置，再写画布**，顺序不能反。

> 画布 JSON 的字段定义以插件仓库的 `ComfyUI-DramaCanvas/README.md` 为准（那里有完整示例），
> 本文只补技能侧的取值口径（设置怎么落到参数上）与检查清单。两处不一致时按 README 的结构、本文的取值。

---

## 第 1 步：读设置（决定后面写什么）

```bash
curl -s http://127.0.0.1:8188/drama/api/skill-settings
```

返回：

```json
{"ok": true,
 "settings": {
   "asset": {"lang": "zh", "ratio": "4:3 (Standard)", "mp": "1.5MP", "personPrefix": "画面比例 4：3 ，专业影棚写实肖像……"},
   "video": {"lang": "zh", "ratio": "16:9 (Widescreen)", "mp": "0.8MP"}},
 "ratios": ["1:1 (Square)", "2:3 (Portrait Photo)", "3:2 (Photo)", "3:4 (Portrait Standard)",
            "4:3 (Standard)", "9:16 (Portrait Widescreen)", "16:9 (Widescreen)", "21:9 (Ultrawide)"]}
```

这就是画布左侧「设置 → 本地全自动短剧SKILL控制设置」里的那份值，用户改完保存，这里立刻变。它管四件事：

| 字段 | 怎么用 |
|---|---|
| `asset.lang` | 资产提示词写哪种语言：`zh` 写中文，`en` 写英文 |
| `asset.ratio` | 生图卡画幅。**原样**写进 API 的比例参数，必须与 `ratios` 里的某一项逐字相同 |
| `asset.mp` | 生图像素。`"1.5MP"` → 数字 `1.5` 写进百万像素参数 |
| `asset.personPrefix` | 人物（`kind=character`）提示词**最前面**拼这段，一段都不许改字 |
| `video.ratio` / `video.mp` | 视频卡画幅与像素，同上。**提示词里的画幅词和构图要跟它一致**（9:16 就写「竖屏 9:16 画幅」、按竖屏一人一镜构图；16:9 才写横屏、才允许两人同框），不许写成固定的横向 16:9 |
| `video.lang` | 视频（H3）提示词语言：`zh` 写 `promptZh`、`en` 写 `prompt`。**块名与 `<Subject N>`/`[Shot N]` 等标签两版都写英文**，只有正文语言跟着变 |

改了设置不用重搭画布也能生效吗？——不能。设置只影响**下一次装配**；已经在画布上的卡片参数要手工改。

## 第 2 步：读 API，拿到要写的 key

```bash
curl -s http://127.0.0.1:8188/drama/api/apis
```

每套 API 形如：

```json
{"id": "h3-video", "name": "MiniMax H3 Star7（参考生视频）", "kind": "video", "default": 1,
 "bind": {"prompt": "334:prompt", "image": "429:image_files", "audio": "430:audio_files"},
 "expose": [{"key": "115:aspect_ratio", "label": "画幅比例", "type": "enum",
             "value": "9:16 (Portrait Widescreen)", "options": [...]},
            {"key": "135:value", "label": "视频时长（秒）", "type": "float", "value": 5},
            {"key": "115:megapixels", "label": "百万像素", "type": "float", "value": 0.8}]}
```

- **节点 `params` 的键就是 `expose[].key`**（形如 `"115:aspect_ratio"`，前段是 ComfyUI 节点号）。
- 别背 key，按 `label` 找：
  - 画幅 → label 含「比例 / 画幅 / aspect」
  - 像素 → label 含「百万像素 / 分辨率 / megapixel」
  - 时长 → label 含「时长 / 秒数 / duration」
- `bind.prompt` 是这套 API 的提示词槽位；`bind.image` / `bind.audio` 是参考图 / 参考音扇出口。
- **不写就不覆盖**：后端只改 `params` 里真实存在的键，没写的走工作流原值。所以宁可少写，不要瞎写。

## 第 3 步：拼画布 JSON

```json
{"v": 1, "id": "剧名", "name": "剧名", "kind": "auto",
 "view": {"x": 0, "y": 0, "k": 1},
 "nodes": [...], "links": [...]}
```

`kind`：`"auto"` = 自动短剧画布（点一次「运行」按组全排）；`"free"` = 自由画布（一个一个点）。

### 节点

通用字段：`id`（画布内唯一）、`type`、`x`/`y`（左上角坐标，负数可以）、`w`/`h`、`title`、`params`。

| type | 用途 | params |
|---|---|---|
| `script` | 完整剧本，只读展示，不参与生成 | `{"text": "全文"}` |
| `prompt` | 提示词卡 | `{"text": "提示词"}` |
| `image` | 加载图片 | `{"file": "F:/.../a.png"}`（绝对路径，或 ComfyUI `input/` 里的文件名） |
| `audio` | 加载音频 | `{"file": "F:/.../a.wav"}` |
| `t2i` / `i2i` / `video` | 生成卡 | `apiId` + `params: {"<expose key>": 值}` |
| `out` | 收尾展示卡（自己不产东西，把上游收到的往下传） | 不需要 |
| `cfy` | ComfyUI 原生节点卡 | 别手写，用画布里的节点库拖 |

生成卡的 `apiId` 取 `/drama/api/apis` 里的 `id`；`default: 1` 的那套是该类默认。

### 连线

```json
{"id": "l1", "from": "p2", "to": "g3", "fromSlot": 0, "toPort": ""}
```

- `fromSlot`：源节点第几路输出，从 0 开始（多图 / 多音节点才用得上）。
- `toPort`：留空（目标口由节点类型决定）。
- 连线是**覆盖**不是追加：`prompt → 生成卡` 之后，生成卡 `params` 里的提示词键就不再生效，以连过来的为准。
- 参考图 / 音频按**连线顺序**进 H3 的参考图槽——这个顺序就是 `<Picture 1..N>` 与 `<Subject 1..N>` 的编号，
  必须与提示词里的编号一一对应；题材顺序固定「人物 → 场景 → 道具」。
- 生图卡的产物可以继续往视频卡连（出图当参考图）；`out` 卡可以接在中间做转接。

### 最小可跑示例

```json
{"v": 1, "id": "试搭", "name": "试搭", "kind": "auto",
 "view": {"x": 0, "y": 0, "k": 1},
 "nodes": [
   {"id": "s1", "type": "script", "x": -120, "y": 40, "w": 520, "h": 600, "title": "完整剧本",
    "params": {"text": "01 · 秦琼开口\n……"}},
   {"id": "p2", "type": "prompt", "x": 460, "y": 40, "w": 380, "h": 300, "title": "秦琼提示词",
    "params": {"text": "<人物前置词>一位三十四岁的中国男……"}},
   {"id": "g3", "type": "t2i", "x": 900, "y": 40, "w": 340, "h": 430, "title": "秦琼",
    "apiId": "mossimageapi-112727",
    "params": {"54:text": "<同上那段提示词>",
               "56:aspect_ratio": "4:3 (Standard)", "56:megapixels": 1.5}},
   {"id": "p4", "type": "prompt", "x": 460, "y": 400, "w": 380, "h": 320, "title": "Minimax H3提示词",
    "params": {"text": "subject_definitions:\n<Subject 1>：……\n\nretention_analysis:\n……"}},
   {"id": "v5", "type": "video", "x": 900, "y": 520, "w": 340, "h": 470, "title": "商议已定 · 秦琼开口",
    "apiId": "h3-video",
    "params": {"334:prompt": "<同上五块式>", "115:aspect_ratio": "16:9 (Widescreen)",
               "115:megapixels": 0.8, "135:value": 8.33}}
 ],
 "links": [
   {"id": "l1", "from": "p2", "to": "g3", "fromSlot": 0, "toPort": ""},
   {"id": "l2", "from": "p4", "to": "v5", "fromSlot": 0, "toPort": ""},
   {"id": "l3", "from": "g3", "to": "v5", "fromSlot": 0, "toPort": ""}
 ]}
```

时长 `135:value` = 提示词里写的秒数 × 5/6 四舍五入（H3 按 24fps 折算），比如写 10 秒 → `8.33`。

## 第 4 步：交给画布

三种入口，按场景选：

```bash
# A. 新建并覆盖同名画布（推荐：直接给整份 nodes/links）
curl -X POST http://127.0.0.1:8188/drama/api/free/new \
  -H "Content-Type: application/json" \
  -d '{"name":"剧名","kind":"auto","overwrite":true,"nodes":[...],"links":[...]}'

# B. 先落成本地 json，再导入（同名自动改名 -2/-3，不覆盖）
curl -X POST http://127.0.0.1:8188/drama/api/free/import \
  -H "Content-Type: application/json" -d '{"path":"F:/tmp/剧名.json"}'

# C. 改已有画布（只换 nodes/links，view 不传就保持原样）
curl -X POST http://127.0.0.1:8188/drama/api/free/save \
  -H "Content-Type: application/json" -d '{"id":"剧名","nodes":[...],"links":[...]}'
```

保存后画布会自己刷新。给人看就打开：

```
http://127.0.0.1:8188/drama/canvas?mode=free
```

（`?mode=free` 必须带，不带会按上次的模式打开，可能落在旧短剧项目上。）

## 第 5 步：跑不跑

技能口径是**只搭不跑**，把运行留给用户。用户明确要求代跑时才调：

```bash
curl -X POST http://127.0.0.1:8188/drama/api/free/run \
  -H "Content-Type: application/json" -d '{"id":"剧名","targets":[]}'   # 空 = 全部生成节点
curl -s http://127.0.0.1:8188/drama/api/free/runstate                    # 进度与结果
curl -X POST http://127.0.0.1:8188/drama/api/free/stop -d '{"hard":false}'
```

`auto` 画布按组排队：图片资产（`t2i`/`i2i`）整组入队，整组跑完再排视频（`video`）组；组内并行、组间串行。

## 检查清单（提交前逐条过）

1. 每个 `prompt` 都连到了对应用生成卡；参考图连线顺序 = 提示词里的 `<Picture N>` 顺序。
2. 每段视频至少有 1 张参考图，否则 H3 会拿占位图跑。
3. 画幅用的是 `ratios` 里的**完整字符串**，不是 `"4:3"` 这种简写。
4. 只写了从 `expose` 里核对过的 key；没把握的参数不写。
5. `id` 在本画布内唯一；`links` 的 `from`/`to` 都指得到。
6. 画布名与剧名一致；`/free/new` 同名要带 `overwrite`，否则会报「画布已存在」。
