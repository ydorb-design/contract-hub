import SwiftUI

struct TaskRow: View {
    @Environment(AppModel.self) private var model
    let task: HubTask
    @State private var ticked = false

    var body: some View {
        HStack(alignment: .center, spacing: 4) {
            CheckButton(done: ticked || task.isDone, label: task.title) {
                ticked = true
                Task {
                    try? await Task.sleep(for: .milliseconds(350))
                    await model.setStatus(task, "done")
                    ticked = false
                }
            }
            VStack(alignment: .leading, spacing: 3) {
                Text(task.title)
                    .font(.body)
                    .foregroundStyle(ticked ? Theme.text3 : Theme.text)
                    .strikethrough(ticked, color: Theme.text3)
                    .fixedSize(horizontal: false, vertical: true)
                meta
            }
            .padding(.vertical, 10)
            Spacer(minLength: 8)
        }
        .padding(.trailing, 12)
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder
    private var meta: some View {
        let bits = metaBits
        if !bits.isEmpty {
            HStack(spacing: 6) {
                ForEach(bits, id: \.text) { b in
                    if let icon = b.icon {
                        Label(b.text, systemImage: icon).labelStyle(CompactLabel())
                            .foregroundStyle(b.color)
                    } else {
                        Text(b.text).foregroundStyle(b.color)
                    }
                }
            }
            .font(.footnote)
        }
    }

    private struct Bit { let text: String; let color: Color; let icon: String? }

    private var metaBits: [Bit] {
        var out: [Bit] = []
        if task.status == "doing" { out.append(Bit(text: "In progress", color: Theme.violet, icon: "circle.lefthalf.filled")) }
        if let due = task.due {
            let label = task.overdue ? "Overdue · \(DayFormat.relative(due))" : DayFormat.relative(due)
            out.append(Bit(text: label, color: task.overdue ? Theme.red : Theme.text3, icon: "calendar"))
        }
        if let total = task.stepsTotal, total > 0 {
            out.append(Bit(text: "\(task.stepsDone ?? 0)/\(total)", color: Theme.text3, icon: "list.bullet"))
        }
        if !task.repeatLabel.isEmpty { out.append(Bit(text: "Repeats", color: Theme.text3, icon: "repeat")) }
        if task.isHigh { out.append(Bit(text: "High", color: Theme.accentText, icon: "flag.fill")) }
        return out
    }
}

/// Icon and text close together, for metadata lines.
struct CompactLabel: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 3) {
            configuration.icon.imageScale(.small)
            configuration.title
        }
    }
}

struct EventRow: View {
    let event: HubEvent

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            VStack(alignment: .trailing, spacing: 2) {
                Text(event.allDay ? "All day" : event.start.clock)
                    .font(.subheadline.weight(.semibold)).monospacedDigit()
                    .foregroundStyle(Theme.text)
                if let end = event.end, !event.allDay {
                    Text(end.clock).font(.footnote).monospacedDigit().foregroundStyle(Theme.text3)
                }
            }
            .frame(minWidth: 72, alignment: .trailing)
            RoundedRectangle(cornerRadius: 2).fill(isNow ? AnyShapeStyle(Theme.gradient) : AnyShapeStyle(Theme.accent.opacity(0.5)))
                .frame(width: 3)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(event.title).font(.body.weight(.medium)).foregroundStyle(Theme.text)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 6) {
                    if isNow { Pill(text: "Now", fg: Theme.onAccent, bg: Theme.accent) }
                    if event.online { Pill(text: "Online", fg: Theme.blue, bg: Theme.blueSoft, icon: "video") }
                    if !event.location.isEmpty {
                        Label(event.location, systemImage: "mappin").labelStyle(CompactLabel())
                            .font(.footnote).foregroundStyle(Theme.text3).lineLimit(1)
                    }
                    if event.noteId != nil { Pill(text: "Notes", fg: Theme.violet, bg: Theme.violetSoft, icon: "note.text") }
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 12)
        .accessibilityElement(children: .combine)
    }

    private var isNow: Bool {
        let now = Date.now
        return event.start <= now && (event.end ?? event.start) > now
    }
}
