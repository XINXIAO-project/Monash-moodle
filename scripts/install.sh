#!/bin/bash
# 双击 Install-Mac.command、Install-Linux.sh 和对应的 Uninstall 时运行。不需要管理员权限。
# Windows 用旁边的 install.ps1。macOS 自带的是 bash 3.2，别用新语法。
mode="${1:-install}"
cd "$(dirname "$0")/.." || exit 1
export PYTHONUTF8=1 UV_PYTHON_PREFERENCE=only-managed PATH="$PATH:$HOME/.local/bin"      # 系统里的 Python 可能没装窗口组件
unset PYTHONHOME PYTHONPATH      # 给电脑上别的 Python 设的，会让我们的打不开
if [ "$(uname)" = Darwin ]; then
  mac=1 again="双击一次" again_en="double-click this file again" language="$(defaults read -g AppleLanguages 2>/dev/null | sed -n 2p | tr -d ' "')"
else
  mac="" again="运行一次" again_en="run this file again" language="${LC_ALL:-${LC_MESSAGES:-$LANG}}"
fi
case "$language" in zh*) zh=1 ;; *) zh="" ;; esac

say_() { if [ -n "$zh" ]; then echo "$1"; else echo "$2"; fi; }
finish() {
  # 苹果的终端窗口做完也留着；Linux 上的会马上关掉，来不及看
  if [ -z "$mac" ] && [ -z "$WOBAN_NO_PAUSE" ]; then echo; say_ "按回车键关闭这个窗口" "Press Enter to close this window"; read -r _; fi
  exit "$1"
}
fail() { echo; say_ "$1" "$2"; finish 1; }
fetch() { if command -v curl >/dev/null; then curl -LsSf "$1"; else wget -qO- "$1"; fi; }
find_python() { if command -v uv >/dev/null; then python="$(uv tool dir)/woban/bin/python"; [ -x "$python" ] || python=""; fi; }

python=""
find_python
if [ "$mode" = uninstall ]; then
  [ -n "$python" ] || fail "这台电脑上没有装安伴。" "Anban is not installed on this computer."
  say_ "要把课件、登录和设置也一起删掉吗？删了找不回来。输入 y 删掉，直接按回车就留着。" "Delete your course files, sign-ins and settings too? This cannot be undone. Type y to delete them, or press Enter to keep them."
  read -r answer
  case "$answer" in y|Y|yes|是) data=delete ;; *) data=keep ;; esac
  say_ "正在卸载安伴" "Removing Anban"
  said="$("$python" -m woban uninstall --data "$data")"
  left=$?
  [ -z "$said" ] || { echo; echo "$said"; }
  [ "$left" = 0 ] || fail "没有卸完。照上面说的做，再$again。" "Not finished. Do what it says above, then $again_en."
  uv tool uninstall --quiet woban || fail "没有卸完，再$again。" "Not finished. Please $again_en."
  say_ "卸好了。" "Removed."
  finish 0
fi

[ -f pyproject.toml ] || fail "文件不全。请先把整个压缩包解压出来，再打开里面的 Install 文件。" "Some files are missing. Unzip the whole folder first, then open the Install file in it."
say_ "正在安装安伴，第一次要几分钟。装好后桌宠会出现在屏幕上。" "Installing Anban. The first time takes a few minutes. Your pet appears on the screen when it is done."
if ! command -v uv >/dev/null; then
  say_ "1/3 下载运行环境" "1/3 Downloading what it needs to run"
  fetch https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
  command -v uv >/dev/null || fail "下载没成功。检查一下网络，再$again。" "The download did not work. Check your connection, then $again_en."
fi
extras=""
if [ -n "$python" ]; then
  extras="$("$python" -c 'from woban import cli_manage, pet; pet.stop(); print(*cli_manage.installed_extras(), sep=chr(44))' | tail -1)"
  [ -n "$extras" ] && extras="[$extras]"
fi
put() (
  local package="$PWD" build
  # uv 会把路径里的 # 当成网址片段。先构建，安装时只传临时目录里的 wheel。
  if [[ "$PWD" == *'#'* ]]; then
    build="$(mktemp -d "${TMPDIR:-/tmp}/woban.XXXXXXXX")" || exit 1
    trap 'rm -f "$build"/woban-*.whl "$build/.gitignore"; rmdir "$build"' EXIT
    uv build --quiet --wheel --out-dir "$build" "$PWD" || exit 1
    set -- "$build"/woban-*.whl
    [ "$#" = 1 ] && [ -f "$1" ] || exit 1
    package="$1"
  fi
  uv tool install --quiet --force --reinstall --python 3.13 "$package$extras"
)
say_ "2/3 安装程序" "2/3 Installing the program"
put || fail "没装上。检查一下网络，再$again；还不行就把这个窗口截图发给帮你的人。" "Not installed. Check your connection and $again_en. If it still fails, send a picture of this window to whoever helps you."
find_python
if [ -z "$mac" ]; then
  # 2026 年 12 月以前给 Linux 的 Python，窗口里的中文显示不好，换成新的
  fonts="$("$python" -c 'import tkinter; print(tkinter.Tk().tk.call("tk::pkgconfig", "get", "fontsystem"))' 2>/dev/null)"
  if [ "$fonts" = x11 ]; then
    uv self update --quiet >/dev/null 2>&1
    uv python install --quiet --reinstall 3.13 >/dev/null 2>&1 && put
  fi
fi
say_ "3/3 放好图标" "3/3 Adding the icon"
"$python" -m woban.shortcut || fail "装好了，但桌宠没出来。把这个窗口截图发给帮你的人。" "Installed, but the pet could not start. Send a picture of this window to whoever helps you."
echo
if [ -n "$mac" ]; then
  say_ "装好了。桌宠在屏幕右下角，跟着它打开的窗口走就行。以后从你的个人文件夹里“应用程序”中的“安伴”打开它。" "Done. Your pet is at the bottom right of your screen. Follow the window it opens. From now on, open Anban from Applications in your home folder."
else
  say_ "装好了。桌宠在屏幕右下角，跟着它打开的窗口走就行。以后从应用列表里的“安伴”打开它。" "Done. Your pet is at the bottom right of your screen. Follow the window it opens. From now on, open Anban from your list of apps."
fi
finish 0
