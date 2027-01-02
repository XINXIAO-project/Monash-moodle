# 安伴 Anban

[English](README.md) · **中文**

一只桌宠，住在你的桌面上，替你盯着 Monash 的 Moodle 和 Ed：有什么要交、课件在哪、谁回复了你的帖子。安装和使用都只用鼠标，课件和帖子只存在你自己的电脑上。

<table>
<tr>
<td width="38%" valign="top"><img src="docs/screenshots/pet.png" alt="桌面上戴学士帽的像素袋熊，上方的卡片列出接下来 7 天要交的东西，底部有待办、课件、搜索、Ed、成绩、设置六个按钮"></td>
<td width="62%" valign="top"><img src="docs/screenshots/desk-todo.png" alt="待办页：一排日期，有几件事就有几条色条，下面按天列出要交的，右边是帖子回复、公告和最近的课件"></td>
</tr>
</table>

<sub>图里的课程数据是编的。安伴，就是让人安心的陪伴。1.0.5 和更早的版本叫窝伴（Woban）。</sub>

## 安装

电脑上要有 Chrome、Edge 或 Brave。不需要管理员权限。

1. **下载** [Anban.zip](https://github.com/XINXIAO-project/Monash-moodle/releases/latest/download/Anban.zip)，把整个压缩包解压出来（右键，全部解压缩）。
2. **双击安装。** 在解压出来的文件夹里，Windows 双击 `Install-Windows`，苹果电脑双击 `Install-Mac`；Linux 右键 `Install-Linux`，选“作为程序运行”。第一次要几分钟，装好后桌宠会出现在屏幕右下角。
3. **跟着它走。** 先给它起个名字，再登录 Moodle、连接 Ed、确认你的课、同步一次。

<img src="docs/screenshots/desk-setup.png" alt="第一次打开的引导：上面给它起名字，下面是登录 Moodle、连接 Ed、确认你的课、第一次同步四步">

> Windows 弹出“已保护你的电脑”时，点“更多信息”，再点“仍要运行”。苹果电脑不让打开时，到“系统设置 → 隐私与安全性”最下面点“仍要打开”；问“终端”能不能访问“下载”文件夹时，选允许。目前只有 Windows 上有人日常在用。苹果电脑和 Linux 上的安装、使用和更新由自动检查走过一遍，遇到问题请告诉我们。

登录 Moodle 时会打开一个单独的窗口，在里面像平时一样登录 Monash（Okta 和 MFA）。你的密码不会被看到，也不会被保存。“保持登录”（Keep me signed in）已经替你勾好，公用的电脑上请取消。登录这一次，OnTrack 和考勤也能用；学校还记得这次登录的时候，安伴会自己登回去。

## 怎么用

点一下桌宠，就能看到接下来 7 天要交的东西；卡片底下的按钮打开对应的页面。以后双击桌面上的“安伴”图标也能打开。

| 想做什么 | 点哪里 |
| --- | --- |
| 看这周要交什么、有没有可能漏交的 | **待办** |
| 找课件 | **课件**，一门课一个文件夹，里面是作业和每一周的文件夹。同一份作业、同一节课的文件也收在一个文件夹里 |
| 想起一个知识点，找它在哪讲的 | **搜索**，直接翻到 PDF 的那一页，Ed 帖子也一起搜 |
| 看谁回复了我、有什么公告和新课件 | 点卡片上的**新回复**、**新公告**或**新文件**，每一条都能点开。数字只算上次看过以后新来的；变成 0 也能点，看的是看过的那些。第一次同步下来的课件不算 |
| 看成绩 | **成绩**，先列出每门课的分数，点**查看详情**到 Moodle 上看评语。学期的最终成绩在学校的网站公布，点**查看最终成绩**直接过去 |
| 去 Ed 讨论区 | **Ed**，在浏览器里打开 |
| 看未读邮件、OnTrack 任务、哪节课没签到 | 先连接一次，见[下面](#学校邮箱ontrack-和考勤) |
| 马上拿到最新的课件 | 右键桌宠，**同步课件**（平时每小时自动同步一次） |
| 换位置、调大小、今天别打扰 | 拖动它，或者右键 |
| 换个形象，挑它会做的动作 | 右键它，**形象和动作**，见[下面](#形象和动作) |
| 嫌它挡着 | 卡片右上角的 **–**，最小化成一个图标：Windows 在右下角的隐藏栏，苹果电脑在屏幕顶上的菜单栏，Linux 在面板上。点图标就回来 |
| 关掉它 | 右键它或者那个图标，**退出** |

<img src="docs/screenshots/desk-search.png" alt="搜索结果：文件名、课件正文和 Ed 帖子里的结果，课件标着第几页">

它只读取，**不能**交作业、做测验或在 Ed 上发帖，这些要自己去网页上操作。唯一能替你做的是考勤签到，而且要你核对以后自己点确认。带 ↗ 的按钮和链接会打开原来的网站：Moodle、OnTrack 和考勤开在安伴自己的窗口里，已经登录好；别的网站开在你平时的浏览器里，第一次可能要登录一次。

### 它什么时候会说话

- **作业还在草稿里**：文件传到 Moodle 了，但没点 **Submit assignment**（提交）。发现草稿就说一声，离截止 3 天起越来越勤，过了截止还会催一周。点**去提交**就到那个作业
- 还剩 3 天、1 天、3 小时要交的东西，以及可能漏交的
- 截止时间改了
- 你发的或关注的帖子有新回复
- Moodle 登录过期，点一下就能重新登录
- 连接以后：今天上过的课还没签到、OnTrack 上有任务要重交、导师有新留言
- 安伴有新版本

除了草稿，每件事只说一次。说的时候电脑前要是没有人，等你回来再说一遍（Windows 和 Mac）。电脑开着、桌宠也开着的时候它才能提醒。夜里只提醒 3 小时内截止的和刚过截止的草稿，Windows 上有软件全屏时它会自己躲起来。最小化的时候，提醒会变成 Windows 的通知。

### 形象和动作

右键它，点**形象和动作**。可以选袋熊、考拉、小企鹅、凤头鹦鹉、袋鼠、针鼹或者橘猫，点一个，桌面上的马上跟着换，图标也一起换。

它会 17 个动作，分成学习、运动、音乐、吃喝、玩耍、休息、打招呼和走动八组。点一个就做给你看，不喜欢的那一组可以关掉。平时它隔一两分钟自己做一个，有东西 24 小时内要交时只陪你学习。夜里它睡觉，你说了今天别打扰，它也安静待着。

<img src="docs/screenshots/desk-pet.png" alt="形象和动作页：上面一排是七个形象，下面分组列着每个动作，每组右边有一个开关">

### 设置

点卡片上的**设置**，可以改它的名字和形象、改语言和校区时间、换要跟踪的课、调整自动同步和文件大小上限。建议把那里的**开机时出现**打开，不用每次自己去点它，提醒也不会漏。

### 学校邮箱、OnTrack 和考勤

默认都不开。在**设置**的“更多功能”里点**连接**就行，用不上的不用管。

| | 有什么用 |
| --- | --- |
| **学校邮箱** | 读收件箱里最新的 5 封，告诉你每封讲什么、要你做什么、哪天之前。只能读，邮件不存到电脑上，点开去 Gmail |
| **OnTrack** | 部分 IT 课用这个网站交任务、看导师反馈。快到期的、要重交的、有新留言的会出现在待办里，点开去 OnTrack |
| **考勤** | 只支持马来西亚校区。列出还没签到的课，可以帮你在 Moodle、Ed 和最新的邮件里找签到码。填上老师给的签到码，勾上“我去上了这节课”，核对以后点确认 |

<img src="docs/screenshots/desk-ontrack.png" alt="OnTrack 页：要处理的任务在最前面，下面每门课一个文件夹">

连接邮箱时，Google 会说“尚未验证此应用”。因为安伴还没有经过 Google 的审核。应用名应该是**安伴 Anban**，或者它以前的名字**窝伴 Woban**；写的是别的名字就不要继续。审核通过以前，Google 一共只让 100 个人连接邮箱；轮不到的话，别的功能照样能用。你的邮件直接从 Google 读，不存到电脑上。愿意继续就点**高级**（Advanced），再点最下面的**转至 …（不安全）**。在 AI 软件里也接了安伴的话，那边也能读到这里连接的内容。不想用了，点**管理**，再点**断开连接**，这台电脑上的登录和内容就会删掉。

## 接进 AI

在**设置**的“接到 AI 软件”里点**接上**，之后就能在 Claude、Codex、Cursor 等软件里用平常的话问。接 Claude 之前要先完全退出它，接好再打开。

| 想知道什么 | 这样问 |
| --- | --- |
| 这周要做什么 | 这周我有什么要交的？ |
| 知识点在哪讲的 | 哪一周讲了 monad？在讲义第几页？ |
| 有没有人问过 | FIT2102 有没有人问过 A1 能不能用 lodash？ |
| 用测验题复习 | 用 FIT2109 第 3 周的测验题帮我复习 |
| 成绩和评语 | 我 FIT2109 现在成绩多少？ |

## 数据和安全

- **存在哪：** 课件、帖子、登录状态都在你电脑的一个文件夹里，**设置**里点**打开**就能看到课件。
- **谁能看到：** 项目维护者收不到任何数据。你在 AI 里提问时，查到的内容会发给那个 AI 软件，按它自己的隐私政策处理。
- **只读：** 对 Moodle 和 Ed 只读取，不提交也不修改。
- **登录状态要保管好：** 数据文件夹里的 `secrets` 相当于你的登录凭据，不要发给别人，也不要放进网盘。

详细说明见[隐私政策](PRIVACY.md)和[安全设计](docs/security.md)。发现安全问题请看 [SECURITY.md](SECURITY.md)。

## 遇到问题

先点**设置**最下面的**检查**，它会逐项看一遍，能修的旁边就有按钮。

| 情况 | 怎么办 |
| --- | --- |
| Mac 上登录窗口一打开就关闭 | 先更新安伴。如果手动设置过浏览器路径，检查它是否指向应用包里的可执行文件，例如 `Google Chrome.app/Contents/MacOS/Google Chrome`。指向这个文件的软链接也可以用 |
| Moodle 登录过期 | 点桌宠，再点**登录 Moodle** |
| 又要过 Okta Verify | 学校的登录过几个小时就会结束，比如隔了一晚上。在安伴的登录窗口里登录一次，Moodle、OnTrack 和考勤就都能用，那里的“保持登录”不要取消。平时的浏览器里要另外登录，所以让学校网页开在**安伴的窗口**里（在**设置**里选） |
| Ed 令牌失效，或想换一个 | **设置**里点**换令牌** |
| 桌宠不见了 | 双击桌面上的“安伴”。在**设置**里打开**开机时出现**，以后电脑一开它就在 |
| “智能应用控制”拦下了安装文件，没有“仍要运行”可点 | 有些新的 Windows 11 电脑会拦下从网上下载的这类文件。右键下载的 `Anban.zip`，选“属性”，勾上“解除锁定”，再重新解压一次。我们手边没有这样的电脑可以试，还是不行请告诉我们 |
| 双击安装后说程序正在用 | 完全退出 Claude 等连着它的软件（Windows 在右下角托盘图标上右键退出），再双击一次 |
| 搜不到某个文件 | 先同步一次。扫描版 PDF 和超过 30 MB 的文件（压缩包除外）不能搜内容；只写在 Moodle 或 Ed 网页上的文字不会存下来，要去网页上找；超过大小上限的文件不会下载，可以在**设置**里调高 |

还是不行，到 [Issues](https://github.com/XINXIAO-project/Monash-moodle/issues) 里说明情况。检查页面底下的**生成详细报告**可以整段复制，里面的登录凭据会自动遮掉，但贴之前还是自己看一遍。

## 更新和卸载

有新版本时桌宠会告诉你。在卡片、**设置**或者图标的菜单里点**更新**，一两分钟装好，它会自己重新打开。数据、登录、桌宠的名字和形象都会保留；万一没装成，原来的版本照常能用。想马上看有没有新的，点**设置**里的**检查更新**。

新版本来自这个项目的 [Releases](https://github.com/XINXIAO-project/Monash-moodle/releases) 页。也可以自己更新：重新下载 [Anban.zip](https://github.com/XINXIAO-project/Monash-moodle/releases/latest/download/Anban.zip)，解压后打开里面对应你的系统的 `Install` 文件。

卸载：打开下载的那个文件夹里的 `Uninstall-Windows`、`Uninstall-Mac` 或 `Uninstall-Linux`（文件夹删掉了就再下载一次），它会先问要不要连课件和登录一起删掉。安装时用的小程序 uv 会留着，别的软件可能也在用。

## 命令行

不用命令也能完成上面所有的事。喜欢用终端，或者需要下面这些功能时，安装后可以用 `monash` 命令：

| 命令 | 作用 |
| --- | --- |
| `monash todo` | 待办 |
| `monash grep "monad"` | 搜课件和帖子的内容 |
| `monash ed new`、`monash ed search FIT2102 lodash` | Ed 上的新帖、搜帖子 |
| `monash sync`、`monash status` | 同步、看登录和同步状态 |
| `monash skipped` | 哪些文件太大没下载；`monash skipped --get 1` 补下第 1 个 |
| `monash export FIT2102` | 把整门课的资料打包成一个 zip；想要文件夹就加 `--dir` |
| `monash semester` | 本周视图；加 `--ics 文件名.ics` 导出日历 |
| `monash config` | 全部设置，比如 `monash config skip_types images,audio` 不下载图片和音频 |
| `monash move D:\Anban` | 把所有数据搬到别的盘（先关掉桌宠和 AI 软件） |
| `monash keepalive install` | 桌宠没开时也保持 Moodle 登录 |
| `monash connect codex` | 接进 AI 软件：`codex`、`cursor`、`vscode`、`windsurf`、`gemini`、`hermes` |
| `monash doctor` | 体检 |
| `monash help` | 全部能做的事和示例问法 |

`monash ed new FIT2102` 会记住这门课的阅读进度，再运行一次就能接着看。全部课程的列表单独记录进度。加 `--peek` 只预览，加 `--since 7d` 回看最近一周，两种方式都不会改变进度。

AI 软件通过 MCP 共用另一份阅读进度。`list_ed_updates` 每页最多列出 100 个新帖和 100 个有新回复的旧帖。预览太长时，`omitted_replies` 表示这一帖省略的回复数。将帖子的 `ref` 传给 `read_ed_thread` 就能继续读。

不用 Ed 时，运行 `monash config use_ed false` 可以停用 Ed 同步和账号检查。待办刷新后会隐藏 Ed 的内容。令牌和已下载的文件会留在电脑上，运行 `monash config use_ed true` 可恢复使用。

直接用命令安装，需要 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和 [git](https://git-scm.com/downloads)：

```bash
uv tool install "woban @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash setup
```

之后用 `monash update` 更新。卸载：

```bash
monash uninstall
uv tool uninstall woban
```

> **别装错来源。** 只从这个仓库安装。我们没有在 PyPI 或别的地方发布安伴。

### 同一个课号在 Ed 上有好几门课

有的课在 Ed 上两个校区各开一门，或者把课件单独放一门（比如 “FIT2109 - Textbook”）。只写课号时会全部查，想只看其中一门就加上校区或写课程编号：

```bash
monash ed threads "FIT2109 Malaysia"
```

课程编号用 `monash ed courses` 查。两门课里有相同编号的帖子时，列表里会写成 `50026#42` 这种带课程编号的形式，照着写就能打开对的那篇。

### 可选功能

默认都不开，用得上再装。

**邮箱和考勤的更多功能：** 桌宠只读邮件。想让 AI 帮你起草、发送邮件或改标签，直接在 AI 里说“帮我接上学校邮箱”。发邮件、改标签、签到这类操作，每次都会先给你看预览，你确认后才执行。手动安装和常见问题见 [Gmail 和考勤设置](docs/google-and-attendance-setup.md)。

**在终端里用 OnTrack：** 看任务书、留言等。

```bash
monash ontrack login
monash ontrack sync
```

**课程里的 Google 文档：** 授权后，课程链接到的 Google Docs、Slides 和 Sheets 会一起同步下来，只读。

```bash
uv tool install --reinstall "woban[gmail] @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash google login
```

**录播字幕：** 把录播转成带时间戳的文字，就能搜到老师在第几分钟讲了什么。转写在本机完成，组件约 1 GB。

```bash
uv tool install --reinstall "woban[media] @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash media
```

同时想要几个组件就写在一起，比如 `[gmail,attendance,media]`。

**在手机或网页上用：** 可以在自己的服务器上架设远程连接，只给你一个人用，需要自己的域名和 HTTPS，见[远程连接](docs/panels-library-remote.md#optional-single-user-remote-mcp)。

## 开发

```bash
uv sync
uv run pytest -q
uv run --with mypy==2.4.1 python scripts/mypy_ratchet.py
uvx ruff@0.6.9 check src tests
```

测试不联网，用的都是编的数据。自己试的时候把 `WOBAN_HOME` 指到一个空文件夹，免得动到真实数据。规则见 [AGENTS.md](AGENTS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)，代码结构见 [ARCHITECTURE.md](docs/ARCHITECTURE.md)，每一版改了什么见 [CHANGELOG.md](CHANGELOG.md)。

`tests/test_mac_lifecycle.py` 用模拟的系统调用在各平台检查 macOS 资源清理。`tests/test_tray_mac.py` 需要 Mac 桌面来验证真实的菜单栏和窗口。能找到 `plutil` 时会检查启动配置。账号目录测试在 Windows 上使用真实的目录联接，在 POSIX 系统上使用符号链接。测试也会检查登录窗口仍在使用或确认期间会话列表变化时，清理是否会停止。

## 许可

以 [MIT 许可](LICENSE)发布，代码的版权声明都在这个文件里。

这是学生做的独立项目，与 Monash University、Ed、OnTrack 和 Anthropic 都没有关联。
