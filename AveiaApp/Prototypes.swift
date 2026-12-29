import SwiftUI
import UIKit
import SceneKit
import ARKit
import Metal
import AVFoundation
import Speech
import Vision
import PhotosUI

struct SpatialStage: View {
    let busy: Bool
    let online: Bool
    let avatar: String
    let flat: Bool
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.scenePhase) private var phase
    @State private var mode = "2D"
    @State private var notice = ""
    @State private var ticket = UUID()

    var body: some View {
        VStack {
            if mode == "2D" || flat || reduced {
                Hologram(busy: busy, online: online, avatar: avatar, flat: flat)
            } else {
                OrbView(ar: mode == "AR", busy: busy) {
                    select("2D")
                    notice = "AR 会话中断，已返回 2D。"
                }.id(mode).frame(height: 180)
            }
            if !flat && !reduced {
                HStack {
                    ForEach(["2D", "3D", "AR"], id: \.self) { name in
                        Button(name) { select(name) }.buttonStyle(.bordered)
                    }
                }
            }
            if !notice.isEmpty { Text(notice).font(.caption) }
        }
        .onChange(of: phase) { if $0 == .background { select("2D") } }
        .onChange(of: flat) { _ in select("2D") }
        .onChange(of: reduced) { _ in select("2D") }
        .onDisappear { select("2D") }
    }

    private func select(_ name: String) {
        let token = UUID()
        ticket = token
        mode = "2D"
        notice = ""
        guard name != "2D" else { return }
        guard MTLCreateSystemDefaultDevice() != nil else {
            notice = "设备不支持 3D。"
            return
        }
        guard name == "AR" else { mode = name; return }
        guard ARWorldTrackingConfiguration.isSupported else {
            notice = "设备不支持 AR。"
            return
        }
        AVCaptureDevice.requestAccess(for: .video) { allowed in
            DispatchQueue.main.async {
                guard ticket == token else { return }
                if allowed { mode = "AR" }
                else { notice = "相机未授权，可在设置中允许或使用 2D。" }
            }
        }
    }
}

private struct OrbView: UIViewRepresentable {
    let ar: Bool
    let busy: Bool
    let failed: () -> Void

    class Coordinator: NSObject, ARSessionDelegate {
        var failure: (() -> Void)?
        func session(_ session: ARSession, didFailWithError error: Error) { report() }
        func sessionWasInterrupted(_ session: ARSession) { report() }
        private func report() { DispatchQueue.main.async { self.failure?() } }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> SCNView {
        let view: SCNView = ar ? ARSCNView(frame: .zero) : SCNView(frame: .zero)
        let scene = SCNScene()
        view.scene = scene
        view.autoenablesDefaultLighting = true
        let orb = SCNNode(geometry: SCNSphere(radius: 0.075))
        orb.name = "core"
        orb.position = SCNVector3(0, 0, -0.55)
        scene.rootNode.addChildNode(orb)
        for tilt in [-0.7, 0.7] {
            let ring = SCNNode(geometry: SCNTorus(ringRadius: 0.115, pipeRadius: 0.003))
            ring.geometry?.firstMaterial?.emission.contents = UIColor.cyan
            ring.eulerAngles.x = Float(tilt)
            orb.addChildNode(ring)
        }
        orb.runAction(.repeatForever(.rotateBy(x: 0, y: .pi, z: 0, duration: 5)))
        if let camera = view as? ARSCNView {
            context.coordinator.failure = failed
            camera.session.delegate = context.coordinator
            camera.session.run(ARWorldTrackingConfiguration())
        } else {
            let eye = SCNNode()
            eye.camera = SCNCamera()
            eye.camera?.zNear = 0.01
            scene.rootNode.addChildNode(eye)
            view.pointOfView = eye
            view.backgroundColor = .black
            view.allowsCameraControl = true
        }
        return view
    }

    func updateUIView(_ view: SCNView, context: Context) {
        let core = view.scene?.rootNode.childNode(withName: "core", recursively: false)
        core?.geometry?.firstMaterial?.diffuse.contents = busy ? UIColor.orange : UIColor.systemTeal
    }

