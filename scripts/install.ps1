# 双击 Install-Windows.cmd 时运行：装好程序，放桌面图标，请桌宠出来。不需要管理员权限。
# 带 BOM 的 UTF-8：Windows 自带的 PowerShell 5.1 靠它认出中文。
param([ValidateSet('install', 'uninstall')][string]$Mode = 'install')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$env:PYTHONUTF8 = '1'
$env:PYTHONHOME = $env:PYTHONPATH = $null      # 给电脑上别的 Python 设的，会让我们的打不开
$env:UV_PYTHON_PREFERENCE = 'only-managed'      # 系统里的 Python 可能没装窗口组件
# ARM 芯片（骁龙）的电脑也用 x64 的 Python，Windows 11 直接就能运行：有的组件没有 ARM 版
$arm = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE -eq 'ARM64'
$version = if ($arm) { 'cpython-3.13-windows-x86_64-none' } else { '3.13' }
# 界面语言直接问系统：Get-UICulture 会跟着控制台的编码变。学校、公司管着的电脑可能不让这样问，那就用它
$chinese = (Get-UICulture).Name -like 'zh*'
try { $chinese = ((Add-Type -Name Ui -Namespace Woban -PassThru -MemberDefinition '[DllImport("kernel32.dll")] public static extern ushort GetUserDefaultUILanguage();')::GetUserDefaultUILanguage() -band 0x3FF) -eq 4 } catch {}
$folder = Split-Path -Parent $PSScriptRoot

function Say([string]$zh, [string]$en, [string]$colour = 'White') {
    Write-Host $(if ($chinese) { $zh } else { $en }) -ForegroundColor $colour
}
function Finish([int]$code, [bool]$read = $false) {
    if (-not $env:WOBAN_NO_PAUSE) {
        Write-Host ''
        if ($code -or $read) { Say '按回车键关闭这个窗口' 'Press Enter to close this window' 'Gray'; [void](Read-Host) } else { Start-Sleep -Seconds 6 }
    }
    exit $code
}
function Stop-Here([string]$zh, [string]$en) {
    Write-Host ''
    Say $zh $en 'Yellow'
    Finish 1
}
function Find-Uv {
    $found = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    foreach ($place in @($env:UV_INSTALL_DIR, $env:XDG_BIN_HOME, "$HOME\.local\bin")) {
        if ($place -and (Test-Path "$place\uv.exe")) { return "$place\uv.exe" }
    }
}

Write-Host ''
$uv = Find-Uv
$python = $null
if ($uv) {
    $python = Join-Path (& $uv tool dir) 'woban\Scripts\python.exe'
    if (-not (Test-Path $python)) { $python = $null }
}

if ($Mode -eq 'uninstall') {
    if (-not $python) { Stop-Here '这台电脑上没有装安伴。' 'Anban is not installed on this computer.' }
    Say '要把课件、登录和设置也一起删掉吗？删了找不回来。输入 y 删掉，直接按回车就留着。' 'Delete your course files, sign-ins and settings too? This cannot be undone. Type y to delete them, or press Enter to keep them.'
    $data = if ((Read-Host) -match '^\s*(y|yes|是)\s*$') { 'delete' } else { 'keep' }
    Say '正在卸载安伴' 'Removing Anban'
    $said = & $python -m woban uninstall --data $data
    $left = $LASTEXITCODE
    if ($said) { Write-Host ''; $said | Write-Host }
    if ($left) { Stop-Here '没有卸完。照上面说的做，再双击一次。' 'Not finished. Do what it says above, then double-click this file again.' }
    & $uv tool uninstall woban
    if ($LASTEXITCODE) { Stop-Here '程序还在用。退出 Claude 等连着它的软件，再双击一次。' 'The program is still in use. Quit Claude and other connected apps, then double-click this file again.' }
    Say '卸好了。' 'Removed.' 'Green'
    Finish 0 ([bool]$said)
}

if (-not (Test-Path -LiteralPath "$folder\pyproject.toml")) {
    Stop-Here '文件不全。请先把整个压缩包解压出来，再双击里面的 Install-Windows。' 'Some files are missing. Unzip the whole folder first, then double-click Install-Windows in it.'
}
Say '正在安装安伴，第一次要几分钟。装好后桌宠会出现在桌面上。' 'Installing Anban. The first time takes a few minutes. Your pet appears on the desktop when it is done.'
Write-Host ''

if (-not $uv) {
    Say '1/3 下载运行环境' '1/3 Downloading what it needs to run'
    # uv 官方的安装命令。放在另一个进程里跑：它出错时会直接 exit，不能连这个窗口一起关掉
    powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -Command '[Net.ServicePointManager]::SecurityProtocol = 3072; irm https://astral.sh/uv/install.ps1 | iex' | Out-Null
    $uv = Find-Uv
    if (-not $uv) { Stop-Here '下载没成功。检查一下网络，再双击一次。' 'The download did not work. Check your connection, then double-click this file again.' }
}

$extras = ''
if ($python) {                                  # 更新：先收起桌宠，加装过的功能照样带上
    $extras = (& $python -c 'from woban import cli_manage, pet; pet.stop(); print(*cli_manage.installed_extras(), sep=chr(44))' | Select-Object -Last 1)
    $extras = if ($extras) { "[$extras]" } else { '' }
}
Say '2/3 安装程序' '2/3 Installing the program'
$package = $folder
$build = $null
try {
    # uv 会把路径中的 # 当成网址片段。先构建到临时目录，安装时只传 wheel。
    if ($folder.Contains('#')) {
        $build = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("woban-" + [guid]::NewGuid()))
        & $uv build --quiet --wheel --out-dir $build.FullName $folder
        $wheels = @(Get-ChildItem -LiteralPath $build.FullName -Filter 'woban-*.whl' -File)
        if ($LASTEXITCODE -or $wheels.Count -ne 1) {
            Stop-Here '安装包构建失败。请重新解压后再试。' 'Could not build the package. Unzip the folder again and retry.'
        }
        $package = $wheels[0].FullName
    }
    & $uv tool install --quiet --force --reinstall --python $version "$package$extras"
    $installCode = $LASTEXITCODE
} finally {
    if ($build) {
        Get-ChildItem -LiteralPath $build.FullName -Force -File | Remove-Item -Force -ErrorAction SilentlyContinue
        try { [IO.Directory]::Delete($build.FullName) } catch {}
    }
}
if ($installCode) {
    if ($python -and (Test-Path $python)) {
        Stop-Here '没装上，程序可能正在用。退出 Claude 等连着它的软件，再双击一次。' 'Not installed. The program may be in use: quit Claude and other connected apps, then double-click this file again.'
    }
    Stop-Here '没装上。检查一下网络，再双击一次；还不行就把这个窗口截图发给帮你的人。' 'Not installed. Check your connection and double-click this file again. If it still fails, send a picture of this window to whoever helps you.'
}

Say '3/3 放好桌面图标' '3/3 Adding the desktop icon'
$python = Join-Path (& $uv tool dir) 'woban\Scripts\python.exe'
& $python -m woban.shortcut
if ($LASTEXITCODE) { Stop-Here '装好了，但桌宠没出来。把这个窗口截图发给帮你的人。' 'Installed, but the pet could not start. Send a picture of this window to whoever helps you.' }
Write-Host ''
Say '装好了。桌宠在屏幕右下角，跟着它打开的窗口走就行。' 'Done. Your pet is at the bottom right of your screen. Follow the window it opens.' 'Green'
Say '以后双击桌面上的“安伴”打开它。' 'From now on, double-click Anban on your desktop.' 'Green'
Finish 0
