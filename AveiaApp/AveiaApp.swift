import SwiftUI
import Foundation
import Security
import UIKit

struct Profile: Codable {
    var endpoint = ""
    var model = ""
    var token = ""

    var url: URL? {
        guard let parts = URLComponents(string: endpoint),
              parts.scheme?.lowercased() == "https", parts.host?.isEmpty == false,
              parts.user == nil, parts.password == nil, parts.query == nil,
              parts.fragment == nil, !model.isEmpty, !token.isEmpty,
              !token.contains(where: { $0.isWhitespace || !$0.isASCII })
        else { return nil }
        return parts.url
    }
}

enum Failure: Error {
    case storage, invalid, response
}

enum Vault {
    case chat, gateway

    private var query: [String: Any] { [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: self == .gateway ? "com.aveia.app.gateway" : "com.aveia.app.chat",
        kSecAttrAccount as String: "provider"
    ] }

    func read() throws -> Profile? {
        var request = query
        request[kSecReturnData as String] = true
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw Failure.storage }
        return try JSONDecoder().decode(Profile.self, from: data)
    }

    func save(_ profile: Profile?) throws {
        guard let profile = profile else {
            let status = SecItemDelete(query as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw Failure.storage }
            return
        }
        guard profile.url != nil else { throw Failure.invalid }
        let fields: [String: Any] = [
            kSecValueData as String: try JSONEncoder().encode(profile),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        ]
        var status = SecItemUpdate(query as CFDictionary, fields as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(query.merging(fields) { _, new in new } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw Failure.storage }
    }
}

struct Message: Codable {
    let role: String
    let content: String
}

final class Chat: NSObject, URLSessionTaskDelegate {
    struct Request: Encodable {
        let model: String
        let messages: [Message]
    }
    struct Reply: Decodable {
        struct Choice: Decodable { let message: Message }
        let choices: [Choice]
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func answer(_ history: [Message], using profile: Profile) async throws -> String {
        guard let url = profile.url else { throw Failure.invalid }
        var request = URLRequest(url: url, timeoutInterval: 30)
        request.httpMethod = "POST"
        request.setValue("Bearer \(profile.token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(Request(model: profile.model,
                                                           messages: Array(history.suffix(11))))
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil
        config.timeoutIntervalForResource = 45
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        let (bytes, response) = try await session.bytes(for: request)
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode)
        else { throw Failure.response }
        var data = Data()
        for try await byte in bytes {
            guard data.count < 1_048_576 else { throw Failure.response }
            data.append(byte)
        }
        let reply = try JSONDecoder().decode(Reply.self, from: data)
        guard let message = reply.choices.first?.message, message.role == "assistant",
              !message.content.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        else { throw Failure.response }
        return message.content
    }
}

@main
struct AveiaApp: App {
    #if AVEIA_APNS
    @UIApplicationDelegateAdaptor(PushDelegate.self) private var push
    #endif
    var body: some Scene { WindowGroup { ArthurHome() } }
}

struct Hologram: View {
    let busy: Bool
    @Environment(\.accessibilityReduceMotion) private var reduced

    let online: Bool
    let avatar: String
    let flat: Bool
    @State private var angle = 0.0
    @GestureState private var drag = 0.0

    @State private var zoom: CGFloat = 1
    @GestureState private var pinch: CGFloat = 1

    private func bounded(_ value: CGFloat) -> CGFloat {
        min(1.5, max(0.65, value))
    }

