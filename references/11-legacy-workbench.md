# 11 · 旧工作台流程（已停用，只作历史排查用）

> **2026-11-25 起画布模式是唯一交付路径**：本文件的内容（`drama.json` / `workbench.html` /
> `drama.py images|videos|merge` / `?v=` 审核闸门 / 逐阶段停下来审核）**一律不再执行**。
> 只有两种情况才翻到这里：①用户拿着一个旧项目让你排查（文件在、页面打不开、闸门报错）；
> ②要解释"以前为什么这么设计"。日常搭画布**不需要看本文件**。
>
> 本文件保留原编号，方便旧对话里「铁律 9」「铁律 14」这类引用还能对上。

---

## 一、旧流程专属的铁律（原文，编号未改）

1. **一次只推进一个阶段**。每阶段产出写进 HTML 后，**停下来让用户看**，等用户明确说"可以/继续/没问题"才进入下一阶段。
   用户提意见就改 `drama.json` 再 `build`，直到满意。

2. **人改了 HTML，就按人的改**。重读的是 `drama.json`（serve 模式点保存已直接写盘）。
   如果用户是文件模式（看到的是下载的 json），先问他要文件路径，再覆盖进项目。

3. **中文是人的入口，英文是机器的入口**。用户只改 `promptSegs[].zh`；AI 必须把中文改动**逐段、按原格式**重写进 `promptSegs[].en`，
   再把 `edited` 复位。**绝对不要把中文塞进 `en`**，也不要中英混排送生成。规则见 `references/01-h3-prompt-bilingual.md` 2.4。

4. **生成前必须同步英文**：只要还有 `edited == true`，先同步、`build`、再生成视频，不许拿旧英文去跑。

9. **必须把 HTML 真的打开给人看，并且先呈现、后生成**。每次 `build` 之后，不能只在终端里打印路径就算交付：
   - 先 `serve`，再把 **serve / status 打印出来的那条带 `?v=` 的新地址** 呈现给用户
     （推荐，页面里的「保存」会直接写回 `drama.json`；`?v=` 每次都要换，见铁律 14）；
   - 服务起不来就传 `workbench.html` 本地路径，让人直接打开它；
   - **呈现完立刻 `drama.py present --project "$P"` 登记**。
   `images` / `videos` 带硬闸门，不一致就**直接退出**，只有 `--skip-review` 能绕过（排查问题时才用）：
   - `images` 比对 `meta.reviewedHash`（提示词指纹）：提示词动一个字，指纹就变 → 必须先 `build` → 呈现 → `present`；
   - `videos` 比对 `meta.reviewedAssetsHash`（提示词 + 资产图指纹）：**图一出完/一换，指纹就变** →
     必须把出好的图呈现给人看过、`present` 之后，才允许出视频。
   一句话：**写完提示词要呈现，出完图要再呈现，人拍板了才往下走。**

   **端口纪律（踩过坑，别再来一次）**：`serve` 现在会**独占绑定**端口，指定端口被占用时
   **不会**和旧进程共存，而是自动往后顺延，并在终端打印 `[!] 端口 8765 已被占用…已自动改用 8766`。
   - **地址一律以终端打印的那一行 `工作台已启动：http://…` 为准**，不要凭记忆硬套 `8765`；
   - 如果页面打开看到的**是上一部剧**的数据，100% 是端口串台：先 `netstat -ano | findstr :8765`
     看有没有多个 PID 同时 LISTENING，把旧项目残留的 `drama.py serve` 进程（连同它的父 bash）结束掉，
     再用本项目重新 `serve`；
   - 真实端口会写进项目目录的 `.serve.json`，`drama.py status` 会把「本项目工作台正在跑的地址」打出来，
     判断"到底连的是哪部剧"以它为准。
   **没把页面呈现在人眼前 = 这一阶段没做完**，不要进入下一阶段。每个阶段完成、每批图/视频生成完，都要重新 `build` 并再呈现一次。
   **而"呈现"必须是新开一条地址**：上一阶段那个页面还开着不算数，必须用带全新 `?v=` 的地址重新打开，见铁律 14。

10. **整批入队，模型常驻**。MiniMax H3 加载一次要几十秒到几分钟。
    - 视频**默认整批一次性 `POST /prompt`**（`drama.py videos` 已实现），ComfyUI 队列连续执行，模型全程在显存；
    - 资产图同理（`drama.py images` 也是整批入队），Qwen 只加载一次就连出全部图；
    - **不许**在任务之间调 `/free`、`/interrupt`、重启 ComfyUI，也不许把"换模型"夹在一批中间；
    - **唯一例外**：人要换工作流 / 换主模型 / 换 LoRA 时，必须先停掉当前批次（`/interrupt` 正在跑的 + `/queue {"clear": true}` 清掉排队），
      再按新配置重新整批入队。半路换模型出来的片子会一半一个脸，返工更贵。
    - 只有排查问题才用 `--serial`；
    - ComfyUI 启动别用 `--lowvram` / `--novram`。

13. **换 H3 工作流 = 换模板 + 同步 `H3_NODE` 映射，不带病入队**。模板换代（`native-ref2va-20261023` → `…b`）时：
    - 只改 `references/workflows/minimax-h3.ref2va.api.json` 和 `scripts/drama.py` 顶部的
      `H3_NODE` / `H3_RATIO_OPTS` / `DEFAULT_H3_*`，**不要**在 `video_graph()` 里写死节点 id；
    - 提交前 `verify_graph()` 会核对节点映射、断链、关键值（宽高比枚举与像素/步数/种子/参考图槽位/参考音槽位与文件列表），
      有一条不过就**退出并指出是哪个节点**，`--dry` 也会跑这套自检；
    - 老项目（`settings.h3Wf` ≠ `H3_WF_TAG`）只对齐一次**上一代默认值**（上一代的 turbo LoRA、4 步），
      用户自己改过的模型 / LoRA / 步数一律不动（铁律 11）；
    - 新工作流没有的**二采高清 / VEDA**两项，`H3_RETIRED_KEYS` 会在 `migrate()` 里从老项目清掉，页面也不再显示；
      `h3Attn`（注意力后端）这一项保留但**语义变了**：现在写的是 `ModelAttentionBackend(331).attention` 的两档枚举，
      老项目里 `comfy_kitchen_int8` 这类旧值，`migrate()` 会判为不认识并回落到 `comfy kitchen attention`。