    static func dismantleUIView(_ view: SCNView, coordinator: Coordinator) {
        coordinator.failure = nil
        (view as? ARSCNView)?.session.pause()
        view.isPlaying = false
    }
}

@MainActor
private final class Dictation: ObservableObject {
    @Published var active = false
    @Published var status = ""
    @Published var transcript = ""
    private let engine = AVAudioEngine()
    private var task: SFSpeechRecognitionTask?
    private var tapped = false
    private var sessionActive = false
    private var token = UUID()

    func start() {
        guard !active else { return }
        let id = UUID()
        token = id
        active = true
        status = "检查权限…"
        SFSpeechRecognizer.requestAuthorization { result in
            DispatchQueue.main.async {
                guard self.token == id else { return }
                guard result == .authorized else { self.stop("语音识别未获授权。"); return }
                AVAudioSession.sharedInstance().requestRecordPermission { granted in
                    DispatchQueue.main.async {
                        guard self.token == id else { return }
                        guard granted else { self.stop("麦克风未获授权。"); return }
                        self.listen(id)
                    }
                }
            }
        }
    }

    private func listen(_ id: UUID) {
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "zh-CN")),
              recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
            stop("本机普通话识别不可用。")
            return
        }
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        do {
            let audio = AVAudioSession.sharedInstance()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true)
            sessionActive = true
            let node = engine.inputNode
            let format = node.outputFormat(forBus: 0)
            guard format.channelCount > 0, format.sampleRate > 0 else {
                stop("没有可用的音频输入。")
                return
            }
            node.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
                request.append(buffer)
            }
            tapped = true
            transcript = ""
            task = recognizer.recognitionTask(with: request) { result, error in
                DispatchQueue.main.async {
                    guard self.token == id else { return }
                    if let result { self.transcript = result.bestTranscription.formattedString }
                    if error != nil { self.stop("识别中断，可手动输入。") }
                    else if result?.isFinal == true { self.stop("转写完成。") }
                }
            }
            try engine.start()
            status = "正在录音，最多 30 秒。"
            DispatchQueue.main.asyncAfter(deadline: .now() + 30) { [weak self] in
                if self?.token == id { self?.stop() }
            }
        } catch { stop("录音启动失败。") }
    }

    func stop(_ message: String = "已停止，保留当前文字。") {
        token = UUID()
        if tapped {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            tapped = false
        }
        task?.cancel()
        task = nil
        if sessionActive {
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            sessionActive = false
        }
        active = false
        status = message
    }
}

@MainActor
struct VoicePanel: View {
    @StateObject private var speech = Dictation()
    @Environment(\.scenePhase) private var phase
    var body: some View {
        Section("普通话 · 本机转写") {
            Text("开始后需要语音识别和麦克风权限。拒绝后可手动输入或在设置中授权。")
            Button(speech.active ? "停止" : "开始录音") {
                if speech.active { speech.stop() } else { speech.start() }
            }
            Text(speech.status)
            Text(speech.transcript).textSelection(.enabled)
        }
        .onDisappear { speech.stop() }
        .onChange(of: phase) { if $0 == .background { speech.stop() } }
    }
}

struct ImagePanel: View {
    @State private var item: PhotosPickerItem?
    @State private var output = ""

    var body: some View {
        Section("图片文字识别 · Vision") {
            Text("仅处理选中的图片，不需要完整相册权限。系统可能从 iCloud 下载原图。文字在本机识别。")
            PhotosPicker("选择图片", selection: $item, matching: .images)
            Text(output).textSelection(.enabled)
        }
        .task(id: item) {
            guard let selected = item else { return }
            output = "读取中…"
            do {
                guard let data = try await selected.loadTransferable(type: Data.self),
                      data.count <= 20_000_000 else {
                    if !Task.isCancelled { output = "无法读取，请选择不超过 20 MB 的图片。" }
                    return
                }
                try Task.checkCancellation()
                let text = try await Self.read(data)
                try Task.checkCancellation()
                output = text.isEmpty ? "未检测到文字。" : text
            } catch {
                if !Task.isCancelled { output = "识别失败，可换图或手动输入。" }
            }
        }
    }

    nonisolated private static func read(_ data: Data) async throws -> String {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["zh-Hans", "en-US"]
        try VNImageRequestHandler(data: data, options: [:]).perform([request])
        return (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
            .joined(separator: "\n")
    }
}