    var body: some View {
        Group {
            if reduced || flat {
                HStack {
                    Text(online ? "联网" : "离线")
                    Image(systemName: avatar).font(.largeTitle)
                    Text(busy ? "请求中" : "待命")
                }
            } else {
                TimelineView(.animation(minimumInterval: 1.0 / 24)) { frame in
                    let phase = frame.date.timeIntervalSinceReferenceDate * (busy ? 0.9 : 0.18)
                    orbit(phase + angle + drag)
                        .scaleEffect(bounded(zoom * pinch))
                }
                .contentShape(Rectangle())
                .simultaneousGesture(MagnificationGesture()
                    .updating($pinch) { value, state, _ in state = value }
                    .onEnded { zoom = bounded(zoom * $0) })
                .onTapGesture(count: 2) { zoom = 1 }
                .accessibilityHint("双指缩放，轻点两次恢复大小")
                .gesture(DragGesture()
                    .updating($drag) { value, state, _ in
                        state = Double(value.translation.width) / 60
                    }
                    .onEnded { angle += Double($0.translation.width) / 60 })
            }
        }
        .frame(maxWidth: .infinity).frame(height: reduced || flat ? 112 : 172)
        .accessibilityLabel(busy ? "Jarvis 正在思考" : "Jarvis 待命")
    }
}

extension Hologram {
    private func orbit(_ phase: Double) -> some View {
        ZStack {
            ForEach(0..<7, id: \.self) { index in
                Circle().stroke(.cyan.opacity(0.65), lineWidth: 1.4)
                    .frame(width: 90, height: 90)
                    .rotation3DEffect(.degrees(64), axis: (x: 1, y: 0, z: 0))
                    .rotationEffect(.radians(phase + Double(index) * 0.45))
            }
            Image(systemName: avatar).font(.title).shadow(color: .cyan, radius: 6)
            ForEach(0..<2, id: \.self) { index in
                let t = phase + Double(index) * .pi
                Text(index == 0 ? (online ? "联网" : "离线") : (busy ? "请求中" : "待命"))
                    .font(.caption).padding(5).background(.regularMaterial, in: Capsule())
                    .offset(x: CGFloat(78 * cos(t)), y: CGFloat(40 * sin(t)))
            }
        }
    }
}

@MainActor
struct Dashboard: View {
    var mode: Feature = .chat
    @Environment(\.dismiss) private var dismiss
    @AppStorage("offline.v1") private var archive = Data()
    @AppStorage("violet") private var violet = false
    @AppStorage("avatar") private var avatar = "sparkles"
    @AppStorage("flat") private var flat = false
    @State private var restored = false
    @State private var online = false
    @State private var editing = false
    @State private var draft = ""
    @State private var history: [Message] = []
    @State private var pending: Task<Void, Never>?
    @State private var notice = ""