14. **每次交人审核，必须给他一条全新的地址；上一阶段那个页面还开着，不算"已经呈现"**。
    浏览器和预览面板都按 URL 判重：同一个地址第二次打开只做聚焦、**不会重新加载 DOM**，
    于是人对着上一阶段的旧页面做判断。典型症状就是：图明明已经出好落盘了，页面还写着「未生成」，
    人以为是技能坏了或 AI 没干活，实际只是他看的还是二十分钟前那一屏。
    - 呈现地址**一律取 `drama.py serve` / `drama.py status` 打印的、带 `?v=` 的那一条**
      （由 `fresh_url()` 生成，形如 `http://127.0.0.1:8765/?v=1018172600`）；
    - **每次 present 都要重新取一次**，`?v=` 的值必须与上一次不同。不许手写 `http://127.0.0.1:8765/`，
      更不许复用前面任何一条消息里已经用过的链接——哪怕它现在还能打开、还能看到内容；
    - 端口不靠记忆：以 `serve` 打印行 / 项目目录 `.serve.json` / `drama.py status` 为准；
    - **呈现前先自证这一屏是新的**：`curl -s "<新地址>" | grep "<本步刚产出的标志>"`，
      标志取本步新增的东西（刚出的图名、刚出的视频名、刚改的标题）。
      取不到就是 `build` 没真正落盘、或 serve 连的是别的项目目录，先修好再呈现，不许"先打开再说"；
    - 一批结果一起给：图/视频传本地路径，工作台传**新地址**，排在第一位让面板先开它；
      呈现完立刻 `drama.py present --project "$P"` 登记；
    - 人反馈「没变化 / 还是旧的 / 显示未生成」时，**第一步查链接是不是复用了**（以及是不是旧标签页），
      不要先去怀疑 `drama.json`、图片文件或生成流程。

15. **生成完先呈现，不许自作主张改**（2026-10-19 用户钦定，违反就是返工）。
    - **图出完 / 视频出完的第一件事是呈现**：`build` → 取新 `?v=` 地址 → 呈现（工作台排第一 + 全部产物本地路径）
      → `present` 登记，然后**停下来等人说"可以"**。
    - **禁止**在用户没点头的情况下：改资产提示词、改 `charSheet`、换种子/参数重跑、挑一张"更好的"顶掉已出的图、
      自动重剪视频、为了让画面好看擅自加戏。**发现不满意只报告 + 给方案**，等一句"改"再动手。
    - 一轮里最多只做**用户明确要求的那一件事**；"顺带优化一下"属于越权。
    - 用户说"改"之后，改完仍然要重新 `build` + 新地址呈现 + `present`，再等下一次点头。

16. **提示词阶段先校验、后呈现**。`check` 报「N 个硬问题」时 N 必须为 0 才允许 `build` / `serve` / 呈现；
    `[×]` 是硬问题，必须改提示词或数据，**不许用"页面能开"当通过**；`[!]` 是建议，能改就改，改不掉的逐条说明理由。
    校验不通过就在终端里把问题列清楚继续修，别把半成品页面推给人看。

19. **视频跑完必须合成一条整片再交人审核**（2026-10-19 用户钦定）：
    全部段 `done` 后，`videos` 会自动调 `merge` 拼成 `项目根/成片.mp4`；**紧接着把整片呈现给用户**，
    同时给出工作台的 `?v=` 新地址。不许只报"各段都好了"让用户自己一段段点开看。
    - 合并完先自己抽几帧对一遍（`ffmpeg -ss` 抽首/中/尾），确认没有错帧、错位、掉音；
    - 用户提意见要重跑某几段时，跑完再 `merge` 一次（覆盖同名文件），重新呈现整片；
    - 合并失败（多半是找不到 ffmpeg）要明说，并给出补救：装 ffmpeg 或把路径写进 `settings.ffmpeg`／`DRAMA_FFMPEG`。

---

## 二、旧工作台三阶段（原文，2026-11-25 前的交付路径）

### 第 0 步：建项目 + 探活

```bash
$PY scripts/drama.py init --title "剧名"        # 不用给 --project：自动建到 系统下载/剧名-日期/
$PY scripts/drama.py status --project "$P"
```

**产物默认落在系统「下载」目录里**（Windows 一般是 `C:\Users\<用户名>\Downloads`）：`drama.py` 会自己定位
（① 环境变量 `DRAMA_PROJECT_ROOT`；② 技能目录 `config.json` 的 `projectRoot`；③ 注册表里用户真实的下载目录；④ `~/Downloads`）。
新建出来的文件夹名就是 **`剧名-YYYYMMDD`**，`drama.json`、`workbench.html`、`assets/`、`videos/`、`voices/` 全在里面，
用户打开「下载」就能直接拿到成片，不用钻进 ComfyUI 的目录里翻。
要放别处就显式给 `--project`，或在 `config.json` 里把 `projectRoot` 指到别的盘。

`status` 会打印 ComfyUI 是否在线。**不在线就先让用户启动本地 ComfyUI**（桌面版 / `run_nvidia_gpu.bat`）。
第 1 阶段不需要 ComfyUI，可以先出提示词。

