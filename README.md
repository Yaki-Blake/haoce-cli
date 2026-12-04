# 好策工具包（刷时长 + 做题）

一个目录包两件事：**刷阅读时长** 和 **做题（讨论 / 回复 / 摘抄 / 朗读 / 读书报告）**。
只依赖 Python + requests + aiohttp，不依赖任何在线仓库。

> **免责**：仅供个人学习与技术研究。自动化操作很可能违反平台用户协议，可能导致
> 成绩作废、账号封禁或纪律处分，风险与后果由使用者自行承担。请低频使用、不要
> 分享自己的登录态。

## 文件清单

| 文件 | 作用 |
|---|---|
| `启动.bat` | 双击入口，出菜单 |
| `menu.py` | 交互菜单 |
| `web_login.py` | 网页口登录 / 补 cookie（账号+密码） |
| `usb_cookie.py` | 手机 USB 调试取 cookie（免 root，网页口不行时用） |
| `_uhao.txt` | 本地登录态（自己生成，**不要提交**），两个入口共用 |
| `brush_time.py` | 刷阅读时长主脚本 |
| `haoce.py` | 好策接口 SDK（异步，做题接口都在这） |
| `tasks.py` | 做题命令行：gates / topics / reply / post / zhaichao / reading / status / score |
| `ai_client.py` | LLM 客户端（OpenAI 兼容协议，key 不落盘） |
| `ai_config.example.json` | AI 做题配置模板，复制成 `ai_config.json` 改自己的 |
| `ai_task.py` | AI 做题主脚本：拉语料 → LLM 生成 → 字数校验 → 提交 |
| `pretty.py` | 输出排版层：表格、中文标签、人话时长/数字，全项目共用 |
| `secret_store.py` | API key 的本机加密存储（Windows DPAPI，密文在 `%LOCALAPPDATA%\haoce_ai\`） |
| `cache/corpus_<book_id>.json` | 章节正文语料缓存（摘抄的原文取自这里，运行后生成） |
| `out/plan_<book_id>.json` | 本次生成的内容（提交前先看这个，运行后生成） |

## 零、装依赖

```
pip install -r requirements.txt
```

## 一、双击 `启动.bat`

```
1. 登录（账号 + 密码）
2. 看阅读情况（时长 / 字数 / 章节）
3. 开始刷时长
4. 看做题完成度（各项还差多少）
5. USB 提取 cookie（网页登录失效时用手机）
6. 看成绩单（老师打分 + 完成度）
7. AI 做题（写讨论 / 回复 / 摘抄 / 报告 / 朗读）
8. 看课程里哪些书还差任务
9. 设置 AI 接口（key / 地址 / 模型）
0. 退出
```

`_uhao.txt` 两种入口共用，登录过一次两边都能用。

## 二、刷时长

```
python brush_time.py --target 3600           # 干跑，只看计划
python brush_time.py --target 3600 --write   # 真刷 1 小时
```
菜单里选 `3` 走的就是后台挂起版：关窗口不影响，日志在 `brush_latest.log`。
选完秒数回车后会显示「后台服务已挂起，当前页面可以关闭了」+「点击任意键关闭当前页面」，
**窗口不会自己关**，等你自己按任意键后才退出（退出码 42，bat 收到后直接收尾、不再重复 pause）。

## 三、做题（`tasks.py`）

默认全部 **dry_run**：只做本地校验、算字数，一个请求都不发。加 `--go` 才真提交。

```
# 看还差多少（只读）
python tasks.py gates --book <书号>
python tasks.py status
python tasks.py score        # 成绩单：老师实际打分 + 各任务完成度

# 看有哪些帖子可回（只读）
python tasks.py topics --book <书号> --tag 0 --page 1

# 回复某条帖子（>=25 词）
python tasks.py reply --book <书号> --topic-id <帖号> --text "..." --go

# 发讨论帖 tag 0 / 读书报告 tag 5（报告 >=250 词）
python tasks.py post --book <书号> --tag 0 --title "..." --text "..." --go
python tasks.py post --book <书号> --tag 5 --title "..." --text "..." --go

# 摘抄 tag 6：见解 >=25，必须配 --excerpt 原文
python tasks.py zhaichao --book <书号> --text "见解..." --excerpt "原文..." --go