    var body: some View {
        NavigationStack {
            VStack {
                if mode == .hologram { SpatialStage(busy: pending != nil, online: online, avatar: avatar, flat: flat) }
                if !online { Text("本机保留最近 20 轮离线对话").font(.caption) }
                if mode != .offline { Toggle("联网 AI（切换清空对话）", isOn: $online)
                    .disabled(pending != nil)
                    .onChange(of: online) { _ in reset() } }
                Text(online ? "发送时将最近 11 条消息交给所配置的服务。" : "离线模式 · 输入「时间」或「日期」")
                    .font(.footnote).foregroundColor(.secondary)
                ScrollViewReader { reader in
                    ScrollView {
                        LazyVStack(spacing: 12) {
                            ForEach(history.indices, id: \.self) { i in
                                let mine = history[i].role == "user"
                                Text(verbatim: history[i].content)
                                    .textSelection(.enabled).padding(12)
                                    .background(mine ? (violet ? Color.purple : Color.cyan).opacity(0.22) : Color.white.opacity(0.1),
                                                in: RoundedRectangle(cornerRadius: 16))
                                    .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
                                    .id(i)
                            }
                        }
                    }
                    .onChange(of: archive) { _ in
                        if !history.isEmpty { reader.scrollTo(history.count - 1, anchor: .bottom) }
                    }
                    .onChange(of: history.count) { count in
                        if count > 0 { reader.scrollTo(count - 1, anchor: .bottom) }
                    }
                }
                if clean.count > 4000 { Text("最多 4000 个字符").font(.footnote) }
                if !notice.isEmpty { Text(notice).font(.footnote).foregroundColor(.orange) }
                HStack {
                    TextField("输入消息", text: $draft, axis: .vertical)
                        .lineLimit(1...4).textFieldStyle(.roundedBorder)
                        .disabled(pending != nil)
                    if pending != nil {
                        Button("停止", action: cancelRequest)
                    } else {
                        Button("发送", action: send)
                            .disabled(clean.isEmpty || clean.count > 4000)
                    }
                }
            }
            .padding().background(Color(red: 0.02, green: 0.06, blue: 0.12))
            .navigationTitle(mode.rawValue).navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) { HStack { Button("返回") { dismiss() }; Button("清空", action: reset) } }
                ToolbarItem(placement: .navigationBarTrailing) { Button("配置") { editing = true } }
            }
            .sheet(isPresented: $editing) { Settings { online = false; reset() } }
        }
        .onDisappear { cancelRequest() }
        .preferredColorScheme(.dark).tint(violet ? Color.purple : Color.cyan)
        .onAppear {
            guard !restored else { return }
            restored = true
            guard !archive.isEmpty else { return }
            do { history = try JSONDecoder().decode([Message].self, from: archive) }
            catch { notice = "无法恢复离线记录，可清空后重试。" }
        }
    }

    private var clean: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func cancelRequest() {
        guard let request = pending else { return }
        request.cancel()
        pending = nil
        if history.last?.role == "user" { draft = history.removeLast().content }
        notice = "已取消请求。"
    }

    private func reset() {
        pending?.cancel()
        pending = nil
        archive = Data()
        history = []
        draft = ""
        notice = ""
    }

    private func send() {
        let prompt = clean
        guard pending == nil, !prompt.isEmpty, prompt.count <= 4000 else { return }
        draft = ""
        notice = ""
        history.append(Message(role: "user", content: prompt))
        guard online else {
            let answer: String
            switch prompt.lowercased() {
            case "时间", "time": answer = Date.now.formatted(date: .omitted, time: .shortened)
            case "日期", "date": answer = Date.now.formatted(date: .complete, time: .omitted)
            default: answer = "当前离线，仅支持时间和日期。使用 AI 请先配置服务并开启联网。"
            }
            history.append(Message(role: "assistant", content: answer))
            history = Array(history.suffix(40))
            do { archive = try JSONEncoder().encode(history) }
            catch { notice = "未能保存离线对话。" }
            return
        }
        pending = Task { @MainActor in
            defer { if !Task.isCancelled { pending = nil } }
            do {
                try Task.checkCancellation()
                guard let profile = try Vault.chat.read() else { throw Failure.invalid }
                let answer = try await Chat().answer(history, using: profile)
                try Task.checkCancellation()
                history.append(Message(role: "assistant", content: answer))
            } catch {
                guard !Task.isCancelled else { return }
                history.removeLast()
                draft = prompt
                notice = (error as? URLError)?.code == .timedOut
                    ? "请求超时，请重试。"
                    : "请求失败，请检查网络、地址、模型和密钥后重试。"
            }
        }
    }
}

struct Settings: View {
    var section: Feature? = nil
    private var gateway: Bool { section == .gateway }
    private var vault: Vault { gateway ? .gateway : .chat }
    @AppStorage("violet") private var violet = false
    @AppStorage("avatar") private var avatar = "sparkles"
    @AppStorage("flat") private var flat = false
    let saved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var profile = Profile()
    @State private var warning = ""

