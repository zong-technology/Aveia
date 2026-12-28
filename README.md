# Aveia

Aveia 是独立运行的个人 AI 智能管家。V0.1.0 Alpha 提供文本对话、长期记忆、个性设置和本地数据管理。Aveia 自己保存会话、记忆和个性，配置的外部模型提供推理。

## 2026-12-28 · P0 交付状态

**Aveia（原 ECO）的 Linux x86_64 便携包已产出，`Aveia-Setup.exe` 待 Windows CI。** 版本沿用 `0.1.0-alpha.2`。从锁定头 `8a5b591` 到代码头 `792c204`，Linux 通过 211/211，使用模拟供应商。交接头 `ed73646` 单列安装工作流，未触发。Windows 原生安装、签名和实机验收均为 BLOCKED。普通代码和文档可先接收，详见[证据与待推队列](docs/PROJECT_STATE.md)。

## 实体化机器人 V1.0 · 早期实验

从 [进度和问题清单](docs/embodiment/PROJECT_STATUS.md) 查看 [设备架构图](docs/embodiment/DEVICE_ARCHITECTURE.md)、[物料清单](docs/embodiment/HARDWARE_BOM.md)、[GPIO 矩阵](docs/embodiment/GPIO_MATRIX.md) 和 [第一阶段任务](docs/embodiment/DEVELOPMENT_ROADMAP.md)。硬件尚未接入，不需要先采购或刷机。