# 朗读 tag 3：AMR 音频 + 文本 >=50 词
python tasks.py reading --book <书号> --text "..." --audio a.amr --go
```

字数口径复刻前端 `HC.wordCount`：连续 ASCII 记 1 词，每个汉字记 1 字。门槛不达标时脚本会拦住不提交（提交了也不计入）。

**不想回复的人**（老师、助教、自己）用环境变量列出来，逗号分隔：

```
$env:HC_SKIP_UIDS = "12345,67890"     # PowerShell
```

`tasks.py topics` 会把他们标成「老师」，`ai_task.py` 会自动跳过他们发的帖；自己的 uid 是运行时从登录态读的，不用手填。

## 四、AI 做题（`ai_task.py`）

接 LLM 自动写讨论帖 / 回复 / 摘抄 / 读书报告 / 朗读稿，缺多少补多少。

### 先设接口（key + 地址）

```
copy ai_config.example.json ai_config.json
```

菜单选 `9`（或命令行 `python ai_task.py --set-config`）：

```
供应商       默认模型                  接口地址                                        说明
───────────  ────────────────────────  ──────────────────────────────────────────────  ─────────────────────
deepseek     deepseek-chat             https://api.deepseek.com/chat/completions       DeepSeek 官方（便宜，需充值）
siliconflow  Qwen/Qwen2.5-7B-Instruct  https://api.siliconflow.cn/v1/chat/completions   硅基流动（聚合多家模型）
dashscope    qwen-plus                 https://dashscope.aliyuncs.com/...               阿里云百炼（qwen 系列）
moonshot     moonshot-v1-8k            https://api.moonshot.cn/v1/chat/completions      月之暗面（kimi 系列）
openai       gpt-4o-mini               https://api.openai.com/v1/chat/completions        OpenAI 官方（国内直连常超时）
zhipu        glm-4.5-flash             https://open.bigmodel.cn/api/paas/v4/...         智谱 GLM（免费档可用）
ollama       qwen2.5:7b                http://127.0.0.1:11434/v1/chat/completions       本机 Ollama（离线，不要 key）
custom       自己填                    自己填                                           自定义地址（中转站 / 自建网关）
```

按提示依次填：**供应商 → 模型名 → base_url → path → key**。
- `custom` 可以填任何 OpenAI 兼容地址（自带 key 的中转站、OneAPI/NewAPI 网关、本地 Ollama 都行）。
- key 输入时不回显，存进 **`%LOCALAPPDATA%\haoce_ai\key_<供应商>.dat`**，用 Windows DPAPI 加密（只有当前账号能解开），**明文不进项目文件、不进 ai_config.json**。
- 配完会问要不要测一下，`python ai_task.py --test` 也能单独测（发一句话看通不通）。

### 用法

```
# 看课程里哪些书还差任务（只读）
python ai_task.py --books

# 看当前 LLM 配置（不会打印 key 明文）
python ai_task.py --show-config

# 测试接口通不通
python ai_task.py --test

# 只生成内容，不提交（默认行为）
python ai_task.py --book <书号> --kind report,reply --count 2

# 真提交
python ai_task.py --book <书号> --kind report,reply --count 2 --go

