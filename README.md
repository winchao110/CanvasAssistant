# CanvasAssistant（画布助手）

仓库地址：https://github.com/winchao110/CanvasAssistant

给一句话、一篇小说或一份剧本，在本地 ComfyUI 里搭好一张**自动短剧画布**：
左侧一张完整剧本卡，每个资产一张提示词卡 + 一张生图卡，每段一张 H3 提示词卡 + 一张视频卡，
提示词全部填好。出图、出视频由你自己在画布上点运行。

## 安装

```bash
git clone https://github.com/winchao110/CanvasAssistant.git ~/.workbuddy/skills/CanvasAssistant
```

Windows 放到 `C:\Users\<你>\.workbuddy\skills\CanvasAssistant\` 即可。重启对话后生效，
说「画布助手」「搭一张画布」都能触发。

## 怎么用

1. 启动 ComfyUI，浏览器打开 `http://127.0.0.1:8188/drama/canvas?mode=free`（`?mode=free` 要带上）。
2. 画布左侧「设置 → 本地全自动短剧SKILL控制设置」里定好四件事：
   资产图 / 视频的**提示词语言**、**画面比例**、**分辨率**，以及人物参考图的**前置提示词**。
   保存后，下一次搭画布生效。
3. 对助手说「用这个剧本搭一张画布」（贴原文、给文件或直接说个点子）。
   助手会按顺序做：读上面的设置 → 出分镜脚本 → 出人物/场景/道具提示词 → 出每段 H3 提示词
   → 把画布提交到 ComfyUI 并打开给你看。

## 在画布上做什么

- 顶部「运行」：自动短剧画布按**组**排队——先整组跑完资产图，再整组跑视频。
- 提示词卡直接改字；生成卡上点一下就地改参数；右键可重命名、复制、删除。
- 卡片上「继续运行」：从这张起往后排队。
- 「加载音频」卡：给某一段配参考音，连到对应视频卡即可。
- 「停止」：不再排队，等当前这张跑完（硬停会把正在跑的一起掐掉）。

## 命令行（可选）

助手内部走的也是这套，手工调时可以直接用：

```bash
python scripts/canvas_bridge.py probe                            # 探活 + 打印当前设置
python scripts/canvas_bridge.py template > board.json            # 拿一份带注释的骨架
python scripts/canvas_bridge.py build --board board.json --dry   # 只看装配结果，不提交
python scripts/canvas_bridge.py build --board board.json         # 提交成画布
```

## 组成

- `scripts/`：探活、按设置装配画布、提交；`scripts/canvas_bridge.py` 是唯一入口。
- `references/`：剧本（cinematic-director）、资产提示词（08 模板）、H3 提示词（minimax-h3-prompt）
  三套模板与各自规范；`10-write-canvas.md` 是「手写画布 JSON」的规范。
- `SKILL.md`：完整流程与铁律（助手读这份）；`使用手册.md`：给人看的中文说明。

## 环境

- Python 3.9+，只用标准库。
- 本地 ComfyUI（默认 `http://127.0.0.1:8188`）。
- 画布本体来自 ComfyUI 自定义节点包 `ComfyUI-DramaCanvas`（`/drama/canvas` 页面 + `/drama/api/*` 接口）。