**ComfyUI 报节点缺失（`node type not found` / `value_not_in_list` / 参数区下拉读不到模型）时，先让用户把这 4 个自定义节点装到 `ComfyUI/custom_nodes/` 再重启 ComfyUI，不要改工作流绕开：**

| 仓库 | 提供 |
|---|---|
| ComfyUI 本体（≥ 0.42） | 这条链路的主体节点：`MiniMaxH3ReferenceToVideo` / `MiniMaxH3SigmaShift` / `MiniMaxChunkFeedForward` / `ModelAttentionBackend`（comfy kitchen 注意力）/ `BlockSparseAttention` / `ResolutionSelector` / `SaveVideo` / `CreateVideo` |
| <https://github.com/kijai/ComfyUI-KJNodes> | `ModelPreviewOverrideKJ`（采样过程中的低分辨率预览） |
| <https://github.com/winchao110/TaiYang_MultiImage> | 多图 / 多音轨输入（`TaiYangMultiImageLoader` / `TaiYangMultiAudioLoader`），参考图与参考音都靠它 |
| TE-Speed（MOSS 版） | 生图加速：生图工作流里的 `TESpeedMoss` 节点 |

```bash
cd <ComfyUI>/custom_nodes
git clone https://github.com/kijai/ComfyUI-KJNodes.git
git clone https://github.com/winchao110/TaiYang_MultiImage.git
#### TE-Speed（MOSS 版）：装 TESpeedMoss 节点（本机已装；换机器时按作者的 MOSS 版仓库装，别装 Qwen 版）
```

装完用 `images --dry` / `videos --dry` 验证 `verify_graph()` 能过，再入队。

---

### 第 1 阶段：提示词（一次出全三样）

先读两份规范，再动笔（阶段 C 总入口是 `references/minimax-h3-prompt/MODULE.md` v3.2.0（当时版本，现已 3.5.0），这两份是它点名的必读）：
- `references/01-h3-prompt-bilingual.md`（双语段落对、断段规则、时长口径、配音规则、JSON 落地）
- `references/h3-wenxi-v2-template.md`（**权威结构模板**：Subject/S 编号、运镜公式、光影套件、台词预算、固定尾部、交付检查）
- `references/02-asset-prompt-spec.md`（该建哪些资产、人物 10 项信息、场景/道具信息项、分辨率）
- `references/03-qwen-image-prompt.md`（**资产提示词怎么写**：八步框架、五条硬禁令、三类资产落地；模型换成 Moss Image 后写法不变）
- `references/06-camera-moves.md`（**运镜怎么选、怎么落地**：44 条目录、导演思维选用原则、T0/T1/T2/T3、跨段防闪）
- `references/07-qwen-wordbank.md`（**资产提示词取词库**：人物 18 槽 / 场景 10 槽 / 道具 8 槽 + 配额 + 正反例）

要做的事：

1. **通读素材，切段**：按 7–18 秒切成"一个主场景 + 一次关系变化 + 一条主动作链"的独立单元，
   先标硬边界，再把"问句+回答+眼神"这种小回合合并进同一段。不要凑镜头。
   **短台词 / 微动作不许单独成段**（铁律 25）：一句短台词、一个微表情、一次眼神移动、一次喉结滚动、
   一个单字语气词、一个小动作，一律并进前后相邻段；一句话能说完的连续表演不拆两句、不拆两段。
2. **写视频简介**：`meta.hook`（0–3 秒钩子）+ `meta.synopsis`（观众视角 3–6 句）+ `meta.styleLock`（统一美术风格锁）。
3. **写资产提示词**：`assets[]`，两个以上段落出现的人物/道具必须建；只写本体，不写动作/镜头/光位。
   **先查 `07-qwen-wordbank.md` 按槽位取词，每个资产只写一条**（铁律 21）——一条写完就够详细，
   不要为了"更详细"给两版让人挑；**人物和场景都要 ≥500 词**，不够就往下补槽（骨相、五官、材质、
   布料、配饰位置、陈设、光），不是补形容词。
4. **写 H3 分段提示词**：`segments[]`，每段
   - `id`（P01…）、`title`、`chapter`、`sec`（默认 7–18）、`logline`
   - `cast`：本段出场资产 id，**按 Subject 顺序**（人物在前、场景在后）
   - `refs`：本段参考图，顺序 = `<Picture N>`，段内从 P1 连续重排
   - `promptSegs`：**中英段落对数组**，英文段是唯一送生成的文本，中文段给人改
   - **构图与连续性（四铁律，见铁律 17）**：按 `settings.ratio` 决定能不能两人同框（窄屏一律一人一镜）；
     优先过脸/过肩/过腰；场景段第一句写本段开场站位与姿势；Shot 不写光影、不写人物没发生的位移
   - **运镜（铁律 20）**：先定这段的**戏眼**（观众必须在哪一秒知道什么）→ 再定**站位**（观众站在谁的位置）→
     再定**能量走向**（收 or 放），三步走完才决定要不要运镜。要就给 `camera: {"move": "<id>", "why": "<一句戏因>"}`，
     不要就给 `""`——**大部分段落应该没有运镜**。选定后把目录里的 `sentence.zh/en` **融进那一个 shot 的句子里**，
     不要另起一行贴"运镜：xxx"。档位（T0 钦点 / T1 近景 / T2 中景 / T3 缺文件）与 LoRA 挂载由脚本按本机文件实时算，你只管把戏写对；
    **该钦点的时候要敢钦点**：全场只留 1–2 个 T0，就是"这场戏非这个镜头不可"的那几场。
   - **跨段接头**：写的时候就要看上一段的最后一个 shot——本段第一个 shot 若和它**同景别 + 同方向**，
     哪怕剧情是连续接力，也必须换（换景别 / 换方向 / 插过渡镜），否则拼接会闪、人物会跳（铁律 20 最后一条）
