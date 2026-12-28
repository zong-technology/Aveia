# Aveia iPhone 授权终端

这是独立的网页 App。手机负责查看设备、核对配对码、批准配对和吊销凭据。业务数据操作在 Aveia Cloud 或 Home Node 执行。Windows 桌面版继续使用本机服务，不向手机开放文件核验、模型密钥、会话或工具权限。

## 使用前提

- 桌面版「系统设置 → 查看手机端与添加步骤」打开本机 `/mobile/` 预览。环回 HTTP 不能登录，手机访问自己的 localhost 也到不了电脑。不要转发桌面 API。
- 真正配对需要管理员提供手机可达、证书受信任的 HTTPS 网关、该网关的账户和本版 `/mobile/` 路由。确认域名和证书后再输入密码。没有这样的地址时只能预览。
- 在 iPhone Safari 打开上述页面，点「共享」或从页面菜单进入「共享」，选择「添加到主屏幕」。如出现「作为网页 App 打开」请开启，再点「添加」。从图标启动后登录。入口缺失可在共享菜单底部「编辑操作」中查找。[Apple 使用手册](https://support.apple.com/zh-cn/guide/iphone/iphea86e5236/ios)

## 授权和吊销

1. 在已配置的家庭主机上运行 `python -m home_node --pair`。配置由 Cloud 的 `HOME_NODE.md` 说明。需要网关使用 remote 存储模式才能连接家庭节点，节点主动连接 `wss://<网关>/ws/v1/home-node`，令牌保存在主机专用私有文件。每个账户同时只能连接一个家庭节点。
2. 在 5 分钟内输入本人设备显示的 8 位十六进制码。点「核对授权」，确认账户、域名和配对码，再点「批准配对」。网关在批准后才返回设备名称和类型，码也可来自交互设备。切勿批准他人转发的码。设备将获得相应的节点数据处理或终端权限。
3. 核对列表中的设备名称、类型和编号末 8 位。成功配对后在主机上运行 `python -m home_node`，再「刷新状态」。只有状态中的在线节点编号与未吊销记录匹配时才显示在线。网络中断时先查设备列表，页面不会自动重发授权。
4. 如需撤销，点设备旁的「吊销」，核对完整编号，再确认。旧凭据失效，恢复需要重新配对。用完请点「退出登录」。页面刷新会丢弃内存中的会话，服务端令牌仍可能有效至过期。退出时如果未收到服务端回执，页面会提示核对。

## 网关集成边界

本仓库提供独立的 FastAPI 静态路由。现有 Cloud 默认不含此入口。在两个源码根目录均可导入的隔离环境中，组装方式与联调脚本一致。

```python
from backend.main import create_app  # Aveia Cloud
from eco.mobile import router

app = create_app()
app.include_router(router)
```

仅静态资源来自 Aveia。不得在网关中挂载 `eco.api.create_app()`。保持 Cloud 原有的来源检查、HTTPS、WSS、鉴权和限流。网关须由可信主体独占，路径范围不能隔离同源脚本。手机使用同源 `/api/v1/` 下的 `health`、`auth`、`auth/logout`、`devices`、`home-node/status`、`devices/pair/approve` 和 `devices/{id}`。不要把会话、配对码或密码放在 URL 和日志中。前端只展示授权功能，Cloud 的用户 Bearer 仍有原账户权限，服务端没有单独签发手机专用窄权限票据。建议用普通成员账户。

Service Worker 仅在 HTTPS 安全上下文注册。安装时一次性预缓存六个公开资源，读取优先使用该版本缓存，缺失时联网。更新随新 Worker 激活，关闭旧窗口再重开。只清理本入口的旧缓存。授权、查询参数、跨源、非 GET 和业务请求不进离线壳。页面在前台轮询状态，断线后退避重连。失去连接时禁止配对和吊销，离线启动仅有界面与说明。浏览器可能清理缓存，首次使用和清理后须联网。无后台常驻、Web Push、音视频采集和文件访问。

## 本地验证

- `python -m unittest tests.test_mobile -v` 使用临时目录和 FastAPI 测试客户端，不依赖 Cloud。更改壳文件后按测试给出的预期值更新 `sw.js` 的 CACHE 后缀，避免旧版本一直命中。
- 可选 Linux 联调 `python -m tests.mobile_smoke` 需 Python 3.12、项目依赖与 Playwright、Chromium、openssl、NSS certutil。将兼容的 Aveia Cloud 源码根目录加入 `PYTHONPATH`，确保可导入 Cloud 的网关和 Home Node 依赖。本轮在 Aveia 环境另加 Cloud 锁定的 Pillow、psutil、websockets 和 python-multipart，使用 SQLite。可通过 `ECO_CHROMIUM` 指定本机 Chromium，`ECO_SCREENSHOTS` 指定截图目录。使用短且非链接的临时目录，浏览器套接字受路径长度限制。
- 联调只用临时网关、测试账户、独立节点和测试证书，模拟回执丢失与会话失效。测试证书仅供本次进程与临时 NSS 库使用。浏览器截图为 Linux Chromium 触控视口，需另验 iPhone Safari、主屏幕启动、权限、锁屏和切网。无原生安装包或上架记录。
