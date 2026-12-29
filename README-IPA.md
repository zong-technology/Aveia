# Aveia 未签名 IPA — 构建与自行签名

## 为什么这里没有现成 .ipa
本地是 Linux，无 Xcode / iPhoneOS SDK；有 clang + ld64.lld 但没有 Apple SDK 的
UIKit/WebKit/SwiftUI 链接存根，无法在此真正编译可运行的 iOS arm64 应用。
不伪造占位二进制 IPA。本包是 CI 就绪源码，推到 GitHub 后一次运行即出真 IPA。

## 内容
- `AveiaApp/AveiaApp.swift`：SwiftUI + WKWebView 壳，加载包内 `web/` 的 Aveia PWA 壳资产。
  诚实口径：壳/演示版——完整版移动资产（Codex 7edbd88，240/240 模拟）只有报告落盘，
  前端包未到件；到件后替换 `AveiaApp/web/` 即可，不收集/不存凭据。
- `AveiaApp/Info.plist`：Bundle ID `com.aveia.mobile`，最低 iOS 17，iPhone。
- `tools/build-unsigned-ipa.sh`：macOS+Xcode 上 swiftc 编译 arm64、组装
  `Payload/Aveia.app`、打包未签名 IPA 并校验架构（模式同 DeskBox 的
  tools/build-ios-unsigned-ipa.sh）。
- `.github/workflows/aveia-unsigned-ipa.yml`：macos-latest 手动触发，产物
  artifact `Aveia-unsigned-iphone-ipa`（含 SHA256SUMS.txt）。

## 出 IPA 的确切步骤（二选一）
1. GitHub：把本包内容推到有写权限的仓库分支 → Actions →
   「Aveia unsigned iPhone IPA」→ Run workflow → 下载 artifact 里的
   `Aveia-unsigned.ipa`。
2. 本地 Mac（装 Xcode）：`bash tools/build-unsigned-ipa.sh` →
   `dist/Aveia-unsigned.ipa`。

## 你自行签名安装
用你自己的签名工具/证书对 `Aveia-unsigned.ipa` 重签名后安装；
保持 Bundle ID 与签名团队一致可覆盖安装。未签名包不能直接装 iPhone。
真机运行、网关配对、完整版资产替换均待后续验收；CI 通过 ≠ 实机/最终发布。