5. **给每个人物写音色提示词**（整部剧共用一条，铁律 12）：
   - `assets[].voicePromptZh`（中文一句，40–80 字，送模型）+ `assets[].voicePrompt`（英文镜像，可选）；
   - 内容写：年龄段与性别呈现、音域、音色质感、语速、音量、句尾习惯、情绪变化，最后带一句"禁止××"；
   - `voice` 先留空（人会在「资产」页选参考音 / 上传音频；一旦挂了参考音，这句话自动退居兜底）；
   - 同一个角色的这条描述**只写一次**，所有分镜共用；**不要**在 `promptSegs` 里重复写声线，也**不要**写
     `S1 永远是说话人` 这类句子。

写完：

```bash
$PY scripts/drama.py check --project "$P"    # 自检：缺提示词 / 中英段数不一致 / Picture 编号 / 尾部缺失 / H3 落地八条
$PY scripts/drama.py build --project "$P"
$PY scripts/drama.py serve --project "$P" --port 8765
```

`check` 除常规项外，还会按 **H3 落地规则 + 构图连续性四铁律**逐镜扫一遍（细则见 `references/01-h3-prompt-bilingual.md`
第「四之二」「四之三」节）：
道具凭空消失、风格演成正剧、抽象心理描写、一镜多事件/姿势瞬移、不可识别的电影术语、
多人同框无站位、窄屏双人同框；以及**窄屏禁同框、Shot 光影、跨段指代、场景段开场站位**。
**报出来的每一条都要改提示词，不要放着不管**——这些正是"文字通顺、模型做不到"的那一层。
**Shot 里不许再写"身后是沙发靠背和墙面"这类背景句**：场景已在场景段声明一次，重复只会稀释动作（2026-10-19 用户要求取消）。

`check` 还会过一遍**运镜**（`references/06-camera-moves.md`）：`camera.move` 是不是目录里的合法 id、
`camera.why` 有没有写、相邻两段是不是用了同一个运镜、**相邻两段"尾镜 vs 首镜"是否同景别同方向（硬问题）**；
ComfyUI 在线时还会按本机 LoRA 列表提示这条运镜是 T0 / T1 / T2 / T3（T3 = 本机缺文件，不挂 LoRA 用降级句）；
钦点太多（超过段数一半）也会给建议。
ComfyUI 不在线时这一项跳过并给一条建议，不会误报。

**呈现前必须先过 `check`（铁律 16）**：`自检：N 个硬问题` 里 N 必须为 0，`[×]` 一条都不许带进页面；
`[!]` 建议能改就改，改不掉的在回复里逐条说明理由。校验没过就呈现等于让用户替你排查。

`build` 默认会顺带把音色参考句同步进提示词（铁律 12）。**只改界面、不想动提示词**时加 `--no-audio-sync`：
提示词内容与审核指纹保持不变，页面照样换新模板。

然后**把页面打开给人看**（铁律 9 + 铁律 14）：把 **serve / status 打印的那条带 `?v=` 的新地址** 呈现给用户
（默认 `--port 8765`，被占用会自动顺延，**以打印值为准**，别硬拼 8765；`?v=` 每次都要新，不许复用上一步的链接）；
起不来就传 `workbench.html`。**页面打开后再登记一次**，否则第 2/3 阶段会被闸门拦住：

```bash
$PY scripts/drama.py present --project "$P"
```

页面四页：**简介**（钩子/视频简介/风格锁 + 分段总览）、**资产**（提示词 + 出图 + 人物音色）、
**视频提示词**（五块式中英对照 + 音色总览；旧项目顶部仍有全局画质块）、**成品**（播放器）。

**音色在「资产」页定**（铁律 12），人物卡图片下方就是音色区：
- **参考音频**：下拉选参考音库里的音色 → 「▶ 试听」；不满意就「替换音频」或「上传参考音」直接传自己的；
- **固定音色**：不选参考音，直接改 `音色提示词 · 英文 / 中文`（整部剧共用一条）；
- 两者二选一，页面会打标签：`参考音频` / `系统音色` / `缺音色`（红标，必须补）。

在「视频提示词」页用户可以：
- 页首「音色总览」只读展示每个人物当前走哪条路（要改请回资产页，避免同一件事两个入口）；
- 顶部「全局画质与摄影前置」一块，改一次对所有分镜生效；
- 默认是**整段视图**：一个分镜（P01、P02…）就是一整段英文 + 一整段中文，不按段落拆卡片；
  改中文时**段与段之间空一行**（页面按空行切回 N 段，切不出 N 段会拒绝写入并提示），
  需要逐段对照时点顶部的「切成逐段编辑」；改过会打上"待同步"标记，保存后写回 `drama.json`。

**等用户确认**。用户说"改好了"之后：
```bash
# 1) 读 drama.json，找出 edited == true 的段，逐段把中文意思重写进对应英文段（保持原格式、段落数、标签）
# 2) 复位 edited，然后
$PY scripts/drama.py build --project "$P" && $PY scripts/drama.py check --project "$P"
```
再呈现一次，让用户核对英文。

---

### 第 2 阶段：生成资产图

> 闸门：`images` 会先查 `meta.reviewedHash`。没呈现过、或提示词在上次呈现后改过 → 直接退出（`--skip-review` 才能绕过）。

```bash
$PY scripts/drama.py images --project "$P"                  # 用 HTML 里选的 UNet / CLIP / VAE
$PY scripts/drama.py images --project "$P" --clip "Moss_image\qwen3.5_9b_int8_convrot.safetensors" --only c1   # 临时换 CLIP
```