# 重建某本书的章节语料缓存
python ai_task.py --book <书号> --corpus
```

`--kind` 可选：`topic`（讨论帖）`reply`（回复）`excerpt`（摘抄）`report`（读书报告）`reading`（朗读），逗号分隔或 `all`。

链路：拉章节原文 → 每条内容喂 LLM（带原文片段做依据）→ 本地词数校验 → 不够长自动让它扩写 → 提交（默认 dry-run，`--go` 才真发）。

**字数口径**：门槛单位是**词数**。服务端存储的 `word_cnt` 按类型不同——tag 0/5/6 记非空白字符数、tag 3 记词数。脚本统一按词数校验（词数达标 → 字符数必然也达标）。

**API key 怎么给**（key 永远不写进本目录文件）：

1. **菜单选 9**（推荐）：key 用 Windows 加密存本机
2. 环境变量：`$env:ZHIPU_API_KEY="xxx"`（当前 PowerShell 会话有效）
3. 外部 key 文件：在 `ai_config.json` 里设 `"api_key_file": "D:\\keys\\xx.txt"`
4. 其它工具留下的 YAML 凭据文件：在 `ai_config.json` 里把 `credentials_file` 指向它，按 `refs.<NAME>` 取

查找顺序：环境变量 → 外部 key 文件 → 本机加密存储 → YAML 凭据 refs。

支持的供应商在 `ai_client.py` 的 `PROVIDERS`：deepseek / siliconflow / dashscope / moonshot / openai / zhipu / ollama（本地离线）。换供应商改 `ai_config.json` 的 `provider` 即可，不用改代码。

`thinking` 参数：智谱是推理模型，默认已关掉（`thinking: {"type":"disabled"}`），否则思维链会吃光 token 预算导致返回空内容。

## 五、cookie 失效怎么办

网页口：`$env:HC_OPENID` / `$env:HC_PSW` 后 `python web_login.py --fresh`。

手机取（免 root，需开发者选项里开 USB 调试，手机 Chrome 里登录好策）：

```
python usb_cookie.py --check   # 只看环境：adb 能不能认到手机
python usb_cookie.py           # 取 cookie 并写入 _uhao.txt
```

adb 不在 PATH 里时，用 `$env:HC_ADB` 指过去；默认还会找 MuMu / 蓝叠自带的 adb。

## 六、输出长什么样

所有面向人的输出都走 `pretty.py` 排版：表格对齐、中文任务名、人话时长（`11 小时 15 分` 而不是 `11h15m10s (40510s)`）、数字带千分位、达标打 `✔`、没达标打 `✘`、进度用 `█░` 条。

```
任务完成情况 · （书号 XXXXX）
────────────────────────────────────────────────────────────────
项目      已有  要求  状态  进度        字数门槛
────────  ────  ────  ────  ──────────  ────────
讨论帖           3     2     ✔  ██████████     25 词
讨论回复       15    10     ✔  ██████████     25 词
朗读           30    30     ✔  ██████████     50 词
读书报告        1     1     ✔  ██████████    250 词
摘抄           22    15     ✔  ██████████     25 词

全部达标 ✔
```

`pretty.py` 里可用的零件：`table()`（对齐表格）、`section()`（小节标题）、`fmt_dur()`（秒→人话）、`fmt_num()`（千分位）、`mark()`（✔/✘）、`bar()`（进度条）、`truncate()`（按显示宽度截断，中文算 2 格）、`pad()` / `dwidth()`。

## 七、已知约束

- 刷时长每 90±10 秒真睡一觉再上报，1:1 挂机，不能加速；单包增量上限 300 秒。
- 时长刷满不会自动把 `bookJoin.finish` 翻成完成——任务项（话题/回复/朗读/报告/摘抄）要另外做。
- 账号密码登录 2023-09 起已被平台下线，现在唯一可用的鉴权是注入 `_UHAO` cookie（`web_login.py` / `usb_cookie.py` 都是干这个）。
- 朗读提交要 AMR 音频；本机没装系统 ffmpeg 也行，`imageio_ffmpeg` 自带的够用，AI 做题会走 edge-tts → AMR-NB 自动合成。
- 「读书概要」（tag 4）和「章节练习题」不一定开放，`gates` 只列平台真的要求项。
- `score` 是平台自己算出的口径（`/book/me/cj`），比 `gates` 更权威：`gates` 只看数量达标，`score` 还含老师手改分与权重。
- 回复任务需要有同学发帖才有目标；有的书全班还没人发帖，AI 会提示并跳过。

## 八、来源与授权

- 本项目以 **Apache License 2.0** 发布，全文见 `LICENSE`。
- `haoce.py` 衍生自 [only52607/auto-haoce](https://github.com/only52607/auto-haoce)（Apache-2.0），
  已作大幅修改：cookie 注入鉴权、版本号与 UA 更新、不再落盘 cookie、阅读解析容错、新增若干接口。
  修改说明见 `NOTICE`。
- 其余文件（`tasks.py` / `ai_task.py` / `ai_client.py` / `pretty.py` / `secret_store.py` /
  `usb_cookie.py` / `web_login.py` / `menu.py` / `brush_time.py` 等）为本项目独立编写。
- 接口协议字段名与路径来自对公开 H5 客户端的观察，未复制第三方项目代码。
