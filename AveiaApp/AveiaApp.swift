// Aveia iOS shell — WKWebView wrapper around the bundled Aveia PWA shell assets.
// Honest scope: shell/demo build. Full Aveia mobile assets (Codex 7edbd88)
// had not landed when this was packaged; replace AveiaApp/web/ with the full
// PWA bundle when it arrives. No credentials are collected or stored here.
import SwiftUI
import WebKit

@main
struct AveiaApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}

struct ContentView: View {
    var body: some View {
        WebView()
            .ignoresSafeArea()
    }
}

struct WebView: UIViewRepresentable {
    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        let webView = WKWebView(frame: .zero, configuration: config)
        webView.scrollView.bounces = false
        if let index = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "web") {
            webView.loadFileURL(index, allowingReadAccessTo: index.deletingLastPathComponent())
        }
        return webView
    }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