- **整批入队**：全部图一次性 `POST /prompt`，Qwen 只加载一次就连出全部图（铁律 10）；每出一张就写回 `drama.json` 并重建 HTML。
- 人物图自动拼「人物视图模板」（默认 **4:3 三段**：左=大幅脸部特写 / 中=无头全身像，颈部平整截断 / 右=有头背面照，
  肩膀与左侧视图齐平；模板存在 `settings.charSheet`，工作台资产页可改，改完只影响本项目）；
  场景自动拼「全景宽构图」；道具自动拼「纯白背景单件」。
  人物画布旧默认是 4:3（16:9 会把三段压变形）；**但现行一律以画布设置里的「画面比例 / 分辨率」为准，见铁律 24**，
  这里只是旧工作台的默认值。
- 旧工作台默认百万像素：人物 / 场景 / 道具统一 **2.0 MP**；默认比例：人物 **4:3**、场景 **16:9**、道具 **1:1**。
  **画布模式不认这些，只认 SKILL 控制设置**（铁律 24）。
- **小脸抹除只发生在人物参考图上**（2026-10-24 用户钦定）：`settings.imgFaceEraseChar`（默认**开**）决定人物资产
  要不要挂 `TaiYangSmallFaceErase(79)`；**场景 / 道具一律不挂**（那里的小脸就是画面内容，抹掉只会留补丁），
  没有第二个开关。判定只有一个入口 `face_erase_for(settings, type)`，别在别处自己判；
  `images` 会逐资产打印「小脸抹除 开/关」，汇总行是「人物 开｜场景 / 道具 不抹」。
- **生图有两套参数，页面顶部下拉选一套**（2026-10-25 用户钦定，铁律 11 的补充）：
  - **第一套 · Qwen-Image 2.1（原版 25 步）**：`qwen-image21.quality25.api.json`，暴露 UNet / CLIP / VAE / 步数；
    这套工作流里**没有小脸涂抹节点**，所以页面上不显示那个开关（显示一句说明）。
  - **第二套 · Moss Image（TE-Speed 加速，50 步）**：`moss-image.te-speed.api.json`，暴露 UNet / CLIP / VAE / 步数 / 人物参考图小脸自动抹除。
  - **默认第二套**；两套各存一份 `settings.imgPacks[引擎]`，切换互不覆盖（页面切套时先收旧那套、再铺新那套），
    `settings.imgEngine` 记当前选的是哪套，`imgWfTag` 跟着引擎走。
  - 两套的 CFG、采样器、TE-Speed 加速参数、小脸节点五个参数**全部写死吃各自工作流的默认**（`img_pack_defaults()`），
    不进页面；真要调就改 `DEFAULT_IMG_*` / `QWEN_IMG_*`，不要在页面上加字段。
  - 生成时按引擎取 `IMG_ENGINES[引擎]["wf"] / ["node"]`：节点 id 两套完全不同，**不许拿一套的映射去跑另一套**。
- 用户对某张不满意：在 HTML 里改提示词再点「生成这张」，或直接「上传替换」自己的图。
- **AI 不许自己动**：看到不满意的图，只能报告问题 + 给修改方案，等人点头再重出（铁律 15）。
- 失败了先看 `references/04-comfy-api.md` 的排查顺序，不要盲目重跑。

生成完让用户逐张确认，**等确认**再进第 3 阶段。每张图落地后脚本都会自动 `build`，但**必须再呈现一次并 `present` 登记**
（**用一条新的 `?v=` 地址**，铁律 14：不得让人继续看第 1 阶段那一屏），
否则第 3 阶段的闸门会把你挡住（这是设计，不是 bug）。

---

### 第 3 阶段：生成视频

> 闸门同上，而且更严：`videos` 比的是「提示词 + 资产图」指纹，图一生成就变 → 必须重新 `build`、再把图给人看、
> `present` 登记（**又是新的一条 `?v=` 地址**，铁律 14），等用户明确说"图可以了，出视频"才跑。

```bash
$PY scripts/drama.py videos --project "$P"                          # 整批入队，全部段
$PY scripts/drama.py videos --project "$P" --only P01,P03           # 只跑指定段
$PY scripts/drama.py videos --project "$P" --steps 6 --megapixels 1.2   # 临时调参数
$PY scripts/drama.py videos --project "$P" --ratio 16:9                 # 临时换画幅（分辨率选择器会重算宽高）
$PY scripts/drama.py merge  --project "$P"                              # 手动重拼成片（默认 成片.mp4）
```

### 全部跑完 → 自动合并成片并交人审核

`videos` 跑最后一条时，只要**每一段都 `status == done` 且有视频文件**，脚本会自动调用 `merge`，
把各段按 `segments` 顺序拼成 `项目根/成片.mp4`（先 `-c copy` 无损；时长对不上或编码不一致时自动回退
libx264 重编码 + 统一分辨率/帧率/音轨），并把结果写进 `meta.finalVideo / finalVideoAt / finalVideoSec / finalVideoParts`，
工作台「成品」页顶部会多出一个整片播放器 +「下载整片」。

- 想单独跑某几段对比 → `videos --only P02` 不会触发合并（没全齐）；
- 全齐但不想合并 → `videos --no-merge`；
- 只合已生成的段（预览用）→ `merge --partial`；
- 换了参数重跑某几段之后，重新 `merge` 一次即可，文件名不变、旧成片被覆盖；
- 合并失败**不算生成失败**：会打印原因（多半是找不到 ffmpeg），各段原片仍然完好。

**合并完必须做的一步**：直接把 `成片.mp4` 呈现给用户（连同工作台的 `?v=` 新地址），
让用户一次看完再提意见——不要只报"四段都好了"让用户自己一段段点开。