**试用电子眼**　[下载 2026-12-12 离线预览 ZIP](https://github.com/zong-technology/Aveia/actions/runs/48970068193/artifacts/16614674670)（需登录 GitHub），解压后用浏览器打开 `eco-eyes.html`，可选择 14 种模拟状态。[2026-12-12 旧版截图](docs/embodiment/eyes-preview.png) · [验证报告](docs/embodiment/TEST_REPORT.md)

如需旧版产物，可查看历史 [Aveia checks](https://github.com/zong-technology/Aveia/actions/workflows/ci.yml) 中仍可用的 `eco-eyes-preview`。源码环境另需 g++，用 `python -m firmware.simulator --preview` 生成离线页面。运行 `python -m firmware.simulator --live 8000` 可在终端观察本机 Aveia 的忙闲和离线状态，端口按实际启动地址修改。[复现与交叉编译](firmware/README.md)

## iPhone 授权终端

在「系统设置」可预览 [Aveia 主屏幕网页 App](docs/MOBILE.md)。手机需访问接入此入口的同源 HTTPS Aveia Cloud 网关，才能登录、批准设备配对、核对家庭节点状态和吊销凭据。桌面服务仍限本机。尚未在 iPhone 真机验收，未发布原生 iOS 应用。

## Windows 安装版

以下步骤适用于对应提交通过 Windows CI 并上传产物之后。本轮尚无 Windows 安装包或其哈希。

1. 从 [Aveia checks](https://github.com/zong-technology/Aveia/actions/workflows/ci.yml) 对应提交的 `aveia-windows-x64-installer` 产物取出 `Aveia-Setup.exe` 和 `SHA256SUMS.txt`。在解压目录用 `Get-FileHash .\Aveia-Setup.exe -Algorithm SHA256` 比对校验值。安装版随附 Python。此前的 [Alpha.2 发布页](https://github.com/zong-technology/Aveia/releases/tag/v0.1.0-alpha.2) 保留原名安装包 `ECO-0.1.0-alpha.2-windows-x64-setup.exe`，不含本次改名。
2. 运行安装程序，并从开始菜单打开 **Aveia**。本机服务就绪后会打开默认浏览器。若需手动打开，使用 Aveia 控制台显示的地址。默认端口 `8000` 已被占用时，安装版启动器会选用另一个本机端口。在 Aveia 控制台按 Ctrl+C 停止服务。
3. 在对话首页点击「预览全息形象」进入语音舞台。测试聊天需配置并授权自己的模型。测试语音还需浏览器支持本机识别和本地音源。

若此前从源码启动过 Aveia，请先停止该实例。安装版默认复用 `%LOCALAPPDATA%\ECO` 中的资料。更新前先退出 Aveia。可在 Windows「设置 → 应用 → 已安装的应用」卸载，卸载会保留个人资料及解密密钥。代码签名待安排。升级前请先[备份资料和密钥](#本地数据与隐私)。已有个性名称会保留，可在「个性设置」修改。

## Linux 便携版

在同架构、兼容构建机 glibc 的 Linux 上，从本地交付目录取用同一构建的 `.tar.gz` 和同名 `.sha256` 文件。以 x86_64 为例，进入下载目录后执行以下命令。解压到空目录并保留整个 `Aveia/`。运行时无需单独安装 Python。

```bash
file=Aveia-0.1.0-alpha.2-linux-x86_64.tar.gz
sha256sum --check "$file.sha256" && tar -xzf "$file" &&
  ./Aveia/Aveia --help && ./Aveia/Aveia
```

启动后默认打开浏览器。无桌面环境可用 `--no-browser`，按控制台输出访问本机地址。按 Ctrl+C 退出。便携版沿用源码版的数据和密钥位置，删除解压目录会保留个人数据。

## 从源码运行

需要 Python 3.12 和浏览器。Windows PowerShell 在仓库根目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m eco
```

Linux 或 macOS：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m eco
```

打开 `http://127.0.0.1:8000`。进程保持运行时可使用界面，按 Ctrl+C 停止。可按需复制配置模板为 `.env`，调整 `ECO_PORT` 和 `ECO_DATA_DIR`。默认数据目录为 Windows `%LOCALAPPDATA%\ECO` 或其他平台 `~/.local/share/eco`。[配置模板](.env.example)

### Windows 源码版登录后后台运行

按上面的步骤创建 `.venv` 并安装依赖，然后停止前台 Aveia。在仓库根目录用 PowerShell 执行以下命令。`Install` 为当前 Windows 账户注册登录触发器，`Start` 立即请求启动。服务就绪后，浏览器可访问与前台模式相同的本机地址。

```powershell
.\scripts\eco-background.ps1 Install
.\scripts\eco-background.ps1 Start
.\scripts\eco-background.ps1 Status
```

| 命令 | 用途 |
| --- | --- |
| `Status` | 查看任务状态、注册目录和计划任务最近一次运行的结果代码 |
| `Pause` | 禁用登录自启并停止后台进程 |
| `Resume` | 恢复登录自启并立即请求启动 |
| `Uninstall` | 停止后台进程并移除任务，保留数据库、密钥和配置 |

计划任务使用当前用户的交互会话和普通权限，每个账户注册一个 Aveia 后台任务。后台进程使用仓库根目录的 `.env`。在 PowerShell 窗口临时设置的变量不随登录任务保存；要调整后台端口或数据目录，编辑 `.env` 后执行 `Pause` 和 `Resume`。启动日志写入数据目录下的 `eco-background.log`，最多保留两份轮转文件。退出码 `3` 表示已有 Aveia 进程正在使用同一数据目录。更新代码或备份前先执行 `Pause`；移动仓库前执行 `Uninstall`，到新位置重新安装。暂停和卸载会中断正在进行的对话，请在对话完成后操作。Windows 安装版通过开始菜单手动启动。

## 首次聊天

1. 在对话首页点击 **配置聊天模型**，填写供应商的基础地址或完整 `/chat/completions` 地址、实际模型名称和所需的 API 密钥。
2. 确认请求会发送到该服务，勾选授权并保存。可在 **模型中心** 点击 **测试连接**。本地兼容服务可使用环回 HTTP，其他地址使用 HTTPS。模型需要支持 Chat Completions。若流式不兼容，可以关闭该模型的流式设置。
3. 在对话页发送消息。多个配置可独立选择和设为默认。用量页面显示供应商实际返回的 Token，缺失时显示未知。
4. 对话中输入「请记住：我偏好喝茉莉花茶」可保存普通记忆。Aveia 也会识别常见事实或偏好表述，并提供确认入口。记忆中心支持搜索、分类、编辑、关闭、删除和导出。

## 在对话页核验本机文件

本轮源码提供「本机核验」，无需模型。早前改名时构建的便携包不含此入口。

1. 在「系统设置 → 本机文件核验」开启权限。把要核验的 UTF-8 文本副本放入界面显示的专用目录 `plan-files`。每份最多 64 KiB，支持 txt、md、csv、json 和 log。只用文件名，不支持子目录、链接或设备名。复制的文件会随数据目录一起备份，关闭权限后仍会保留。
2. 在对话页点 **本机核验**，在弹窗内输入 `请检查「周报.txt」是否包含「已完成」，再核对「副本.txt」与上一份一致。` 也可以写 `检查「版本.txt」等于「v1」` 或用 `核对「版本.txt」的 SHA-256 为` 加 64 位十六进制摘要。全文比较会计入换行和空格。用「，再」串联最多 6 步，单行最多 2048 字，文件名和条件文本用「」、中文双引号或英文双引号括起。
3. 点 **预览计划**，核对每一步的文件名和条件。逐项勾选后点 **确认并核验**，或点 **拒绝计划** 放弃。预览有效期 5 分钟。每步只读一次，核验的是执行当时的内容。全部通过才展示摘要，失败后需重新预览。断线时请先查「系统设置」里的操作记录，必要时关闭权限撤销待确认计划。

弹窗独立于普通聊天输入框。指令、核验结果不会进入模型请求、聊天历史或长期记忆。普通聊天仍会按已授权供应商设置外发，请在弹窗内输入核验指令。关闭权限或重启服务会使旧授权失效。详见[执行边界](docs/ARCHITECTURE.md#对话页的本机核验)。

## 本机语音

- **连续语音**。选择已授权的聊天模型，然后点「连续语音」，选择普通话或英语。按需下载本地语音包，再点「开始语音对话」并授权麦克风。每次说完等待浏览器识别结束，文字会自动发送。Aveia 朗读完整回复后恢复听取。已输入的文字草稿会保留。
- **全息形象**。在对话首页点「预览全息形象」，或在输入框工具栏点「连续语音」，即可打开独立语音舞台。可拖动或用方向键旋转屏幕内的 Aveia 3D 形象，按 Home 重置角度。灯光和动画会随听取、生成、朗读和暂停变化。点击「返回文字对话」可回到原会话和草稿。
- **打断和恢复**。听取时可暂停，生成或朗读时可打断。点击「继续语音」再说下一句。结束语音、离开对话、隐藏页签或切换会话与模型都会停止语音。连续语音需要浏览器同时支持本机识别和本地音源。
- **先核对再发送**。在对话框点击「语音输入」，选择普通话或英语。如果浏览器需要本地语音包，可点击「下载语音包」。点击「开始输入」后按需授予浏览器麦克风权限。识别后的文字会追加到草稿，可以编辑并手动发送。
- **朗读**。在已完成的助手回复上点击「朗读」。点击「停止朗读」、离开对话页或切换会话可结束播放。朗读使用设备提供的本地中文或英语音源。

## 本地待办

在左侧「待办」新建事项，可填写截止日期、提醒时间和备注。待完成事项按截止日期排序。完成后可以随时重开。待办直接保存在本机，使用时无需配置模型。可全局暂停提醒，也可设置按设备本地时间执行的免打扰时段；跨午夜时段会自动识别，开始和结束时间相同时表示全天免打扰。到期提醒在免打扰结束后继续显示，用户确认后不再重复。Aveia 服务进程运行时会在后台检查到期事项。浏览器通知默认关闭，用户可在待办页授权。授权后保留 Aveia 页签，切到后台时可以收到带待办标题的系统通知，锁屏上可能可见。关闭浏览器或 Aveia 后，未确认的到期事项会在下次打开时继续显示。

### 每天和每周提醒

在待办表单选择「每天」或「每周」并填写开始时间。重复规则按保存时的设备时区计算，待办卡片会显示频率、时区和下次提醒。遇到夏令时跳过的时刻，当次按时差顺延。回拨时出现两个相同的当地时刻，使用较早的一次。

「已查看」只确认本次。停机、暂停或免打扰期间错过多期时，恢复后合并为最近一期。可在待办卡片单独暂停或恢复。选择「取消提醒」会清除周期设置并保留待办，之后可用「编辑」重新设置。标为完成的待办会停止提醒，重开后保留原来的频率和暂停设置。

### 在对话中提议待办

1. 在「系统设置」的工具权限区域开启待办提议。该权限默认关闭，也适用于已有数据目录。在对话中选择支持 OpenAI-compatible 工具调用的模型。
2. 勾选「允许本条消息提议待办」，输入明确的事项，例如「请提议一条待办，2035-03-04 前整理阅读笔记」。每条消息单独授权，发送后恢复为未勾选。
3. 检查审核卡片上的标题、备注、截止日期及提醒时间。点击「确认创建」后，事项出现在待办页。点击「拒绝提议」会关闭该提议，刷新或重启后仍可查看决定。
4. 在工具权限区域可查看待审批数量，关闭权限并撤销全部待审批提议。已经创建的待办保留，重新开启也不会恢复已撤销的提议。模型拒绝工具请求时，可「重试回答」恢复普通对话，或到待办页手动新建。

Aveia 收到完整的工具响应后才展示提议。提议自生成起 24 小时内有效。审批成功时，Aveia 已在同一事务核对待办、审批结果和审计。若提交后断线，请刷新审核卡查看回执。仅在仍待审批时再次确认。此后手动编辑或删除待办不会改写原回执。

提议和审批结果留在本机。相关审计包含事件、时间及提议标识，不含待办标题、备注和模型凭证。后续模型请求仍按聊天和记忆的隐私设置选择上下文。

## 本地数据与隐私

- 服务仅监听 IPv4 环回地址。API 拒绝非环回访问、异常 Host 和跨站来源。运行 Aveia 的操作系统账户和本机进程属于信任边界。请勿将 Alpha 暴露到公网或通过代理发布。
- 模型请求发送当前消息、个性配置，以及隐私设置允许的近期历史或相关记忆。记忆外发默认关闭，标记私密的记忆不参与检索外发。当前消息会发送给所选供应商，避免粘贴密钥、私密资料或工程文件。
- 本分支的 API Key 在 SQLite 内加密，解密密钥单独存放。Windows 默认使用 `%LOCALAPPDATA%\ECO-Keys` 和当前用户 DPAPI。其他平台默认使用 `$XDG_DATA_HOME/ECO/keys`，未设置时用 `~/.local/share/ECO/keys`。可用 `ECO_KEY_DIR` 指定独立的私有目录。数据目录和密钥目录不可相互包含，也不要通过目录内的链接指向另一处备份。首次升级前请停机备份，迁移完成后旧密钥文件会移除。
- 完整备份时先停止 Aveia，分别保存整个数据目录及独立密钥目录。恢复时保留密钥目录下的子目录名，可将数据恢复到新路径。已有加密凭证却找不到匹配密钥时，服务会停止启动，请恢复原密钥。已迁移的数据库不会再用数据目录内的明文密钥替代缺失的独立密钥。Windows 还需原 DPAPI 用户环境。此前发布的 Alpha.2 将密钥存放在数据目录内。切勿上传数据库、密钥、导出的记忆或敏感日志。
- 删除记忆会停止其后续检索。早前对话仍保存在会话记录中，可关闭近期历史外发。
- 音频在设备上处理。单次语音输入由用户核对草稿后发送。连续语音在用户明确开始后把每句最终转写作为普通聊天文字发送给所选模型，遵循现有对话和记忆共享设置。语音自动发送关闭工具提议和自动记忆写入。检测到疑似私密内容时要求改用文字核对，规则无法识别所有私密信息。

## Alpha 实机验收

1. 启动 Aveia，确认页面显示「本地服务在线」。首次联调可发送一条不含个人资料的测试消息，观察流式回答和停止生成。
2. 新建会话，保存一条测试记忆并调整个性。前台用 Ctrl+C 停止后重新启动，后台用 `Pause` 和 `Resume`，确认原会话、记忆和个性仍可读取。
3. 在「系统设置」查看数据目录。停止 Aveia，将整个目录复制到一个私有的新位置。将 `ECO_DATA_DIR` 临时指向该副本再启动，确认会话、记忆与待办可读，原模型仍可通过连接测试。停止后取消临时设置即可回到原数据目录。
4. 验证后台模式时，安装并启动任务。关闭 PowerShell 和浏览器，再打开本机地址确认 Aveia 在线。重新登录 Windows，检查登录自启。若要验证浏览器系统通知，授权后设置一条即将到期的待办并切换到其他页签。最后可用 `Pause` 或 `Uninstall` 停止后台进程。

更新后重新执行上方的依赖安装命令，以安装 Windows 等环境使用的时区数据。

## 开发与测试

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m compileall -q eco tests
python -m ruff check eco tests firmware packaging
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python -m tests.toolchain_smoke

python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m tests.browser_smoke
python -m tests.local_plans_smoke
python -m tests.display_smoke
```

浏览器测试启动 Aveia 与仅供测试的环回合成供应商，使用临时数据目录，截图默认写入 `artifacts/`。可设 `ECO_SCREENSHOTS` 更改输出位置或设 `ECO_CHROMIUM` 指定已有的 Chromium。核心测试含独立进程启动、重启及数据目录备份恢复检查，可单独运行 `python -m unittest tests.test_cli_recovery -v`。核心测试和浏览器测试均使用测试凭证，不请求真实模型供应商。浏览器语音回归用例使用模拟音源和识别回调。设备验证需要相应的本地语音包和麦克风。

Windows CI 通过 `tests/windows-background.ps1` 验证源码版计划任务。安装包任务使用 `tests/windows-installer.ps1` 在单独的 Windows 运行器验证安装、开始菜单入口、启动、覆盖安装、待办读回和卸载保留数据。测试使用临时程序和数据目录。

要在 Windows x64 上构建安装包，准备 Python 3.12 x64、PowerShell 7 和 Inno Setup 6.7.4，然后在仓库根目录执行以下命令。生成的 `Aveia-Setup.exe` 和 `SHA256SUMS.txt` 位于 `dist/release/`。CI 核对 Python、Inno Setup、中文语言文件和 Windows wheel 的 SHA-256。更新运行或构建依赖时同步更新 [Windows x64 锁文件](packaging/windows/requirements.lock)。[构建工作流](.github/workflows/ci.yml)

```powershell
python -m pip install --require-hashes --only-binary=:all: -r packaging/windows/requirements.lock
pwsh -File packaging/windows/build.ps1
```

在 Linux 的 Python 3.12 虚拟环境中执行下列命令，使用相同的 PyInstaller 入口构建本机架构的便携包。需要 Python 共享库。构建脚本收集 Python 与依赖的许可文件，并在 Debian/Ubuntu 上通过 `dpkg-query` 收集系统库声明。其他发行版需另核对运行库许可。

```bash
python -m pip install -r requirements.txt -r requirements-build.txt
python packaging/build_portable.py
file="dist/release/Aveia-$(python -c 'from eco import VERSION; print(VERSION)')-linux-$(uname -m).tar.gz"
python -m tests.portable_smoke "$file"
```

冒烟测试仅用于自己构建的可信归档。它会校验摘要、解压到临时目录，清空子进程 `PATH`，验证帮助与版本、环回服务、同源请求头、打包资源和重启后读回周期待办。测试使用独立数据和密钥目录，不调用模型。

仓库开发规则见 [AGENTS.md](AGENTS.md)。架构和交付状态见 [系统架构](docs/ARCHITECTURE.md) 和 [项目状态](docs/PROJECT_STATE.md)。