    var body: some View {
        NavigationStack {
            Form {
                if section != .model && !gateway {
                    Section("外观（自动保存）") {
                        Toggle("紫色主题", isOn: $violet)
                        Toggle("静态 2D", isOn: $flat)
                        Picker("头像", selection: $avatar) {
                            Text("星光").tag("sparkles")
                            Text("月亮").tag("moon.fill")
                            Text("太阳").tag("sun.max.fill")
                        }
                        Button("恢复默认外观") {
                            violet = false
                            avatar = "sparkles"
                            flat = false
                        }
                    }
                }
                if section != .theme {
                    Section(gateway ? "本机配置 · 未连接" : "OpenAI 兼容服务") {
                        TextField(gateway ? "网关 HTTPS 地址" : "完整 HTTPS 地址（含 /v1/chat/completions）", text: $profile.endpoint)
                            .keyboardType(.URL)
                        TextField("模型名称", text: $profile.model)
                        SecureField("API 密钥", text: $profile.token)
                    }
                    Text(gateway ? "仅保存到本机钥匙串，不连接网关，不用于聊天。地址不能包含账号、查询或片段。" : "仅使用可信地址。保存或删除配置会清空当前对话并切换到离线。切换联网状态也会清空对话。")
                    if !warning.isEmpty { Text(warning).foregroundColor(.orange) }
                    Button("保存到本机钥匙串") { update(profile) }.disabled(profile.url == nil)
                    Button("删除本机配置", role: .destructive) { update(nil) }
                }
            }
            .textInputAutocapitalization(.never).autocorrectionDisabled()
            .navigationTitle(section?.rawValue ?? "服务配置")
            .toolbar { Button("取消") { dismiss() } }
            .onAppear {
                guard section != .theme else { return }
                do { profile = try vault.read() ?? Profile() }
                catch { warning = "无法读取钥匙串。" }
            }
        }
    }

    private func update(_ value: Profile?) {
        do {
            try vault.save(value)
            if !gateway { saved() }
            dismiss()
        } catch { warning = "无法更新钥匙串。" }
    }
}

enum Feature: String, CaseIterable, Identifiable {
    case chat = "聊天"
    case voice = "语音"
    case image = "图像识别"
    case files = "文件"
    case reminders = "任务与提醒"
    case memory = "记忆"
    case calendar = "日历"
    case notes = "笔记"
    case projects = "项目中心"
    case device = "设备状态"
    case engineering = "工程助手"
    case translation = "截图翻译"
    case gateway = "Cloud 网关"
    case model = "模型设置"
    case team = "团队群组"
    case sync = "文件同步"
    case widgets = "小组件"
    case theme = "主题与头像"
    case offline = "离线"
    case push = "推送"
    case hologram = "全息聊天"

    var id: String { rawValue }
    enum Screen: String {
        case conversation = "基础版"
        case preferences = "设置"
        case documents = "本机文本"
        case status = "本机快照"
        case diagnostics = "本机日志分析"
        case glossary = "手动输入 · 离线词典"
        case permissions = "本机识别原型"
        case organizer = "仅本机"
        case prototype = "原型"
        case gateway = "仅配置 · 未连接"
        case manifest = "本机清单 · 未同步"
        case inactive = "未启用"
    }

    var screen: Screen {
        switch self {
        case .chat, .offline: return .conversation
        case .model, .theme: return .preferences
        case .notes, .reminders, .calendar, .memory, .projects, .team: return .organizer
        case .files: return .documents
        case .device: return .status
        case .engineering: return .diagnostics
        case .translation: return .glossary
        case .voice, .image: return .permissions
        case .hologram: return .prototype
        case .gateway: return .gateway
        case .sync: return .manifest
        case .widgets, .push: return .inactive
        }
    }
}