**ffmpeg 从哪来**：先看环境变量 `DRAMA_FFMPEG`，再看 `settings.ffmpeg`，然后 PATH，
最后自动找剪映自带的那份（`%LOCALAPPDATA%\JianyingPro\Apps\*\ffmpeg.exe`，本机已验证可用）。
都没有就装一个 ffmpeg，或把路径写进上面任一处；`ffprobe` 不需要，时长/分辨率由 `ffmpeg -i` 解析。

视频参数全部在 HTML 的「视频参数」卡里改，`drama.json` 的 `settings` 里对应：

| 界面 | settings 字段 | 说明 |
|---|---|---|
| H3 主模型 | `h3Model` | 选项来自已连接 ComfyUI 的 `models/diffusion_models`（读 `UNETLoader.unet_name`），写进节点 192 |
| LoRA 五个位置 | `h3Lora` / `h3Lora2` / `h3Lora3` / `h3Lora4` / `h3Lora5` | 页面上 5 行下拉（左侧带 1–5 序号），选项来自 `models/loras`，依次写进节点 `53` / `400` / `490` / `492` / `493`。**1 号位默认挂 `dmad_v4 step600`，2–5 号位默认「（不挂 LoRA）」**；哪一格选空，那颗节点就整颗从链上摘掉、链条自动接回去。五条按 1→2→3→4→5 顺序串联，`331` 吃链条末端 |
| LoRA 强度 ×5 | `h3LoraStrength` / `h3Lora2Strength` … `h3Lora5Strength` | 与五格一一对应；1 号位默认 0.8，2–5 号位默认 0.75，范围 -2～2。原来写死的风格 LoRA `MysticXXX_MMH3-V1` 现在只是下拉里的普通选项，想用就在 2 号位选它、强度 0.35 |
| CLIP | `h3Clip` | 选项来自 `models/text_encoders`（读 `CLIPLoader.clip_name`），写进节点 38；类型 `minimax`。H3 主模型要 **32B（5120 维）**，8B 会在采样器报形状不匹配 |
| 视频 VAE | `h3VideoVae` | 选项来自 `models/vae`（读 `VAELoader.vae_name`），写进节点 36；参考图编码与视频解码共用 |
| 音频 VAE | `h3AudioVae` | 同上，写进节点 37；音频 latent 解码 |
| 随机种 | `seed` | 0 = 每次随机；每段按「生成后控制」往后推，写进节点 407 |
| 生成后控制 | `afterGenerate` | `fixed` / `increment` / `decrement` / `randomize` |
| 宽高比 / 百万像素 | `ratio` / `megapixels` | 写进 `ResolutionSelector(252)`：宽高比枚举 + 像素（宽度 32 对齐），宽高再连线进 413 |
| 生成步数 | `steps` | 写进 `BasicScheduler(261).steps`，默认 5（dmad_v4 蒸馏 LoRA 按 4–5 步走） |
| 每段时长 · 最短 / 最长 | `segSecMin` / `segSecMax` | 两个小下拉，**实传秒数**（5–15），默认 **6 / 15**。`gen_sec()` 先按 5/6 折算，再夹进这个区间；区间按项目存，也进参数记忆。**拉长时长后台词与动作要按新秒数重写**，`check` 会提示「实传被拉到 X 秒」 |

| 模型稀疏注意力 | `h3Sparse` | **只给一个勾选**。勾 = `BlockSparseAttention(332)` 留在图上（`sol-attn`、τ=1.3 等内部参数保持模板原值，不暴露）；不勾 = 整颗摘掉，`333.model` 直连 `331` |
| 模型注意力加速后端 | `h3Attn` | 下拉两档，写进 `ModelAttentionBackend(331).attention`：默认 `comfy kitchen attention`（量化 INT8，快）；`pytorch attention`（原生，稳）。值不在两档里会回落到默认 |
| 模型计算 FP16 | `h3Fp16` | **只给一个勾选**，写进 `TaiYangH3FP16Turbo(439)` 的「启用」（节点常驻图上，关 = 原样透传）。默认关；节点内部量化范围 / 数值保护 / 控制台信息按模板原值走，不暴露 |
| 显存分块加载 | `h3VramChunk` | **只给一个勾选**，写进 `TaiYangH3ActivationChunk(431)` 的「启用」。默认关；三段长度（注意力 4096 / 位置编码 8192 / 前馈 4096）按模板原值走，不暴露 |
| 运镜 LoRA（**自动，不在界面**） | 不落 `settings`，挂在 `segments[].camera` | 每段最多 1 个，写进独立节点 `491`（模板里没有就按 `400` 复制一颗）。**不占上面三个可选位**；档位 T0 钦点 / T1 近景 / T2 中景 / T3 缺文件，找不到文件就不挂、不写触发词，改用降级句。链条顺序 `192 → 53 → 400 → 490 → 491 → 331 → 332 → 333` |

`videos` 每跑一段会打印这一段的运镜决定，例如：

```
[P03] 运镜：B1 推镜头（T1）｜原生不挂 LoRA
[P05] 运镜：D1 希区柯克变焦（T0·导演钦点）｜LoRA MiniMaxH3\dolly_zoom_minimaxh3_v1.safetensors @ 1.0｜触发词 dolly_zm
[P07] 运镜：F3 斯坦尼康（T3）｜本机没有这个 LoRA → 降 T3，纯提示词
```

（`T0` 出现是因为那段写了 `"lead": true`；没写就是按景别走 T1 近景 / T2 中景。）

`--dry` 也会打印这一段，**先 `--dry` 过一遍全部段**，就能在真正排队前看清"哪几段会降级、哪几段会挂 LoRA"。

> 已移除的两项（新工作流里没有对应节点）：`h3Hd` 二采高清、`h3HdMegapixels` 二采目标像素、`h3Veda` VEDA 加速。

### 参数记忆：这些项会跟着人走到下一部剧

