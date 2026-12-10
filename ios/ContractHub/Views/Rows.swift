import SwiftUI

struct TaskRow: View {
    @Environment(AppModel.self) private var model
    let task: HubTask
    @State private var ticked = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 4) {
            CheckButton(done: ticked || task.isDone, label: task.title, action: complete)
                .alignmentGuide(.firstTextBaseline) { d in d[VerticalAlignment.center] + 6 }
            VStack(alignment: .leading, spacing: 4) {
                Text(task.title)
                    .font(.body)
                    .foregroundStyle(ticked ? Theme.text3 : Theme.text)
                    .strikethrough(ticked, color: Theme.text3)
                    .fixedSize(horizontal: false, vertical: true)
                meta
            }
            .padding(.vertical, 11)
            Spacer(minLength: 8)
        }
        .padding(.trailing, 12)
        // One VoiceOver stop per task: title and details read together, double-tap ticks it off.
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spokenLabel)
        .accessibilityAddTraits(.isButton)
        .accessibilityHint("Double-tap to mark as done")
        .accessibilityAction(.default) { complete() }
    }

    private func complete() {
        ticked = true
        Task {
            try? await Task.sleep(for: .milliseconds(350))
            await model.setStatus(task, "done")
            ticked = false
        }
    }

    @ViewBuilder
    private var meta: some View {
        let bits = metaBits
        if !bits.isEmpty {
            FlowLayout(spacing: 10, lineSpacing: 4) {
                ForEach(bits, id: \.text) { b in
                    Label(b.text, systemImage: b.icon).labelStyle(CompactLabel())
                        .foregroundStyle(b.color)
                }
            }
            .font(.footnote)
        }
    }

    private struct Bit { let text: String; let spoken: String; let color: Color; let icon: String }

    private var metaBits: [Bit] {
        var out: [Bit] = []
        if task.status == "doing" { out.append(Bit(text: "In progress", spoken: "In progress", color: Theme.violet, icon: "circle.lefthalf.filled")) }
        if task.status == "backlog" { out.append(Bit(text: "Backlog", spoken: "In backlog", color: Theme.text3, icon: "tray")) }
        if let due = task.due {
            let rel = DayFormat.relative(due)
            out.append(task.overdue
                ? Bit(text: "Overdue · \(rel)", spoken: "Overdue, was due \(rel.lowercased())", color: Theme.red, icon: "calendar")
                : Bit(text: rel, spoken: "Due \(rel.lowercased())", color: Theme.text3, icon: "calendar"))
        }
        if let total = task.stepsTotal, total > 0 {
            let done = task.stepsDone ?? 0
            out.append(Bit(text: "\(done)/\(total)", spoken: "\(done) of \(total) steps done", color: Theme.text3, icon: "list.bullet"))
        }
        if !task.repeatLabel.isEmpty { out.append(Bit(text: "Repeats", spoken: task.repeatLabel, color: Theme.text3, icon: "repeat")) }
        if task.isHigh { out.append(Bit(text: "High", spoken: "High priority", color: Theme.accentText, icon: "flag.fill")) }
        return out
    }

    private var spokenLabel: String {
        ([task.title] + metaBits.map(\.spoken)).joined(separator: ", ")
    }
}

/// Icon and text close together, for metadata lines. The icon is decorative.
struct CompactLabel: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 3) {
            configuration.icon.imageScale(.small).accessibilityHidden(true)
            configuration.title
        }
    }
}

struct EventRow: View {
    let event: HubEvent
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .subheadline) private var timeWidth: CGFloat = 72

    var body: some View {
        let layout = typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 6))
            : AnyLayout(HStackLayout(alignment: .top, spacing: 14))
        layout {
            times
            HStack(alignment: .top, spacing: 12) {
                if !typeSize.isAccessibilitySize {
                    RoundedRectangle(cornerRadius: 2)
                        .fill(isNow ? AnyShapeStyle(Theme.gradient) : AnyShapeStyle(Theme.accent.opacity(0.5)))
                        .frame(width: 3)
                }
                VStack(alignment: .leading, spacing: 6) {
                    Text(event.title).font(.body.weight(.medium)).foregroundStyle(Theme.text)
                        .fixedSize(horizontal: false, vertical: true)
                    if isNow || event.online || !event.location.isEmpty || event.noteId != nil {
                        FlowLayout {
                            if isNow { Pill(accent: "Now") }
                            if event.online { Pill(text: "Online", fg: Theme.blue, bg: Theme.blueSoft, icon: "video") }
                            if event.noteId != nil { Pill(text: "Notes", fg: Theme.violet, bg: Theme.violetSoft, icon: "note.text") }
                            if !event.location.isEmpty {
                                Label(event.location, systemImage: "mappin").labelStyle(CompactLabel())
                                    .font(.footnote).foregroundStyle(Theme.text3)
                            }
                        }
                    }
                }
                Spacer(minLength: 0)
            }
        }
        .padding(.vertical, 12)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spokenLabel)
    }

    @ViewBuilder
    private var times: some View {
        if typeSize.isAccessibilitySize {
            Text(event.allDay ? "All day" : event.end.map { "\(event.start.clock) to \($0.clock)" } ?? event.start.clock)
                .font(.subheadline.weight(.semibold)).monospacedDigit()
                .foregroundStyle(isNow ? Theme.accentText : Theme.text2)
        } else {
            VStack(alignment: .trailing, spacing: 2) {
                Text(event.allDay ? "All day" : event.start.clock)
                    .font(.subheadline.weight(.semibold)).monospacedDigit()
                    .foregroundStyle(Theme.text)
                if let end = event.end, !event.allDay {
                    Text(end.clock).font(.footnote).monospacedDigit().foregroundStyle(Theme.text3)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .frame(width: timeWidth, alignment: .trailing)
        }
    }

    private var spokenLabel: String {
        var parts = [event.title]
        if event.allDay { parts.append("all day") }
        else if let end = event.end { parts.append("\(event.start.clock) to \(end.clock)") }
        else { parts.append(event.start.clock) }
        if isNow { parts.append("happening now") }
        if event.online { parts.append("online") }
        if !event.location.isEmpty { parts.append(event.location) }
        if event.noteId != nil { parts.append("has notes") }
        return parts.joined(separator: ", ")
    }

    private var isNow: Bool {
        let now = Date.now
        return event.start <= now && (event.end ?? event.start) > now
    }
}
