# TODO / 待办总览

What is done and what is left, in one place. Details of each release are in [CHANGELOG.md](CHANGELOG.md), the design choices in [docs/adr](docs/adr/README.md). Problems that users report go to [Issues](https://github.com/XINXIAO-project/Monash-moodle/issues).

做完了什么、还差什么，都在这一页。每一版的细节看 [CHANGELOG.md](CHANGELOG.md)，为什么这样设计看 [docs/adr](docs/adr/README.md)，用户报的问题在 [Issues](https://github.com/XINXIAO-project/Monash-moodle/issues)。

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
- [ ] Checking in to a real class from the window, by a student who is there / 真的上课时在窗口里签到一次
- [ ] Installing on Windows 11 with Smart App Control switched on / 在开着“智能应用控制”的 Windows 11 上安装

## For later / 以后再做

- [ ] Google's review of the mail connection. Until then 100 people in total can connect their mail, and Google warns them first. It asks for a website on a domain of our own and a video ([0011](docs/adr/0011-mail-ontrack-and-attendance-in-the-window.md)) / 让 Google 审核邮箱连接。没审核以前总共只有 100 个人能连，而且会先看到 Google 的警告；审核要有自己的网站域名和一段视频
- [ ] Signed installers, so that Windows and macOS stop warning about them. They cost money every year / 给安装文件买签名，Windows 和苹果电脑就不会再拦，每年要花钱

## Out of scope / 不做的

- Handing in assignments, attempting quizzes or posting on Ed ([0002](docs/adr/0002-read-only-public-package.md)) / 替你交作业、做测验、发帖
- A shared server that holds other students' sign-ins ([privacy policy](PRIVACY.md)) / 替别人保管登录信息的公共服务器
- Turning recordings into text from the window. It stays on the command line because of its size / 在窗口里把录播转成文字，体积太大，只留在命令行