生图参数（**两套**：第一套 Qwen-Image 2.1 / 第二套 Moss Image，整套存 `imgEngine` + `imgPacks`，切到哪套用哪套）
+ 比例 / 百万像素 / 人物视图模板
+ 视频参数（主模型 / 五格 LoRA 与五个强度 / CLIP /
视频 VAE / 音频 VAE / 步数 / 种子 / 生成后控制 / 注意力后端与三个分块参数 / ComfyUI 地址）**保存在技能目录的 `settings.user.json`**，不随项目丢失：

- **写**：工作台点任何一次「保存参数 / 保存」都会顺带写一遍（`/api/save` → `remember_settings()`），
  以最后一次保存为准；只写 `REMEMBER_KEYS` 里那些参数项（生图整套 `imgEngine` + `imgPacks` + 视频 16 项 + 种子 / 生成后控制 / 人物视图模板）；
- **读**：`new_state()` 和 `migrate()` 都优先用记忆值——新项目 `init` 直接继承；老项目缺字段也吃记忆值，
  项目里已经写了的字段不会被覆盖（项目仍然是这一轮的最终口径，铁律 11 不变）；
- **不记**：剧情、钩子、简介、风格锁、资产、提示词、音色、审核登记。别把"记住参数"理解成"记住这部剧"；
- **管理**：`drama.py settings` 看当前记忆，`--from <项目>` 用某个项目的参数覆写记忆，`--reset` 删掉记忆回到内置默认；
- 换了机器 / 换了 ComfyUI 地址，记得 `--reset` 或重新保存一次，否则新项目会带着旧机器的地址和模型路径起步。

### 第 3 阶段用的 H3 工作流（`references/workflows/minimax-h3.ref2va.api.json`）

来源：`MiniMax_H3API专用v3.json`（用户导出，2026-11-04 替换）。**全部节点都来自 ComfyUI 本体**，
除参考图/参考音加载器（TaiYang）外不需要任何自定义节点包。链路：

```
UNet(192) → LoRA 1号位(53) →[LoRA 2号位(400)]→[LoRA 3号位(490)]→[运镜 LoRA(491)]
 → 模型计算 FP16(439) → 显存分块加载(431) → 注意力后端(331, kitchen / pytorch)
 → 块稀疏注意力(332, sol-attn τ1.3，可整颗摘掉) → SigmaShift 12/3(333)
     ├→ 基本调度器(261, simple / 5 步)
     └→ 基本引导器(408)
噪声(407) + 引导器 + 采样器(411, euler) → 视频解码(253) / 音频解码(254) → CreateVideo(418, 24fps) → SaveVideo(417)
提示词(424) + 参考图(421) + 参考音(414) + 宽高(252) → Ref2VA(413) → 条件 / 潜空间；时长由 259 → 帧数表达式(250)
```

> 方括号里的节点是**按需出现**的：模板本身只有 `192 → 53 → 400 → 331`；`490`/`491` 在需要时由 `video_graph()`
> 按 `400` 复制出来，接在 `400` 之后、`331` 之前，链条自动重接。**顺序固定为 53 → 400 → 490 → 491**，
> 三个可选位永远在运镜位之前（运镜 LoRA 是最后拧上去的那一下）。

- 提示词走 `PrimitiveStringMultiline(424).value`（纯文本）。
- **宽高不写死**：`ResolutionSelector(252)` 按「宽高比枚举 + 百万像素（宽度 32 对齐）」算好，再连线进 `413.width/height`。
  枚举必须与 ComfyUI 节点定义逐字一致（`H3_RATIO_OPTS`，形如 `9:16 (Portrait Widescreen)`），写错会在入队时被拒。
- 参考图 `TaiYangMultiImageLoader(421)` 16 路输出，按 `ref_images.ref_image_0..N` 逐张挂（节点上限 9 张）；
  参考音 `TaiYangMultiAudioLoader(414)` 8 路输出，挂到 `ref_audio_0..N`（`<Audio 1>` ↔ `ref_audio_0`），
  技能最多挂 `AUDIO_SLOTS = 3` 路。**没挂参考音时 414 整颗从图上摘掉**。
- **五条 LoRA 串联**：`53`（1 号位）/ `400`（2）/ `490`（3）/ `492`（4）/ `493`（5）全部由页面五行下拉 + 五个强度控制，
  顺序 1→5。**后三个（490 / 492 / 493）模板里都没有**，由 `video_graph()` 在该格真挂了东西时按 `400` 复制出来；
  `491` 留给运镜 LoRA，所以 4、5 号位从 492 起。
  任何一格为空 → 该节点整颗摘掉、链条重接；五格全空时 `331.model` 直接接回 `192`。
  校验见 `verify_graph(..., loras=[...])`：条数与顺序都要和页面一致。
- **运镜 LoRA 排在五格之后**：节点 `491`，同样按 `400` 复制，接在链条最末（`... → 493 → 491 → 331`）。
  它**不由页面控制**，由每段的 `segments[].camera` 在 `videos` 里实时决定（见铁律 20）；
  `verify_graph(..., motion_lora=(name, strength))` 会卡两件事：该挂却没挂、不该挂却还在图上。
- **注意力两块**：`ModelAttentionBackend(331)` 的 `attention` 由页面下拉控制（两档枚举）；
  `BlockSparseAttention(332)` 只由页面那个勾选控制，**摘节点**而不是改参数——内部 `sol-attn / tau / min_tokens` 保持模板原值。
- **两颗显存开关**：`TaiYangH3FP16Turbo(439)` 与 `TaiYangH3ActivationChunk(431)` 常驻图上，
  页面各一个勾选，只改节点的「启用」；节点内部参数（量化范围 / 数值保护 / 三段 token 长度）保持模板原值。
  链路是 `400 → 439 → 431 → 331 → 332 → 333`。
