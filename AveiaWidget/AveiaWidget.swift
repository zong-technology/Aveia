import SwiftUI
import WidgetKit

struct StatusEntry: TimelineEntry {
    let date: Date
}

struct StatusProvider: TimelineProvider {
    func placeholder(in context: Context) -> StatusEntry {
        StatusEntry(date: Date())
    }

    func getSnapshot(in context: Context, completion: @escaping (StatusEntry) -> Void) {
        completion(placeholder(in: context))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<StatusEntry>) -> Void) {
        completion(Timeline(entries: [placeholder(in: context)], policy: .never))
    }
}

@main
struct AveiaWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "AveiaStatus", provider: StatusProvider()) { _ in
            VStack(alignment: .leading, spacing: 8) {
                Label("Aveia", systemImage: "waveform").font(.headline)
                Text("预览 · 未连接应用数据").font(.caption)
            }
        }
        .configurationDisplayName("Aveia")
        .description("静态预览，不读取应用数据。")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}
