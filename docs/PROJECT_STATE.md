# Aveia 当前开发状态

## 2026-12-29 · iOS 16 静态复核

已核对主程序链接、启动配置及独立小组件边界。Python 本机模拟覆盖成功、错误、超时与取消。尚未验证原生请求、Apple SDK 编译或真机行为。安装器 HOLD。

## 2026-12-29 · iOS 小组件与推送

WidgetKit 静态预览源码未打包。APNs 注册仅供条件编译，默认关闭。未接入推送服务端。安装包 HOLD。[集成说明](IOS_BUILD_VERIFY.md#dormant-integrations)

## 2026-12-29 · iOS 识别与全息原型

新增 SceneKit、ARKit、本机普通话转写与所选图片 OCR。保留 2D 与手动输入。仅源码检查，实机待验收。安装包 HOLD。

## 2026-12-29 · Arthur 三期本机骨架

Cloud 网关仅独立钥匙串配置。团队仅本机名册，文件同步仅元数据清单。小组件与推送未启用。[验证范围](IOS_BUILD_VERIFY.md)。安装包 HOLD。

## 2026-12-29 · Arthur 二期第三批

21 项中新增本机日志规则、手输截图短语英译中、语音与图像权限说明。后两项只支持手动记录，不申请权限或识别。详见[验证范围](IOS_BUILD_VERIFY.md)。安装包 HOLD。

## 2026-12-29 · iOS 原生一期（隔离补丁）

基于 ci/aveia-ios-ipa 的 af10d17，SwiftUI 替代网页壳，默认离线查询日期、时间。用户主动联网后向指定兼容服务发送最近 11 条消息，配置仅存本机钥匙串。Jarvis 环形动画为原型。参见[构建核验](IOS_BUILD_VERIFY.md)。仍需 macOS CI 编译未签名 IPA 和真机验证。未推送，安装包保持 HOLD。

## 2026-12-28 · iPhone 网页授权终端

从 `local/aveia-rename` 的 `d4adc13` 接续，保留 Windows CI 增量。[手机入口与使用前提](MOBILE.md) 说明如何把独立的 `/mobile/` 静态路由装入同源 HTTPS 网关。桌面版只提供本机预览，未放开监听或工具权限。主屏幕网页提供配对、吊销和节点状态，断线只重试读取，离线缓存不含业务数据。复用 Cloud 的 192 和 512 像素图标，内部标识保持不变。

Linux Python 3.12.3 下 `PYTHONTZPATH='' python -m coverage run -m unittest discover -s tests -v` 通过 240/240，逐名保留 233 项，新增 7 项。含分支覆盖率 92.99%。Ruff、编译、pip check、JS 语法、curl 资源检查、`tests.browser_smoke`、`tests.display_smoke`、`tests.toolchain_smoke`、`tests.local_plans_smoke` 和隔离构建的 Linux `tests.portable_smoke` 通过。

可选 `python -m tests.mobile_smoke` 对接 Aveia Cloud `cc7849a`，使用临时账户、测试证书和独立 Home Node 进程。验证 HTTPS 配对、重复码拒绝、WSS 上线与吊销、离线重开和网络恢复。回执丢失与 401 使用故障注入。390px 截图来自 Linux Chromium。未改 Cloud 仓库或部署网关。下一步须有可达且证书可信的 HTTPS 入口和 iPhone，实测 Safari、添加到主屏幕、冷启动及切网。原生壳、签名、上架和 Windows 实机验收仍为 BLOCKED。

## 2026-12-28 · Windows x64 安装包 CI 准备

从 `local/aveia-rename` 的 `7a0ad1e` 接续。[Windows 锁文件](../packaging/windows/requirements.lock)固定 28 个 wheel。冒烟脚本区分新装与覆盖安装日志，失败时可在清理前导出指定日志。配套工作流单列代推，仅调整 `windows-installer`。成功产物 `aveia-windows-x64-installer` 应包含 `Aveia-Setup.exe` 和 `SHA256SUMS.txt`。失败诊断 `aveia-windows-x64-failure` 保留 7 天。

Linux Python 3.12.3，`PYTHONTZPATH='' python -m coverage run -m unittest discover -s tests -v` 通过 233/233，原 232 项全部保留，新增锁文件核对。含分支覆盖率 92.96%。actionlint、YAML、PowerShell 7.4.20 解析与合成故障检查通过。已核对 Python、Inno Setup、中文语言文件及 wheel 的 SHA-256，pip 26.3 离线预演通过。未推送、触发 CI 或生成 Windows 安装包。下一步在授权分支核对同一提交的 Windows 冒烟和产物，另验签名与实机旧版升级、DPAPI 和卸载保留数据。

## 2026-12-28 · P4 对话页本机核验

在 `local/aveia-rename` 的 `b91ae06` 上新增[本机核验](../README.md#在对话页核验本机文件)。在系统设置开启独立权限，用户可用中文规则描述 1 至 6 个文本检查，预览文件名、条件及顺序，逐项勾选后确认。计划绑定会话，默认关闭，5 分钟过期，可拒绝或集中撤销。只有每步通过且 SQLite 审计核实后才交付摘要。普通聊天和待办审批保持原有边界。修复停止回答后会话列表刷新期间过早开放重试的问题。

Linux x86_64、Python 3.12.3。执行 `PYTHONTZPATH='' python -m coverage run -m unittest discover -s tests -v` 和 `python -m coverage report`，基线 211/211、92.59%，本轮 232/232、92.96%（含分支），无跳过。Ruff、pip check、编译、各 JS 语法、`python -m tests.toolchain_smoke`、`python -m tests.display_smoke`、`python -m tests.browser_smoke` 和 `python -m tests.local_plans_smoke` 通过。浏览器覆盖桌面、390px 和跨页撤销。隔离构建 Linux 便携包，通过 `tests.portable_smoke`、真实文件缺失后重新核验及独立进程重启失效检查。此次构建只作验证，未替换下方改名交付包。

限专用目录和明确的中文规则，未接入通用任务分解或文件写入。执行中撤销会阻止后续交付，无法收回已发生的读取。重启只保留已提交审计。Windows 原生文件边界、DPAPI、安装与计划任务、实机和真实模型仍为 BLOCKED。下一步在隔离 Windows 账户验证普通文件、链接、权限撤销和旧数据恢复。未推送、合并、部署或改动工作流。

## 2026-12-28 · P0 本地交接（改名批次）

**Aveia（原 ECO）已产出 Linux x86_64 便携包。`Aveia-Setup.exe` 待 Windows CI，未生成、未签名。** 展示名已更新，保留 `eco`、`ECO_*`、原数据库与密钥路径、AppId、计划任务和协议标识。保留用户自定义名称。旧 Alpha.2 与本次候选沿用同一版本号。

| 证据等级 | 交接记录 `report1-aveia-rename.md` 的适用范围 |
| --- | --- |
| 代码与本地实测 | `8a5b591` 的 205 项加品牌、打包各 3 项，Linux Python 3.12.3 共 211/211，无跳过，含分支 92.59%。隔离回放再过 211 项，计一次。真实进程、文件、环回、重启及旧资料读回通过 |
| 模拟 | 浏览器使用合成供应商、模拟语音和显示设备。MCP 使用独立夹具进程。未调用真实模型 |
| CI | actionlint、PowerShell 解析通过。未触发 Actions。旧版 Windows 运行仅适用于原提交 |
| 原生 | Linux 便携包已解压启动。Windows 安装、升级、DPAPI、计划任务和卸载保留资料 BLOCKED |
| 实机 | 登录通知、麦克风、实体设备、真实 DeskBox 联动未验，需授权环境 |

[便携包](../README.md#linux-便携版) `Aveia-0.1.0-alpha.2-linux-x86_64.tar.gz` 的 SHA-256 为 `dc4ade226dd593ac0b67b9c9415b0b8d14158058dedb2f8457962331572a5e30`。

### 待推队列与下一步

- `local/aveia-rename` 无远端。普通队列从 `1ec6dd6` 接续，锁定 `8a5b591`（授权只读计划）→ `fff7899`（改名）→ `792c204`（打包）。文档补丁可直接接在代码头。
- workflow 单列。本轮交接头 `ed73646` 仅改 `.github/workflows/ci.yml`，前轮 `eco-ci-only.patch` 另排，涉及同一文件。审批排队期间先核对代码和文档，未推送或发起审批。
- 下一步在授权后核对同一提交的 Windows CI、`aveia-windows-x64-installer` 与 `SHA256SUMS.txt`，再用隔离账户实测旧版升级、重启和卸载。仅接收代码时旧工作流仍查找旧文件名。

本次文档核验以 `git diff --cached --check`、本地引用和归档摘要为准，未重跑上述产品回归。

## 历史发布与分阶段记录

以下测试数、提交状态和计划仅对应各自批次。

Aveia V0.1.0 Alpha 已具备本机文本对话、持久化会话、长期记忆、个性设置和本地待办。改名前的 Windows x64 测试版 `0.1.0-alpha.2` 已于 2026-12-03 发布，版本标签指向 `019f7eb`。该发布版的开发分支为 `feat/eco-alpha`，基于公开仓库 `main` 的 `6a6585b`。[GitHub Release](https://github.com/zong-technology/Aveia/releases/tag/v0.1.0-alpha.2)

## 2026-12-27 · Aveia 展示名称

基于 `8a5b591` 的隔离分支 `local/aveia-rename`。界面、通知、系统信息、默认助手名称、CLI 和电子眼预览采用 Aveia。保留既有个性名称、协议、存储路径和计划任务标识。`python -m unittest tests.test_branding tests.test_cli_recovery -v` 在 Linux Python 3.12 通过 7 项，含真实进程启动、备份恢复和旧名称读回。Windows 计划任务与安装器仍须独立验收。

## 2026-12-27 · Aveia 测试包

沿用 PyInstaller 和 Inno Setup。Windows x64 目标为 `Aveia-Setup.exe` 及 `SHA256SUMS.txt`，保留 AppId，按原卸载登记和目标路径识别旧启动入口。工作流增量与程序代码分开交付。Linux 便携包实测步骤见 [README](../README.md#开发与测试)。

在 Linux x86_64、Python 3.12.3 上执行 `PYTHONTZPATH='' python -m coverage run -m unittest discover -s tests -v`，211 项全部通过，含原 205 项，分支计入总覆盖率 92.59%。Ruff、pip check、Python 编译、网页脚本语法、`tests.browser_smoke`、`tests.display_smoke` 和 `tests.toolchain_smoke` 通过。`python packaging/build_portable.py` 构建成功，`python -m tests.portable_smoke` 指定归档后通过空 PATH 启动、版本、资源、请求限制和重启恢复测试。

actionlint 和 PowerShell 解析通过。未触发 Actions，未生成 Windows 安装包，未使用真实模型。后续需在同一提交的 Windows 运行器和隔离实机核验新装、旧版升级、计划任务、DPAPI 与卸载保留数据，签名待安排。

## 2026-12-27 · 本机多步只读计划

基于 `1ec6dd6` 的本地分支 `local/eco-toolchain`。启用 [本机只读计划](ARCHITECTURE.md#本机只读计划) 后，可信主机可提议依赖图，按步骤授权并执行实际读取。结果经核验、凭证筛查和 SQLite 审计回读后才交付。新增可选的本地 MCP stdio 子集。旧回调计划也会拦截失败和仅提议的注册表回执。聊天工具、待办审批、共享契约和 CI 工作流保持原样。

Linux Python 3.12.3，`PYTHONTZPATH=''`。`python -m coverage run -m unittest discover -s tests -v` 通过 205 项，含基线 167 项及新增 38 项，无跳过。`python -m coverage report` 含分支 92.55%。`python -m ruff check .`、`python -m pip check`、`python -m compileall -q eco tests` 及 `node --check eco/web/app.js` 通过。`python -m tests.toolchain_smoke` 实测本地文件、环回网页、独立夹具进程交叉核验、超限拒收和审计持久化。

尚需自然语言任务分解、工具授权管理界面、跨进程恢复、真实第三方服务与写操作补偿验收。主机限串行使用，MCP 程序必须事先核准。Windows DPAPI、计划任务、安装器及实机仍受阻。未调用真实模型或连接真实 DeskBox，未推送或部署。

## 2026-12-27 · eco-next 与 E453 本地整合

在独立分支基线 `ae789b3` 顺序应用 eco-next 和 E453。保留聊天入口的待办工具定义、全供应商凭证复核和审批事务。新增可选的 [本地工具注册表](ARCHITECTURE.md#可选工具的调用边界)，未将文件、网页、设备或远程动作开放给模型。注册表使用本机时钟、记忆敏感信息判断与免打扰规则，确认时复核授权、提议和动作归属。

Linux Python 3.12.3，`PYTHONTZPATH=''`。仅 eco-next 时 76 项通过，含分支覆盖率 87.85%。整合后 `python -m coverage run -m unittest discover -s tests -v` 通过 167 项，无跳过，含 E453 原 63 项与新增 28 项。`python -m coverage report` 总计 91.58%。`python -m ruff check eco tests firmware packaging`、`python -m pip check`、Python 编译、JavaScript 语法、`python -m tests.browser_smoke` 与 `python -m tests.display_smoke` 通过。

仅本地整合，CI 工作流未变。Windows 原生 DPAPI、旧库恢复、计划任务、安装卸载与实机仍需按相同提交单独验收。未验证真实模型、真实 DeskBox 或实体硬件。

## 2026-12-27 · 本机待办工具增量（已由 `473b0bc` 保全）

已核对独立分支 `agent/codex/eco-review-fix` 的 `ae789b3`。该基线含 UTC 时钟、依赖拆分、Ruff、覆盖率配置、Dependabot、提议 24 小时有效期、回执查询和审批失败回滚。本地工作区基于 `feat/eco-embodiment-v1` 的 `4ec114d` 与上述改动。开工时仅本地 CI 工作流和旧补丁文件与独立分支有差异，均未纳入本次增量。

本轮针对已授权的新增待办。每次模型发送前复核授权，断连按轮次释放会话。审批在全部写入后核对待办、审计和决定。批量撤销增加逐条审计。修复缺少独立密钥时的明文回退、旧密钥路径重定向、后台日志动态字段和重开待办时跨提醒边界的不一致。保留用户逐条审批，工具结果留在本机。

Linux Python 3.12.3，`PYTHONTZPATH=''`。开工 `python -m unittest discover -s tests -v` 通过 66/66。在独立分支导出副本应用本轮代码后，`python -m coverage run -m unittest discover -s tests -v` 通过 76/76，`python -m coverage report` 总计 87.85%（含分支）。`python -m ruff check eco tests firmware packaging`、`python -m pip check`、`python -m compileall -q eco tests`、`node --check eco/web/app.js` 通过。本轮 `python -m tests.browser_smoke` 和 `python -m tests.display_smoke` 均通过，使用模拟供应商、语音和显示设备。随后补充的旧 Windows 密钥路径检查由 Linux 模拟测试覆盖。

旧 Windows/Linux 56 项 CI 不能证明本轮结果。该次测试后已提交并纳入 `1ec6dd6`。仍需在隔离 Windows 账户验证 DPAPI、旧库升级、备份恢复、计划任务及安装卸载。真实模型、实机和多工具自主执行仍待验收。

## 2026-12-26 · v6 隔离审查历史记录

在 `4ec114d` 干净应用指定 v6。其实际改动为密钥分离和分页扫描。审查修复了异目录恢复、迁移冲突及跨供应商凭证过滤，增加 SQLite 记忆倒排表和 14 项回归。详见[独立审查报告](../CODEX-ECO-REVIEW.md)及[备份说明](../README.md)。

Linux Python 3.12 下 `PYTHONTZPATH='' python -m unittest discover -s tests -v` 基线 42/42，原补丁 41 通过、1 个恢复错误，修复版 56/56。`python -m tests.browser_smoke`、`python -m tests.display_smoke` 在原补丁和修复版均通过。下一步在隔离 Windows 账户验收 DPAPI、迁移、计划任务和卸载保留资料。未连接真实供应商和硬件。

## 2026-12-12 · 实体化 Phase 0 与 Phase 1 仿真

从 `feat/eco-alpha` 的 `cb81857` 建立 `feat/eco-embodiment-v1`。原三套规范继续适用，新增[实体化总纲](embodiment/PROJECT_SPEC.md)。`fe94f16` 实现本机只读状态桥、电子眼模拟及 ESP8266 串口编译目标。42 项本地回归、两组浏览器及环回联调、通用交叉编译与 GitHub 五个 CI 任务通过。模型上游和设备为模拟，真实硬件测试 0 项。已发布 Alpha.2 保持原样。

后续先识别已有 ESP8266 与 TFT，并核对目标 S3 CAM 同版原理图。未知引脚不分配，暂不采购装机电池。[实际进度、风险与资料入口](embodiment/PROJECT_STATUS.md) · [测试记录](embodiment/TEST_REPORT.md)

## 功能与打包脚本已实现

- FastAPI 环回服务、SQLite 持久化、同源 UI、凭证加密、本地操作审计，以及深色和浅色主题。
- Windows x64 安装版随附 Python 和界面资源，采用当前账户安装。开始菜单入口在成功监听环回端口后打开默认浏览器。程序和用户数据分开，卸载保留资料。
- Windows 可显式安装当前账户的后台计划任务，支持登录自启、即时启动、查看状态、暂停、恢复及卸载。前台与后台入口共用数据目录锁。后台进程使用 `pythonw.exe`，日志写入本地数据目录并轮转。
- 多份 OpenAI-compatible 模型配置、默认项、授权、探测、上游流式或普通输出、停止、重试和真实供应商用量记录。
- 显式保存普通记忆、事实与偏好候选确认、相关记忆注入、重复与同主体规则冲突识别、编辑、删除、分类、禁用和导出。
- 持久化个性、模式与隐私开关。上下文预算按 UTF-8 长度保守估计并截断。记忆外发默认关闭，私密记忆不参与注入。
- 本地待办可创建、编辑、删除、标为完成及重开。待完成事项按截止日期排序，用户操作以不含标题或备注的事件记录在本机审计中。
- P4 已接入首个本机对话工具。单条消息可明确允许模型提议新增待办，用户审核字段后确认或拒绝。提议与决定持久化，批准事务同时写入待办和审计。工具参数与结果留在本机。
- 系统设置集中管理待办提议权限及待审批数量。权限默认关闭。关闭时撤销全部尚未确认的提议，保留已创建的待办和先前决定。旧请求返回时会检查权限修订号，重新开启也不会恢复已撤销的提议。
- 待办支持带时区提醒时间、全局暂停、到期确认和本机免打扰时段。Aveia 进程检查到期事项，授权的浏览器页签通过 SSE 接收通知。权限默认关闭，待办标题可能显示在锁屏上。暂停或免打扰会保留待发提醒；修改提醒时间或重开事项会允许再次提醒。SQLite 迁移为旧待办表增加提醒字段。
- 可为手动待办设置每天或每周提醒，按保存的设备时区计算，支持单项暂停、恢复和取消。重启或解除静默后只提示最近一期，确认只关闭本次。待办视图展示下一期时间。旧待办保留单次提醒行为。
- 已完成的助手回复支持手动本机朗读，浏览器只选择标记为本地的中文或英语语音。长文本按段播放，停止按钮和导航事件可结束朗读。
- 对话页支持普通话和英语的单次本机语音输入。用户点击开启后，识别文字追加到草稿。离开对话、切换会话或切到后台会取消麦克风输入。朗读和识别互相停止。
- 对话页增加本机连续语音。用户明确启动后，浏览器交替听取一句、发送最终转写和朗读完整回复。可暂停听取、打断生成或朗读，再手动继续。离开当前对话、切换模型、隐藏页面或结束语音会停止本次语音会话。转写使用正常聊天，工具提议和自动记忆写入关闭，既有文字草稿保留。
- 对话首页可预览独立语音舞台。屏幕内的 Aveia 3D 全息形象可拖动或用方向键旋转。灯光和动画跟随听取、生成、朗读和暂停，系统减少动态效果设置可关闭自动动画。画布不可用时显示静态形象。退出舞台恢复会话及草稿。
- 对话首页直接打开配置和授权表单。模型网关接受基础地址和完整 Chat Completions 地址。安装版在未配置端口且默认端口被占用时自动选用空闲的环回端口。
- Aveia 侧 DeskBox 类型、任务接口和扩展状态。共享协议的传输、线格式、认证和兼容性待双方确认。

## 历史版本已验证

- `0.1.0-alpha.2` 在 Cloud Linux 通过 36 项核心回归，包含完整模型地址的连接、环回端口冲突后的服务地址及显式端口行为。Chromium 回归覆盖首次预览无模型时的提示、在对话页完成模型配置与授权、舞台开关及文字草稿恢复。核对了桌面和窄屏截图。
- `v0.1.0-alpha.2` 标签通过 Windows 安装包、Windows 和 Linux 核心回归及 Chromium 检查。安装包公开下载和 SHA-256 校验通过。[发布验收 CI](https://github.com/zong-technology/ECO/actions/runs/47073995273)
- `PYTHONTZPATH='' python -m unittest discover -s tests -v` 在 Cloud Linux 通过 34 项测试，新增安装版浏览器入口测试，使用真实环回服务验证启动后打开正确端口。语音 API 回归覆盖正常入库、禁用工具和自动记忆、私密转写拒绝及普通聊天。
- `python -m tests.browser_smoke` 验证了默认关闭、逐条授权、跨标签页撤销后刷新旧提议、重新开启后仍无法批准旧提议及普通聊天可继续。桌面和 390px 权限界面均已截图检查。
- 周期提醒和会话切换修复已通过 Windows、Linux 和 Chromium 检查。周期计算使用打包的 IANA 时区数据验证了夏令时切换和错过期次合并。[周期提醒 CI](https://github.com/zong-technology/ECO/actions/runs/46608792095)
- 周期提醒经过 API、并发 SQLite 写入和独立进程备份恢复验证，涵盖暂停恢复、取消保留待办、旧确认拦截、每期单次排队、免打扰、无效设置拒绝及旧表迁移。Chromium 覆盖桌面和 390px 界面中的周期设置与提醒操作。
- Chromium 延迟新会话创建请求，验证创建完成前发送按钮禁用，随后消息及待办提议进入新会话。
- 待办工具使用合成供应商验证了流式片段组装、普通响应、默认关闭、刷新和重新打开存储后仍可审批、拒绝、并发审批去重、跨站及跨会话拦截、无效参数和断流。模型拒绝工具时，重试可恢复普通文本对话。Chromium 验证桌面和 390px 界面中的审核卡与操作审计。
- 独立进程测试验证后台日志、同数据目录重复启动被拒绝、原服务继续可用以及进程退出后重新启动。Windows CI 使用真实任务计划程序验证了临时任务的登录触发器配置、手动启动、暂停、恢复、待办读回和保留数据的卸载。[CI 运行记录](https://github.com/zong-technology/ECO/actions/runs/46572855173)
- 使用合成的中英文对话验证上下文中的记忆排序。具体词组优先于零散匹配，常见问法不产生弱相关召回。关闭记忆或共享时不注入，私密、停用和删除的数据不出现在模型请求的记忆段。
- `python -m tests.browser_smoke` 在 Linux Chromium 通过。用环回 HTTP 合成模型验证了配置、流式显示、上游取消、重试、会话恢复、记忆管理、个性与状态页面，以及 390px 窄屏浅色界面。
- 独立进程回归测试通过 `python -m eco` 验证重启及将备份恢复到不同目录，覆盖会话、记忆、个性和可用于探测模拟供应商的加密凭证。Windows 和 Linux 的核心 CI 都执行此测试。Python 编译及 JavaScript 语法检查通过。
- 待办经过 API 和 Chromium 验证，涵盖日期排序、重开、删除、无需供应商，以及进程重启和备份后的状态恢复。还用上一版 Alpha 创建的 SQLite 数据验证升级，保留历史会话和个性设置。
- 本机提醒经过 API 和 Chromium 验证，涵盖本地时区与 UTC 转换、无时区输入拒绝、暂停与恢复、确认后不重复、编辑和重开后再次提醒，以及旧任务表迁移。后台调度通过 Chromium 中的合成 Notification API 和快速调度间隔验证 SSE 推送、明确授权后请求权限、后台显示及不重复；单元测试覆盖全局暂停、免打扰保留及结束后继续领取。
- 免打扰设置经过 API、Chromium 和独立进程恢复验证，涵盖本地时段保存、暂停开关、到期提醒静默和静默关闭后继续显示。
- Chromium 模拟浏览器音源测试覆盖中英文选择、长回复分段、手动停止、切换页面取消、语音错误、缺少本地音源和不支持浏览器。Cloud 原生 Chromium 未返回本地音源，实际音频待设备验证。
- Chromium 语音识别回归覆盖显式下载、失败重试、草稿保留、麦克风权限拒绝、朗读与识别互斥、后台取消、过期回调与仅有云端识别 API 的文字备用。Cloud 原生 Chromium 成功安装英语语音包，并启动设备端识别。合成音轨验证未得到转写文本，普通话和英语的真实麦克风识别仍待实机验收。
- 连续语音 Chromium 回归使用合成模型和模拟语音，覆盖明确启动、忽略非最终转写、完整的交替轮次、生成及朗读打断、手动恢复、拒绝麦克风、后台停止、无本地音源的处理和文字草稿回退。检查了桌面和 390px 界面。
- 全息形象经 Chromium 实际绘制验证。测试比较画布帧，覆盖拖动与键盘旋转、开始朗读回调、减少动态效果、关闭后退出、无画布时的静态回退。已核对深色桌面和 390px 浅色界面。
- 发布标签通过 GitHub Windows 安装包验收、Linux 和 Windows 各 34 项核心测试，以及 Chromium 界面回归。安装包通过开始菜单、独立启动、环回及同源保护、全息资源读取、重装后读回带 IANA 时区的周期待办、卸载保留资料检查。发布后从公开链接下载两个附件，`sha256sum --check SHA256SUMS.txt` 核验通过。[发布验收 CI](https://github.com/zong-technology/ECO/actions/runs/46933418140)
- Cloud 原生 Chromium 可调用设备端识别 API，英语语音包可下载，浏览器未返回本地音源。完整语音链路需在具有匹配语音包、麦克风和本地音源的设备验收。
- 本轮并行实施打包和安装回归，主模型及推理等级未切换。

## 待验证与限制

- 云环境未提供真实模型供应商密钥。真实 AI API、供应商兼容性和用户设备验收仍待完成。安装测试版尚未代码签名。
- 本机对话工具目前可提议新增待办。真实模型的 `tool_calls` 联调以及更多授权操作和主动任务仍待推进。
- 关闭权限可撤销本机提议及其执行权。已发送给模型供应商的请求可能继续返回。
- 本分支的解密密钥需独立备份，Windows DPAPI 尚待实测。长期记忆使用英文整词及中文二、三字片段倒排检索和加权排序，同义表述、自动识别和敏感检测存在漏检可能。
- Windows 实机登录触发和系统通知待验收。登录前运行的 Windows 系统服务、完整主动服务、同时听说和自动打断、语音供应商配置、原生移动端、硬件、完整自主任务及正式 DeskBox 联动待开发。
- 本机后台调度依赖 Aveia 进程持续运行且浏览器页面仍有授权的 SSE 订阅；关闭浏览器或服务时不会唤醒设备，事项在下次打开时可见。免打扰使用服务主机本地时钟，与浏览器显示时区相同仅适用于通常的本机部署。

## 后续功能验收

先按文首队列完成安装验收。在 Windows 实机验证计划任务的登录触发、通知、数据目录权限和备份恢复。使用经用户授权的模型验收真实聊天与工具提议。在具备本地语音包、麦克风和音源的设备验收交替语音，再推进同时听说及自动打断。P5 按草案准备模拟服务，正式契约与 DeskBox 共同评审。[通信协议规范](INTERFACE_SPEC.md)