- **分块前馈(401) / 低显存注意力(403) / 预览覆盖(329) 已随新版工作流移除**（2026-11-04）：
  页面对应的三个数字项（分块数 / 序列阈值 / 头分块数）一并删掉，老项目残留由 `migrate()` 清掉。
- **没有二采高清 / VEDA / 分块解码 / 人脸精修**：`h3Hd / h3HdMegapixels / h3Veda` 已从页面和 `REMEMBER_KEYS` 移除，
  老项目残留由 `H3_RETIRED_KEYS` 在 `migrate()` 清掉。
- 输出走 `SaveVideo(417)`（format / codec = auto → mp4）；`history.outputs` 里仍是 `images` 键，
  `comfy_api.pick_video` 按扩展名挑文件。
- 每次提交前 `verify_graph()` 会自检：节点映射、断链、宽高比枚举是否合法、像素是否 > 0、
  参考图/参考音槽位与文件列表是否一致，不通过直接退出并指出是哪个节点（`--dry` 也会跑）。


模型列表走 `GET /api/models`：serve 进程每次**现读** ComfyUI 的 `/object_info`，**不做任何缓存**（浏览器端同样
`cache: no-store`）。页面每次打开、每次切到「资产 / 视频提示词」页、每次点「刷新模型列表」都会重读一遍，
所以下拉里只会有此刻真实存在的模型文件——删掉的模型不会赖在列表里。

- 保存过的模型如果已经不在 ComfyUI 里：前端 `alignModels()` 会把它切到「默认名若存在则默认名，否则列表第一项」
  （LoRA 特殊情况：文件没了就不挂 LoRA），并在参数区提示 + 弹一次 toast，同时置脏，等用户点保存落盘。
- 读不到列表（ComfyUI 离线 / 地址错）时：下拉只显示一条「（ComfyUI 里没读到模型）」占位，**不动项目里已存的模型值**，
  免得把设置改成空。ComfyUI 起来后点「刷新模型列表」即可。

- **整批入队**：先把所有段的参考图/参考音上传、工作流建好，再连续 `POST /prompt`，最后统一收结果。
  ComfyUI 队列连续执行，模型只加载一次（铁律 10）。
- 每完成一段就写回 `drama.json` 并重建 HTML，成品页立刻出现播放器。
- 参考音：`cast` 里前三个"已绑定参考音"的角色会挂 `ref_audio_0..2`（新工作流没有 audio_mode 开关，挂了就是参考音）；
  其余角色走模型原生生成，但提示词里仍有他们的固定音色描述。
- 音色句由 `build` / `videos` 调 `sync_voice_tags()` 自动补/改（铁律 12）：挂参考音写 `<Audio N>`，
  没挂就写该人物的固定音色提示词。换完音色一定要重跑 `build` 再呈现（提示词变了 → 指纹变了）。
- 中途断了直接重跑同一条命令，已完成的会跳过（`--force` 才重跑）；**重跑前不要重启 ComfyUI**，模型还在显存里。
- 单段失败不会中断整批，失败原因写进 `segments[].error`，页面卡片上会看到。
- 耗时心里要有数：原生 Ref2VA + comfy kitchen 注意力 + sol-attn 块稀疏，
  **第一次跑先只跑一段量实际速度**，再按实测值 × 段数估算告诉用户。**开跑前先把预计总时长告诉用户**，长批次分批跑。
  参考量级（RTX 2080Ti / 0.9MP / 5 步 / 3 张参考图）：7 秒的段约 14.5 分钟。
- **速度三件事**（报工期时按实测说，别直接套旧数字）：
  1. **时长要落在帧数干净档上**。工作流的 `ComfyMathExpression(250)` 会把帧数补齐到 `5 (mod 17)`，
     能精确对齐的是 **243 帧 = 10.125s** 和 **345 帧 = 14.375s**；落在档间的时长会被就近吸到别的档。
     `check` 会打印每段实际帧数。
  2. **参考图每多挂一张就多一截 token**：参考图逐张进 `ref_images`，`ref_image_size` 默认 `match`（按生成像素面积缩放）。
     场景图不是每段都必须挂，靠 `<Subject 3>` 文字锁场景也能过。
     → 不挂场景图的段，场景 Subject 就写全空间锚点当文字描述，**但照样不许写「无参考图 / 弱参照」**；
     挂了图的段一律写「参考图<Picture N>」（阶段 C 口径）。
  3. **机器状态浮动极大**：同一台机、同一参数，一天里每步可以从 95s 飘到 168s（250W 功率墙 + 长跑降频）。
     所以「比我在 ComfyUI 里慢」这类反馈，先看 `user/comfyui.log` 里那次运行的 `Tile plan` 与每步 `s/it`，
     再对比 token 数 `S`，**不要凭感觉归因到技能**。

最后：

```bash
$PY scripts/drama.py check --project "$P"
```

需要拼接成片时，用本机 ffmpeg（例如剪映自带）按 `segments` 顺序无损 concat：

```bash
FF="<ffmpeg 路径>"
for id in P01 P02 P03; do echo "file 'videos/$id.mp4'" >> list.txt; done
"$FF" -y -hide_banner -f concat -safe 0 -i list.txt -c copy -movflags +faststart "成片.mp4"
```

---

## 三、阶段与产物一览（旧流程）

| 阶段 | 产物 | 谁来改 | 确认点 |
|---|---|---|---|
| 1 提示词 | `meta` + `assets[]` + `segments[].promptSegs/refs/cast` | AI 写，人改中文 | 钩子狠不狠、英文格式对不对、中文是不是他想表达的 |
| 2 资产图 | `assets[].image` | 脚本生成，人可上传替换 | 人脸像不像、场景对不对、留白够不够 |
| 3 视频 | `segments[].video` | 脚本生成 | 口型、音色、光影、有没有多出人 |