struct ArthurHome: View {
    @AppStorage("offline.v1") private var archive = Data()
    @State private var selected: Feature?
    var body: some View {
        NavigationStack {
            ZStack {
                LinearGradient(colors:[Color(red:0.01,green:0.03,blue:0.10),Color(red:0.02,green:0.12,blue:0.22),Color.black],startPoint:.top,endPoint:.bottom).ignoresSafeArea()
                ScrollView {
                    VStack(spacing:18) {
                        HStack { VStack(alignment:.leading){Text("Aveia").font(.largeTitle.bold()).foregroundColor(.white);Text("全息智能中枢").font(.caption).foregroundColor(.cyan)}; Spacer(); Image(systemName:"sparkles").foregroundColor(.cyan).font(.title2) }
                        Hologram(busy:false,online:false,avatar:"sparkles",flat:false)
                            .background(RoundedRectangle(cornerRadius:28).fill(.white.opacity(0.06)).overlay(RoundedRectangle(cornerRadius:28).stroke(.cyan.opacity(0.35))))
                        Button{selected = .hologram} label:{HStack{Image(systemName:"waveform");Text("开始全息对话").bold();Spacer();Image(systemName:"arrow.right")}.padding().foregroundColor(.black).background(Capsule().fill(.cyan))}
                        LazyVGrid(columns:[GridItem(.flexible()),GridItem(.flexible()),GridItem(.flexible())],spacing:12){
                            ForEach(Feature.allCases){feature in
                                Button{selected=feature} label:{VStack(spacing:8){Image(systemName:"circle.hexagongrid.fill").foregroundColor(.cyan);Text(feature.rawValue).font(.caption).foregroundColor(.white).multilineTextAlignment(.center)}.frame(maxWidth:.infinity,minHeight:86).background(RoundedRectangle(cornerRadius:20).fill(.white.opacity(0.07)).overlay(RoundedRectangle(cornerRadius:20).stroke(.cyan.opacity(0.22))))}
                            }
                        }
                    }.padding()
                }
            }
            .navigationBarHidden(true)
            .sheet(item: $selected) { feature in
                switch feature.screen {
                case .conversation, .prototype: Dashboard(mode: feature)
                case .preferences, .gateway: Settings(section: feature) { archive = Data() }
                case .documents: LocalFiles()
                case .diagnostics, .glossary, .permissions: LocalAssistant(feature: feature)
                case .status: DeviceStatus()
                case .organizer: Organizer(feature: feature)
                case .manifest: FileManifest()
                case .inactive:
                    NavigationStack { Group { if feature == .widgets { Text("小组件未启用。此版本未嵌入扩展，无法添加到主屏幕。") } else { PushPanel() } }.padding().foregroundColor(.secondary).navigationTitle(feature.rawValue).toolbar { Button("返回") { selected = nil } } }
                }
            }
        }
    }
}

struct LocalEntry: Identifiable, Codable {
    var id = UUID()
    var kind: String
    var text: String
    var date: Date
    var done = false
}

struct Organizer: View {
    let feature: Feature
    @Environment(\.dismiss) private var dismiss
    @AppStorage("arthur.organizer.v1") private var data = Data()
    @State private var draft = ""
    @State private var date = Date()
    @State private var editing: UUID?
    @State private var failed = false

    @State private var query = ""

    @State private var members = ""
    private var roster: String { members.trimmingCharacters(in: .whitespacesAndNewlines) }

    private var entries: [LocalEntry]? {
        if data.isEmpty { return [] }
        return try? JSONDecoder().decode([LocalEntry].self, from: data)
    }

