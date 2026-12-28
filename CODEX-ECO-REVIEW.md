# ECO 累积补丁 v6 独立审查

2026-12-26 · L3 · 历史隔离审查 · 单个 Codex 会话执行

下文保留 v6 当次输入和 56 项测试的原始口径。独立分支 `ae789b3` 后续基线为 66 项。最新改动、证据和未验证范围见[当前开发状态](docs/PROJECT_STATE.md)。

**补丁能干净应用，原版不宜直接采用。** 原版破坏了异目录恢复，迁移时可能删除仍需使用的旧密钥。文件实际包含凭证密钥分离及记忆分页全扫，未实现任务描述中的新增脱敏和倒排索引。本轮在同一隔离克隆中补齐两项能力并修复已复现问题。Linux 回归通过，Windows 仍待验收。

## 输入与应用证据

- 分支 `feat/eco-embodiment-v1`，起始工作区干净。基线 `4ec114d72e3be764fe3eb2ed152e71c76f196bad`，与本地记录的 `origin/feat/eco-embodiment-v1` 一致。没有刷新远端、提交、推送或合并。
- 指定文件 `~/workspace/eco-takeover-audit/patch-preservation-20261226/cumulative-v6-eco.diff`，6,461 字节。SHA-256 为 `c4a471f84ec13872198b37e3501a720ebc0d6c93a1efed2103e623a421b0680f`，与同目录清单相符。未替换补丁或修改归档。
- `git apply --check` 及 `git apply --verbose` 均成功，两个文件均报告 cleanly，无偏移或手工合并。原补丁为 +102 / −19。应用后反向检查成功，`eco/memory.py` 和 `eco/security.py` 的 Git 对象前缀分别为 `3cb3c19` 和 `ceee5ba`，与补丁一致。
- 额外的 `--index --check` 首次在原克隆提示两文件与索引不符。应用前工作树哈希实际与索引完全一致。在相同 HEAD 的导出副本上，用临时索引执行 `git read-tree HEAD`、`git update-index --refresh`、`git apply --index --check` 通过。原克隆未暂存。

## 实测结果

Linux，Python 3.12.3，SQLite 3.45.1，按 `requirements.txt` 安装。基线用 HEAD 导出副本，原补丁先跑未改动的测试，最后在修复工作区运行。所有数据、凭证、供应商、语音和设备均为合成或模拟。CLI 和浏览器测试使用真实环回 HTTP。

| 测试对象 | 通过 | 失败 | 错误 | 跳过 | 时间 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线原套件 | 42 | 0 | 0 | 0 | 50.422 s |
| 仅应用 v6，原套件 | 41 | 0 | 1 | 0 | 52.319 s |
| 修复版，原套件及 14 项新增测试 | 56 | 0 | 0 | 0 | 69.639 s |

唯一原套件报错在 `tests/test_cli_recovery.py:279` 的 `test_restart_and_restore_local_data_and_credentials`。备份恢复到新目录后，供应商探测返回 HTTP 400，触发 `httpx.HTTPStatusError`。同目录重启成功。未放宽原有断言。

- 原补丁及修复版的 `tests.browser_smoke`、`tests.display_smoke` 均通过。使用 Playwright 1.62.0 与本机已有的 Chromium Headless Shell 1259。未下载浏览器。
- 在原补丁副本另跑新增 14 项，unittest 报 14 次断言失败和 3 次错误，包含子测试及缺少新索引接口的错误。此结果不计入原套件，也不代表 17 个独立缺陷。
- `python -m compileall -q eco tests`、`python -m pip check`、`git diff --check` 通过。Starlette 对 TestClient 使用 httpx 给出弃用警告。
- 首次受限沙箱运行不能监听环回，已终止挂起进程。首次浏览器尝试因环境浏览器缺少 WebGL 启动策略退出。核心套件在允许环回的环境中完整复跑。冒烟测试使用标准本地 Chromium 复跑。测试日志留在本克隆的 `review-baseline.log`、`review-v6.log`、`review-fixed.log`、`review-red-final.log`、`review-v6-local-smoke.log`、`review-fixed-smoke.log`，均被 Git 忽略。

## 发现与修复

