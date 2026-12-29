import SwiftUI
#if AVEIA_APNS
import UIKit
import UserNotifications

@MainActor
final class PushDelegate: NSObject, UIApplicationDelegate, ObservableObject {
    @Published private(set) var status = "尚未请求注册"
    @Published private(set) var pending = false

    func request() {
        guard !pending else { return }
        pending = true
        status = "等待通知授权"
        Task {
            do {
                let granted = try await UNUserNotificationCenter.current()
                    .requestAuthorization(options: [.alert, .sound, .badge])
                guard granted else {
                    finish("通知权限未获批准")
                    return
                }
                status = "正在注册 APNs"
                UIApplication.shared.registerForRemoteNotifications()
            } catch {
                finish("通知授权请求失败")
            }
        }
    }

    private func finish(_ message: String) {
        status = message
        pending = false
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        finish("APNs 已注册，令牌未保存或上传")
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        finish("APNs 注册失败")
    }
}
#endif

struct PushPanel: View {
    #if AVEIA_APNS
    @EnvironmentObject private var push: PushDelegate
    #endif

    var body: some View {
        #if AVEIA_APNS
        VStack {
            Text("仅测试注册，未连接推送服务端。")
            Text(push.status)
            Button("请求通知权限并注册") { push.request() }
                .disabled(push.pending)
        }
        #else
        Text("推送未启用。此版本不会请求通知权限或注册 APNs。")
        #endif
    }
}