    private var clean: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        NavigationStack {
            Form {
                if let items = entries {
                    Section("仅存本机，不同步，不发送通知") {
                        if feature == .memory { Text("手动记录，不加入聊天上下文。") }
                        if feature == .team {
                            Text("仅记录成员昵称，不邀请、不共享。")
                            TextField("群组名称", text: $draft)
                            TextField("成员昵称（逗号分隔）", text: $members)
                        } else {
                            TextField(feature == .projects ? "项目名称与下一步" : "内容", text: $draft, axis: .vertical)
                        }
                        if feature == .calendar || feature == .reminders {
                            DatePicker("时间", selection: $date)
                        }
                        Button(editing == nil ? "添加" : "保存修改") {
                            var item = items.first { $0.id == editing } ??
                                LocalEntry(kind: feature.id, text: clean, date: date)
                            item.text = feature == .team ? clean + "\n" + roster : clean
                            item.date = date
                            if save(items.filter { $0.id != item.id } + [item]) { reset() }
                        }.disabled(clean.isEmpty || clean.count > 4000 ||
                                   (feature == .team && (clean.contains("\n") || roster.isEmpty || roster.count > 4000)))
                        if editing != nil { Button("取消编辑", action: reset) }
                        if failed { Text("保存失败，请重试。") }
                    }
                    Section(feature == .calendar ? "当天日程" : "全部") {
                        if feature == .memory || feature == .projects || feature == .team {
                            TextField("搜索", text: $query)
                        }
                        let rows = visible(items)
                        if rows.isEmpty { Text("暂无记录").foregroundColor(.secondary) }
                        ForEach(rows) { item in
                            VStack(alignment: .leading) {
                                Text(verbatim: item.text).strikethrough(item.done)
                                if feature == .calendar || feature == .reminders {
                                    Text(item.date.formatted()).font(.caption)
                                }
                                if feature == .calendar && item.kind == Feature.reminders.id {
                                    Text("任务提醒").font(.caption)
                                }
                                if feature == .projects {
                                    Text(item.done ? "已完成" : "进行中").font(.caption)
                                }
                                if feature == .reminders || feature == .projects {
                                    Button(item.done ? "重新打开" : "标为完成") {
                                        var updated = items
                                        if let i = updated.firstIndex(where: { $0.id == item.id }) {
                                            updated[i].done.toggle()
                                            save(updated)
                                        }
                                    }
                                }
                            }
                            .swipeActions {
                                if item.kind == feature.id {
                                    Button("删除", role: .destructive) {
                                        if save(items.filter { $0.id != item.id }), editing == item.id { reset() }
                                    }
                                    Button("编辑") {
                                        editing = item.id
                                        if feature == .team {
                                            let fields = item.text.components(separatedBy: "\n")
                                            draft = fields[0]
                                            members = fields.dropFirst().joined(separator: "\n")
                                        } else {
                                            draft = item.text
                                        }
                                        date = item.date
                                    }.tint(.blue)
                                }
                            }
                        }
                    }
                } else {
                    Text("无法读取本机记录，已停止写入。")
                }
            }
            .navigationTitle(feature.rawValue)
            .toolbar { Button("返回") { dismiss() } }
        }
    }

    private func visible(_ items: [LocalEntry]) -> [LocalEntry] {
        if feature == .calendar {
            return items.filter {
                ($0.kind == feature.id || $0.kind == Feature.reminders.id) &&
                    Calendar.current.isDate($0.date, inSameDayAs: date)
            }.sorted { $0.date < $1.date }
        }
        let own = items.filter { $0.kind == feature.id }
        if feature == .memory || feature == .projects || feature == .team {
            return own.reversed().filter { query.isEmpty || $0.text.localizedCaseInsensitiveContains(query) }
        }
        return feature == .notes ? Array(own.reversed()) : own.sorted { $0.date < $1.date }
    }

    @discardableResult
    private func save(_ items: [LocalEntry]) -> Bool {
        do {
            data = try JSONEncoder().encode(items)
            failed = false
            return true
        } catch {
            failed = true
            return false
        }
    }

    private func reset() {
        editing = nil
        members = ""
        draft = ""
        if feature != .calendar { date = Date() }
    }
}

struct LocalFiles: View {
    @Environment(\.dismiss) private var dismiss
    @State private var files: [URL] = []
    @State private var selected: URL?
    @State private var name = ""
    @State private var content = ""
    @State private var error = ""

    private var title: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func refresh() throws {
        files = try TextStore.list()
    }

    private func perform(_ action: () throws -> Void) {
        do {
            try action()
            error = ""
        } catch {
            self.error = "操作失败，请检查文件名是否重复或存储空间是否充足。"
        }
    }

