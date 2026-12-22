# haoce-cli

好策阅读平台的本机命令行工具：刷阅读时长 + 做题（讨论 / 回复 / 摘抄 / 朗读 / 读书报告）。

> **来源**：本项目 17 个文件中，`haoce.py` 衍生自 [only52607/auto-haoce](https://github.com/only52607/auto-haoce)（Apache-2.0），
> 其余 16 个文件为本仓库原创。逐文件归属见下表，合规依据见「开源证明」。

## 文件来源归属

逐个文件说明它从哪来，不藏着。

| 文件 | 来源 | 授权 | 说明 |
|---|---|---|---|
| `haoce.py` | [only52607/auto-haoce](https://github.com/only52607/auto-haoce) | Apache-2.0 | **衍生作品**。按 difflib 逐行比对：675 行实质代码中 513 行（76.0%）与上游逐字未变，新增/改写 162 行（24.0%），新增 10 个函数 |
| `tasks.py` | 本仓库原创 | Apache-2.0 | 做题 CLI，与上游零重合 |
| `ai_task.py` | 本仓库原创 | Apache-2.0 | AI 生成内容并提交 |
| `ai_client.py` | 本仓库原创 | Apache-2.0 | OpenAI 兼容 LLM 客户端 |
| `brush_time.py` | 本仓库原创 | Apache-2.0 | 刷阅读时长 |
| `menu.py` | 本仓库原创 | Apache-2.0 | 交互菜单 |
| `pretty.py` | 本仓库原创 | Apache-2.0 | 中文表格输出层 |
| `secret_store.py` | 本仓库原创 | Apache-2.0 | Windows DPAPI 密钥存储 |
| `web_login.py` | 本仓库原创 | Apache-2.0 | 网页端登录（已被平台下线） |
| `usb_cookie.py` | 本仓库原创 | Apache-2.0 | 手机 USB 调试取 cookie |
| `启动.bat` | 本仓库原创 | Apache-2.0 | Windows 双击入口 |
| `requirements.txt` | 本仓库原创 | — | 依赖清单 |
| `ai_config.example.json` | 本仓库原创 | — | AI 配置模板 |
| `LICENSE` | Apache License 2.0 原文 | Apache-2.0 | 与上游一致，逐字节相同 |
| `NOTICE` | 本仓库原创 | — | Apache-2.0 §4(d) 要求的修改声明 |
| `README.md` | 本仓库原创 | — | 本文件 |
| `.gitignore` | 本仓库原创 | — | 挡住登录态与运行时产物 |

**上游仓库的边界**：`only52607/auto-haoce` 是 FastAPI + Vue + Docker 的 Web 服务，只做到「自动阅读」，
代码里没有任何做题接口（无 `add_topic` / `add_comment` / `upload_reading`）。
本项目的**全部做题能力**与**全部 CLI 形态**为独立实现，README 与代码均未复制上游。

**未使用的项目**：[Jellyu/haoce-tool](https://github.com/Jellyu/haoce-tool) 无 LICENSE（保留所有权利），
本项目未复制其任何源代码；接口路径与字段名来自对公开 H5 客户端的观察。

## 开源证明

1. `LICENSE` — Apache License 2.0 全文，11324 字节，SHA256 与上游 `auto-haoce/LICENSE` 完全一致。
2. `NOTICE` — 依 Apache-2.0 §4(d)，列明衍生文件、上游版权人、5 项具体修改内容（含新增的 10 个函数名）。
3. `haoce.py` 顶部与 `README.md` 的来源表 — 双重标注衍生关系。
4. 本仓库 git 历史完整可查，首次提交即包含以上全部文件。

## 风险

**这个工具会自动操作学校的教学平台，请先读懂以下风险再用。**

- **违反平台用户协议**。自动化刷时长、批量提交内容明确属于协议禁止行为，平台有权判定成绩无效。
- **可能导致账号被封禁**。平台可识别异常阅读节奏（非人类翻页间隔、24 小时不间断）、异常提交频率、同一 cookie 多端并发。
- **可能引发学校纪律处分**。学习成绩造假在多数高校的学生手册里属于学术不端，最重可至记过。
- **`_uhao.txt` 等同于你的账号密码**。它是明文的登录态，有效期长，谁拿到谁就能以你的身份操作。本仓库已在 `.gitignore` 里挡住它，但**你自己不要提交、不要外发、不要放进网盘**。
- **AI 生成的内容可能被识别**。生成文本的用词、句式、逻辑密度与真人写作有统计差异，教师人工复核或平台引入检测都可能发现。
- **本工具不做任何规避检测的处理**。没有随机化行为伪装、没有反检测、没有请求指纹伪造。
- **作者不承担任何后果**。使用即表示你已理解上述风险并自行负责；因使用本工具导致的成绩作废、账号封禁、纪律处分，与本仓库作者无关。
- **不要用于他人的账号**。这是给本人自用的工具，替他人操作涉及更严重的合规问题。

## 文件树

```
haoce-cli/
├── 启动.bat                 双击入口
├── menu.py                  交互菜单
├── web_login.py             网页端登录（平台已下线，保留备用）
├── usb_cookie.py            手机 USB 调试取 cookie
├── brush_time.py            刷阅读时长
├── haoce.py                 接口 SDK（衍生自 auto-haoce）
├── tasks.py                 做题命令行
├── ai_task.py               AI 做题主脚本
├── ai_client.py             LLM 客户端
├── pretty.py                中文表格输出
├── secret_store.py          API key 本机加密存储
├── ai_config.example.json   AI 配置模板（复制成 ai_config.json 再改）
├── requirements.txt         依赖清单
├── README.md
├── LICENSE                  Apache-2.0
└── NOTICE                   修改声明
```

运行时自动生成（**均已加入 `.gitignore`，不会进仓库**）：

```
_uhao.txt              登录态（明文 cookie，最敏感）
ai_config.json         AI 配置（含个人路径）
brush_latest.log       刷时长日志
cache/                 章节语料缓存
out/                   生成内容与提交结果
__pycache__/           Python 字节码
```

## 使用

双击 `启动.bat` 就知道怎么用了。

`ai_config.json` 默认接 Magpie 本地网关（`http://127.0.0.1:3425/v1`），复用 DSH 凭据里的
`MAGPIE_GATEWAY_KEY`，不用自己填 key。默认路由组是「每日更新」`group/group-4`；菜单 4 里
可临时切到「达利特」`group/group`，菜单 8 也能永久改。Magpie 需要先启动托盘程序。
菜单 4「AI 做题」会先检查接口，再问提交方式：回车或选 1 = 生成并真提交，选 2 = 只生成不提交（演练）。
命令行 `ai_task.py` 仍保持 dry-run 默认，必须显式加 `--go` 才会写平台；`--route daily|dalit`
可切换路由组。