### 高 · v6 引入凭证恢复回归和迁移丢失风险

v6 以数据目录绝对路径计算密钥位置，复制到新路径便会生成新密钥。已有外部密钥与旧文件冲突时也会删除旧文件，损坏的旧文件在 Fernet 校验之前就可能被删。Windows 默认密钥路径还落在默认数据目录之内。

`eco/store.py` 和 `eco/security.py` 改用数据库内的随机标识定位独立密钥。首次迁移识别原同目录文件、v6 路径及其备用位置。先验证密钥和现有凭证解密，再回读新文件，待数据库提交后清理匹配的旧文件。发现冲突、密文缺钥或嵌套目录时停止。Unix 验证了目录 0700、文件 0600。新增回归覆盖冲突、无效密钥、写入失败、重开、路径迁移与实例隔离。

**备份要求已改变。** 同一密钥库下恢复到新数据目录已验证。完整离线备份须分别保留数据和密钥目录，具体路径见 [README](README.md)。旧版 v6 若已移动目录且没有原密钥，无法从密文恢复。Windows 使用当前用户 DPAPI 的代码及两份 PowerShell 验收脚本仅经静态检查。

### 高 · 既有外发过滤缺口，v6 扩大可召回范围

原逻辑只在当前输入及历史中匹配长度至少 8 的当前供应商密钥。手动记忆、其他供应商凭证和个性字段缺少同等保护。先存入两条含合成凭证的记忆，再配置两家模型并开启记忆共享。以 `orchid` 查询，检查 `Core.prepare` 得到的消息，原版选中 2 条且包含 2 个凭证，修复后均为 0。另有模拟传输层断言检查实际请求正文。

`eco/core.py` 将当前输入、重试、历史、候选记忆及个性字段与已配置凭证核对。历史与记忆按条排除，输入和个性命中时拒绝发送。`eco/memory.py` 对规则检测做 NFKC 规范化，补充 Bearer、中文紧邻数字和分段手机号。识别到的敏感记忆标为私密或排除，自动候选和连续语音复用规则。已有私密正文、导出及审计边界保持原有用途。

### 中 · v6 分页重复，缺少倒排索引

v6 每次以新连接取 500 条，再合并全部候选并分词。构造 1,002 行，在第一页返回后插入新行，原版返回的 ID 为 `[502, 502, 0]`。相同用例修复后为 `[502, 0]`。在语料不变时，原补丁可以召回被原先 1,000 条上限截掉的旧记录。

新增 SQLite 表 `memory_terms(term, memory_id)`，首次建表同事务回填。编辑、替换、停用、私密切换同步重建该条词项，删除由外键级联。单条 SQL 取唯一候选，复核活动状态、私密级别、正文和凭证，保留中英文分词、权重、重要性、置信度和时间同分顺序。使用 `json_each` 传递长查询词集。查询计划显示按词项主键和记忆 ID 查找。上述用例只需对查询和两个候选分词。另测回滚、重启、过时标签、全角字符、长查询及与全量排序的对照。

## 复跑与限制

在已装依赖的隔离克隆中执行以下命令。浏览器测试需设置 `ECO_CHROMIUM` 指向已有可执行文件。

```bash
source .venv/bin/activate
mkdir -p .venv/tmp
export TMPDIR="$PWD/.venv/tmp" ECO_KEY_DIR="$PWD/.venv/test-keys" PYTHONTZPATH=''
python -m unittest discover -s tests -v
python -m tests.browser_smoke
python -m tests.display_smoke
python -m compileall -q eco tests
git diff --check
```

- 过滤针对上下文外发。普通手动文字仍可能向授权模型发送用户输入的未配置敏感信息。规则可能误判或漏检，尤其是短凭证和变形文本。本地历史、手动记忆和导出保留原文，未做全库抹除。
- 索引依赖 SQLite JSON 支持和 ECO 写入路径。首次回填需要写锁，宽泛查询仍可能命中大量行。未验证外部 SQL 写入、旧版本混写或生产规模性能。
- 未运行 Windows 安装、卸载、计划任务、DPAPI、真实模型或实体设备。下一步应在隔离 Windows 账户验证旧库升级、同用户恢复和卸载后保留独立密钥。