    private func clear() {
        selected = nil
        name = ""
        content = ""
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("应用内文本文件 · 最多 4000 字") {
                    TextField("文件名（自动添加 .txt）", text: $name).disabled(selected != nil)
                    TextField("正文", text: $content, axis: .vertical)
                    Button(selected == nil ? "新建文件" : "保存修改") {
                        perform {
                            let data = Data(content.utf8)
                            if let url = selected {
                                try data.write(to: url, options: .atomic)
                            } else {
                                let url = try TextStore.directory().appendingPathComponent(title + ".txt")
                                try data.write(to: url, options: .withoutOverwriting)
                            }
                            clear()
                            try refresh()
                        }
                    }.disabled(title.isEmpty || title.hasPrefix(".") || title.contains("/") ||
                               title.contains("\0") || title.utf8.count > 180 || content.count > 4000)
                    Button("清空编辑区", action: clear)
                    if !error.isEmpty { Text(error).foregroundColor(.red) }
                }
                Section("轻点打开会替换当前草稿") {
                    if files.isEmpty { Text("暂无文件") }
                    ForEach(files, id: \.self) { url in
                        Button(url.lastPathComponent) {
                            perform {
                                content = try String(contentsOf: url, encoding: .utf8)
                                selected = url
                                name = url.deletingPathExtension().lastPathComponent
                            }
                        }
                        .swipeActions(allowsFullSwipe: false) {
                            Button("删除", role: .destructive) {
                                perform {
                                    try FileManager.default.removeItem(at: url)
                                    if selected == url { clear() }
                                    try refresh()
                                }
                            }
                        }
                    }
                }
            }
            .onAppear { perform { try refresh() } }
            .navigationTitle(Feature.files.rawValue)
            .toolbar { Button("返回") { dismiss() } }
        }
    }
}

enum TextStore {
    static func directory() throws -> URL {
        let manager = FileManager.default
        let root = try manager.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                   appropriateFor: nil, create: true)
        let folder = root.appendingPathComponent("ArthurText", isDirectory: true)
        try manager.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder
    }

    static func list() throws -> [URL] {
        try FileManager.default.contentsOfDirectory(at: directory(),
                    includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
            .filter { $0.pathExtension == "txt" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }
    }
}

struct FileManifest: View {
    @Environment(\.dismiss) private var dismiss
    struct Row: Identifiable {
        let id: String
        let bytes: Int
        let modified: Date
    }
    @State private var rows: [Row] = []
    @State private var failed = false

    private func scan() {
        do {
            rows = try TextStore.list().compactMap { url -> Row? in
                let values = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey,
                                                               .fileSizeKey, .contentModificationDateKey])
                guard values.isRegularFile == true, values.isSymbolicLink == false else { return nil }
                guard let size = values.fileSize, let date = values.contentModificationDate else {
                    throw Failure.storage
                }
                return Row(id: url.lastPathComponent, bytes: size, modified: date)
            }
            failed = false
        } catch {
            rows = []
            failed = true
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Text("仅列出本机文本文件，未启用同步，不上传或下载。")
                Button("刷新清单", action: scan)
                if failed { Text("无法读取清单，请重试。") }
                else if rows.isEmpty { Text("暂无文件") }
                ForEach(rows) { row in
                    VStack(alignment: .leading) {
                        Text(verbatim: row.id)
                        Text("\(row.bytes) 字节 · 修改于 \(row.modified.formatted())").font(.caption)
                    }
                }
            }
            .navigationTitle("文件同步")
            .toolbar { Button("返回") { dismiss() } }
            .onAppear(perform: scan)
        }
    }
}

struct DeviceStatus: View {
    @Environment(\.dismiss) private var dismiss
    @State private var updated = Date()
    @State private var thermal = "未知"
    @State private var lowPower = false

    private func refresh() {
        switch ProcessInfo.processInfo.thermalState {
        case .nominal: thermal = "正常"
        case .fair: thermal = "略高"
        case .serious: thermal = "较高"
        case .critical: thermal = "过高"
        @unknown default: thermal = "未知"
        }
        lowPower = ProcessInfo.processInfo.isLowPowerModeEnabled
        updated = Date()
    }

