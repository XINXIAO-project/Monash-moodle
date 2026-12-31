# TODO / 待办总览

What is done and what is left, in one place. Details of each release are in [CHANGELOG.md](CHANGELOG.md), the design choices in [docs/adr](docs/adr/README.md). Problems that users report go to [Issues](https://github.com/XINXIAO-project/Monash-moodle/issues).

做完了什么、还差什么，都在这一页。每一版的细节看 [CHANGELOG.md](CHANGELOG.md)，为什么这样设计看 [docs/adr](docs/adr/README.md)，用户报的问题在 [Issues](https://github.com/XINXIAO-project/Monash-moodle/issues)。

## Once people have 1.0.6 / 大家更新到 1.0.6 以后

- [ ] Rename the Google app from 窝伴 Woban to 安伴 Anban in the Google Cloud console, then change the sentence about its name in [PRIVACY.md](PRIVACY.md). Not at once: 1.0.0 tells people to stop at any other name ([0015](docs/adr/0015-anban.md)) / 到 Google Cloud 后台把应用名从“窝伴 Woban”改成“安伴 Anban”，再改 [PRIVACY.md](PRIVACY.md) 里说到这个名字的那一句。不能马上改：还在用 1.0.0 的人会看到“写的是别的名字就不要继续”

## Done in 1.0.6 / 1.0.6 已完成

- [x] A new name: Anban ([0015](docs/adr/0015-anban.md)). Old icons and the start-up entry change their name by themselves / 改名叫安伴，原来的图标和开机启动项自己换名字
- [x] The icon follows the chosen character / 换了形象，桌面、开始菜单这些地方的图标跟着换，以前一直是袋熊
- [x] Small icons show the whole animal / 小图标画的是完整的一只，以前会切掉耳朵、帽子和脚

## Fixed in 1.0.5 / 1.0.5 已修复

- [x] Start Chrome through a symbolic link on macOS / 在 macOS 上通过软链接指定 Chrome 时，登录窗口不再启动后就退出
- [x] Release browser pipes and reap failed launches / 登录窗口启动失败后关闭通信管道并回收浏览器进程，重复清理不会误关其他窗口的管道

## Fixed in 1.0.4 / 1.0.4 已修复

- [x] Keep me signed in is ticked before the sign-in page is sent / “保持登录”赶在登录页交出去之前勾好。以前多半没勾上，学校不会记住这台电脑，每次都要 Okta Verify。在学校的登录页上核对过，见 `tests/test_site_window.py`
- [x] New OnTrack and attendance sign-ins in the background before the old ones end / OnTrack 和考勤的登录到期之前，在后台先换好新的
- [x] No request to sign in to attendance while there are no classes / 放假没有课的时候，不再为考勤请你重新登录
- [x] The reminder that the Moodle sign-in has expired also comes after the pet was closed and opened / 桌宠关掉再打开以后，Moodle 登录过期了照样会提醒

## Fixed in 1.0.3 / 1.0.3 已修复

- [x] Recheck profile paths and active sessions before cleanup / 账号管理识别 Windows 目录联接，确认后复查会话，卸载等待期间复查新账号和新窗口
- [x] Release the macOS menu callback, clean up failed icons and restore window state after drawing errors / 修复 macOS 菜单回调、图标和窗口裁剪的异常清理。跨平台回归见 `tests/test_mac_lifecycle.py`，原生桌面检查见 `tests/test_tray_mac.py`。

## Fixed in 1.0.2 / 1.0.2 已修复

- [x] Empty mypy baseline and checks for functions without annotations / 清零 mypy 错误基线，检查未标注类型的函数体
- [x] Concurrent sync status and progress log handling / 修复重复同步时误报成功、首次同步报错和进度日志被覆盖的问题
- [x] Invalid Gmail page counts, malformed attendance cookie lifetimes and database cleanup after web note sync errors / 修复邮件同步页数无效、考勤 Cookie 有效期异常和讲义同步失败后未释放数据库连接的问题

## Fixed in 1.0.1 / 1.0.1 已修复

- [x] Ed sync when disabled, skipped posts and missing nested replies / 关闭 Ed 后仍同步、动态漏帖和多层回复缺失
- [x] Local To do results during a Moodle course listing outage, Python 3.10 UTC dates and calendar export failures / 课程列表加载失败时保留本地待办，修复 Python 3.10 的 UTC 时间解析，日历导出失败时保留旧文件
- [x] Windows shortcut startup, menu cleanup and data folders containing `#` / 修复 Windows 快捷方式启动失败、桌宠菜单未释放及含 `#` 的数据路径读取失败
- [x] Recovery from invalid time zones and fractional settings / 时区写错后能用命令行修正，保留小数时区与下载限制

## Done in 1.0.0 / 1.0.0 已完成

- [x] The pet: reminders, a card with four numbers, the hidden-icons area, one-click updates ([0007](docs/adr/0007-desktop-pet.md), [0008](docs/adr/0008-the-pet-is-the-app.md), [0010](docs/adr/0010-one-click-updates.md)) / 桌宠：提醒、小卡片、最小化图标、一键更新
- [x] Everything by mouse, from installing to uninstalling, on Windows, macOS and Linux / 从安装到卸载全程用鼠标
- [x] To do, files, search, marks, and links to the original sites / 待办、课件、搜索、成绩，点开就是原网站
- [x] University mail, OnTrack and attendance, off until connected ([0011](docs/adr/0011-mail-ontrack-and-attendance-in-the-window.md)) / 学校邮箱、OnTrack、考勤，连接了才有
- [x] Moodle and Ed read-only, preview and confirmation for the rest ([security](docs/security.md)) / Moodle 和 Ed 只读，其他操作先预览再确认
- [x] AI apps through a local MCP server, and the `monash` command / 接 AI 软件，也有命令行

## Not tried for real yet / 还没有真正试过的

- [ ] Daily use on a real Mac, on Linux with GNOME and KDE, and on a Windows laptop with an ARM (Snapdragon) chip. So far only the `desktop` workflow has tried them / 找人在真的 Mac、Linux 和骁龙（ARM）芯片的 Windows 电脑上天天用一段时间
- [ ] Signing in to a real OnTrack account from the window / 用真的 OnTrack 账号在窗口里登录一次
- [ ] Whether the university leaves out Okta Verify once it remembers the computer. This shows at the second sign-in with 1.0.4 / 学校记住这台电脑以后，登录还要不要 Okta Verify，用 1.0.4 第二次登录时才看得到
- [ ] Whether a new icon shows at once on a real Mac, on Linux and on the Windows taskbar. On the Windows desktop it does / 换了形象以后，Mac、Linux 和 Windows 任务栏上的图标是不是马上就变。Windows 桌面上的试过，会变
- [ ] Whether old icons get the new name on a real Mac and on Linux. On Windows they do / Mac 和 Linux 上，原来的图标是不是会自己改名。Windows 上试过，会改
- [ ] Checking in to a real class from the window, by a student who is there / 真的上课时在窗口里签到一次
- [ ] Installing on Windows 11 with Smart App Control switched on / 在开着“智能应用控制”的 Windows 11 上安装

## For later / 以后再做

- [ ] Google's review of the mail connection. Until then 100 people in total can connect their mail, and Google warns them first. It asks for a website on a domain of our own and a video ([0011](docs/adr/0011-mail-ontrack-and-attendance-in-the-window.md)) / 让 Google 审核邮箱连接。没审核以前总共只有 100 个人能连，而且会先看到 Google 的警告；审核要有自己的网站域名和一段视频
- [ ] Signed installers, so that Windows and macOS stop warning about them. They cost money every year / 给安装文件买签名，Windows 和苹果电脑就不会再拦，每年要花钱

## Out of scope / 不做的

- Handing in assignments, attempting quizzes or posting on Ed ([0002](docs/adr/0002-read-only-public-package.md)) / 替你交作业、做测验、发帖
- A shared server that holds other students' sign-ins ([privacy policy](PRIVACY.md)) / 替别人保管登录信息的公共服务器
- Turning recordings into text from the window. It stays on the command line because of its size / 在窗口里把录播转成文字，体积太大，只留在命令行