    var body: some View {
        NavigationStack {
            List {
                LabeledContent("设备", value: UIDevice.current.model)
                LabeledContent("系统", value: UIDevice.current.systemVersion)
                LabeledContent("温度状态", value: thermal)
                LabeledContent("低电量模式", value: lowPower ? "开启" : "关闭")
                LabeledContent("更新时间", value: updated.formatted())
                Button("刷新", action: refresh)
            }
            .onAppear(perform: refresh)
            .navigationTitle(Feature.device.rawValue)
            .toolbar { Button("返回") { dismiss() } }
        }
    }
}

struct LocalAssistant: View {
    let feature: Feature
    @Environment(\.dismiss) private var dismiss
    @State private var input = ""

    private static let terms = [
        "sign in": "登录", "sign out": "退出登录", "settings": "设置",
        "cancel": "取消", "save": "保存", "allow": "允许", "deny": "拒绝",
        "try again": "重试", "access denied": "访问被拒绝",
        "network error": "网络错误", "file not found": "找不到文件",
        "permission denied": "权限不足", "connection timed out": "连接超时"
    ]

    private static let rules = [
        ("permission denied", "检查当前账户的文件访问权限。"),
        ("file not found", "核对工作目录、文件路径和大小写。"),
        ("no such module", "检查依赖是否已安装并加入当前构建目标。"),
        ("timed out", "检查网络连接和服务响应时间。"),
        ("no space left", "检查可用磁盘空间。")
    ]

    private var clean: String {
        input.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var body: some View {
        NavigationStack {
            Form {
                if feature == .voice { VoicePanel() }
                if feature == .image { ImagePanel() }
                Section {
                    switch feature {
                    case .engineering:
                        Text("粘贴已脱敏的错误日志，按关键词查找排查建议。不会执行命令。")
                    case .translation:
                        Text("手动输入截图中的英文，每行一个短语。仅匹配离线词典，不读取截图或执行 OCR。")
                        DisclosureGroup("支持的短语") {
                            Text(Self.terms.keys.sorted().joined(separator: " · "))
                        }
                    default:
                        Text(feature == .voice ? "手动输入想说的话" : "手动描述图片内容")
                    }
                    TextEditor(text: $input)
                        .frame(minHeight: 100)
                        .autocorrectionDisabled()
                        .textInputAutocapitalization(.never)
                        .accessibilityLabel("手动输入")
                    Button("清空") { input = "" }
                        .disabled(input.isEmpty)
                    Text("仅本机临时使用，关闭后清空。").font(.caption)
                }
                if !clean.isEmpty {
                    if input.count > 4000 {
                        Text("请缩短至 4000 字以内。")
                    } else if feature == .engineering {
                        Section("关键词匹配建议") {
                            let matches = Self.rules.filter { clean.lowercased().contains($0.0) }
                            if matches.isEmpty {
                                Text("没有匹配的规则，请检查首条错误和相关版本信息。")
                            } else {
                                Text(matches.map { $0.0 + " — " + $0.1 }.joined(separator: "\n"))
                                    .textSelection(.enabled)
                            }
                        }
                    } else if feature == .translation {
                        Section("英译中") {
                            Text(clean.split(whereSeparator: { $0.isNewline }).map { line in
                                let key = String(line).trimmingCharacters(in: .whitespaces).lowercased()
                                return key + " → " + (Self.terms[key] ?? "词典未收录")
                            }.joined(separator: "\n"))
                            .textSelection(.enabled)
                        }
                    } else {
                        Section("手动记录（可选择复制）") {
                            Text(clean).textSelection(.enabled)
                        }
                    }
                }
            }
            .navigationTitle(feature.rawValue)
            .toolbar { Button("返回") { dismiss() } }
        }
    }
}
