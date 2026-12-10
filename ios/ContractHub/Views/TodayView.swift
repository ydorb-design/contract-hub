import SwiftUI

struct TodayView: View {
    @Environment(AppModel.self) private var model
    @State private var capturing = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    if let error = model.lastError {
                        ErrorBanner(message: error) { Task { await model.refreshAll() } }
                    }
                    if let t = model.today {
                        header(t)
                        banners(t)
                        if let one = t.oneThing { OneThingCard(one: one, focus: t.focus) }
                        if let next = t.nextMeeting { NextMeetingCard(event: next) }
                        TimerCard(timer: t.timer, activities: t.activities)
                        WeekCard(week: t.week)
                        dueTasks(t)
                        laterToday(t)
                    } else if model.isLoading {
                        ProgressView("Loading your day").frame(maxWidth: .infinity).padding(.top, 80)
                    } else if model.lastError == nil {
                        EmptyState(icon: "sun.max", title: "Nothing yet", message: "Pull down to load today from your hub.")
                    }
                }
                .padding(.horizontal, Theme.gutter)
                .padding(.bottom, 32)
            }
            .background(Theme.bg)
            .refreshable { await model.refreshAll() }
            .navigationTitle("Today")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarBackground(Theme.bg, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { capturing = true } label: {
                        Label("Capture", systemImage: "square.and.pencil")
                    }
                    .accessibilityHint("Jot something down to sort later")
                }
            }
            .sheet(isPresented: $capturing) { CaptureSheet() }
            .onAppear {
                if model.launchSheet == "capture" { model.launchSheet = nil; capturing = true }
            }
        }
    }

    private func header(_ t: TodaySummary) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(Date.now.formatted(.dateTime.weekday(.wide).day().month(.wide)))
                .font(.subheadline.weight(.medium))
                .foregroundStyle(Theme.text3)
                .textCase(.uppercase)
                .tracking(0.6)
            Text(t.name.isEmpty ? t.greeting : "\(t.greeting), \(t.name)")
                .font(.largeTitle.weight(.bold))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
        }
        .padding(.top, 8)
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder
    private func banners(_ t: TodaySummary) -> some View {
        if let sheet = t.timesheet, let due = DayFormat.parse(sheet.due) {
            Banner(icon: "clock.badge.exclamationmark", title: "Timesheet due \(DayFormat.relative(due).lowercased())",
                   detail: "\(Hours.text(sheet.hours)) logged for the week. Mark it submitted on the hub once it's in.")
        }
        if let tr = t.tracker, let due = tr.due {
            Banner(icon: "tablecells", title: tr.overdue ? "Tracker update is overdue" : "Update the tracker by \(due.clock)",
                   detail: "Weekly deliverable tracker.", link: URL(string: tr.url), urgent: tr.overdue)
        }
    }

    @ViewBuilder
    private func dueTasks(_ t: TodaySummary) -> some View {
        let items = t.tasksDue + t.tasksDoing
        if !items.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Due and in progress", trailing: "\(items.count)")
                Card(padding: 4) {
                    VStack(spacing: 0) {
                        ForEach(Array(items.enumerated()), id: \.element.id) { i, task in
                            if i > 0 { Divider().overlay(Theme.border).padding(.leading, 48) }
                            TaskRow(task: task)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func laterToday(_ t: TodaySummary) -> some View {
        let later = t.meetingsToday.filter { $0.id != t.nextMeeting?.id }
        if !later.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                SectionHeader(title: "Later today", trailing: "\(later.count)")
                Card(padding: 4) {
                    VStack(spacing: 0) {
                        ForEach(Array(later.enumerated()), id: \.element.id) { i, e in
                            if i > 0 { Divider().overlay(Theme.border).padding(.leading, 12) }
                            EventRow(event: e).padding(.horizontal, 12)
                        }
                    }
                }
            }
        }
    }
}

private struct OneThingCard: View {
    @Environment(AppModel.self) private var model
    let one: OneThing
    let focus: FocusBlock?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            FlowLayout(spacing: 8) {
                Text(one.picked ? "Your one thing" : "One thing now")
                    .font(.footnote.weight(.bold)).textCase(.uppercase).tracking(0.6)
                    .foregroundStyle(Theme.accentText)
                    .accessibilityAddTraits(.isHeader)
                if let focus {
                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                        let left = max(0, Int(focus.end.timeIntervalSince(ctx.date)))
                        Pill(accent: String(format: "Focus %d:%02d", left / 60, left % 60), icon: "timer")
                            .monospacedDigit()
                            .accessibilityLabel("Focus block, \(left / 60) minutes left")
                    }
                }
            }
            HStack(alignment: .top, spacing: 2) {
                CheckButton(done: false, label: one.task.title) {
                    Task { await model.setStatus(one.task, "done") }
                }
                .padding(.leading, -10)
                .padding(.top, -6)
                VStack(alignment: .leading, spacing: 8) {
                    Text(one.task.title)
                        .font(.title3.weight(.semibold)).foregroundStyle(Theme.text)
                        .fixedSize(horizontal: false, vertical: true)
                    if let step = one.nextStep {
                        Label {
                            Text("Next step: \(step)").fixedSize(horizontal: false, vertical: true)
                        } icon: {
                            Image(systemName: "arrow.turn.down.right").accessibilityHidden(true)
                        }
                        .font(.subheadline).foregroundStyle(Theme.text2)
                    }
                    let pills = pillTexts
                    if !pills.isEmpty {
                        FlowLayout {
                            if one.stepsTotal > 0 {
                                Pill(text: "\(one.stepsDone) of \(one.stepsTotal) steps", icon: "list.bullet")
                            }
                            if one.overdue {
                                Pill(text: "Overdue", fg: Theme.red, bg: Theme.redSoft)
                            } else if let due = one.task.due {
                                Pill(text: DayFormat.relative(due), icon: "calendar")
                            }
                        }
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(pills.joined(separator: ", "))
                    }
                }
            }
        }
        .padding(Theme.cardPadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: .card)
        .overlay(RoundedRectangle.card.strokeBorder(Theme.accent.opacity(0.55), lineWidth: 1.5))
    }

    private var pillTexts: [String] {
        var out: [String] = []
        if one.stepsTotal > 0 { out.append("\(one.stepsDone) of \(one.stepsTotal) steps done") }
        if one.overdue { out.append("Overdue") } else if let due = one.task.due { out.append("Due \(DayFormat.relative(due))") }
        return out
    }
}

struct CaptureSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var error: String?
    @State private var saving = false
    @FocusState private var focused: Bool

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    TextField("What's on your mind?", text: $text, axis: .vertical)
                        .lineLimit(4...12)
                        .focused($focused)
                        .padding(14)
                        .background(Theme.surface, in: .control)
                        .overlay(RoundedRectangle.control.strokeBorder(Theme.border))
                        .accessibilityLabel("Capture")
                    Text("Goes to the capture box on the hub's Today page, so you can turn it into a task or note later.")
                        .font(.footnote).foregroundStyle(Theme.text3)
                        .fixedSize(horizontal: false, vertical: true)
                    if let error {
                        Label(error, systemImage: "exclamationmark.triangle.fill").font(.subheadline).foregroundStyle(Theme.red)
                    }
                }
                .padding(Theme.gutter)
            }
            .background(Theme.bg)
            .navigationTitle("Capture")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        saving = true
                        Task {
                            error = await model.capture(text.trimmingCharacters(in: .whitespacesAndNewlines))
                            saving = false
                            if error == nil { dismiss() }
                        }
                    }
                    .fontWeight(.semibold)
                    .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || saving)
                }
            }
            .onAppear { focused = true }
        }
        .presentationDetents([.medium, .large])
    }
}

private struct Banner: View {
    let icon: String
    let title: String
    let detail: String
    var link: URL?
    var urgent = false

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: icon)
                .font(.title3)
                .foregroundStyle(urgent ? Theme.red : Theme.accentText)
                .frame(width: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.semibold)).foregroundStyle(Theme.text)
                    .fixedSize(horizontal: false, vertical: true)
                Text(detail).font(.subheadline).foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
                if let link, link.scheme?.hasPrefix("http") == true {
                    Link(destination: link) {
                        Label("Open tracker", systemImage: "arrow.up.right").labelStyle(TrailingIconLabel())
                    }
                    .font(.subheadline.weight(.semibold))
                    .tint(urgent ? Theme.red : Theme.accentText)
                    .frame(minHeight: Theme.minTap)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(Theme.cardPadding)
        .background(urgent ? Theme.redSoft : Theme.accentSoft, in: .card)
        .accessibilityElement(children: .contain)
    }
}

struct TrailingIconLabel: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 4) { configuration.title; configuration.icon.imageScale(.small) }
    }
}

private struct NextMeetingCard: View {
    let event: HubEvent

    var body: some View {
        TimelineView(.periodic(from: .now, by: 30)) { ctx in
            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .firstTextBaseline) {
                    Text(label(now: ctx.date))
                        .font(.footnote.weight(.bold))
                        .textCase(.uppercase)
                        .tracking(0.6)
                    Spacer(minLength: 8)
                    if event.online { Image(systemName: "video.fill") }
                }
                Text(event.title)
                    .font(.title2.weight(.bold))
                    .fixedSize(horizontal: false, vertical: true)
                Text(timeRange + (event.location.isEmpty ? "" : " · \(event.location)"))
                    .font(.subheadline.weight(.medium))
                    .opacity(0.85)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(Theme.onAccent)
            .padding(18)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.gradient, in: .card)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("\(label(now: ctx.date)). \(event.title), \(spokenRange)\(event.online ? ", online" : "")\(event.location.isEmpty ? "" : ", \(event.location)")")
        }
    }

    private var timeRange: String {
        guard let end = event.end else { return event.start.clock }
        return "\(event.start.clock) to \(end.clock)"
    }

    private var spokenRange: String { timeRange }

    private func label(now: Date) -> String {
        let mins = Int(event.start.timeIntervalSince(now) / 60)
        if mins <= 0 { return "Happening now" }
        if mins < 60 { return "Next up · in \(mins) min" }
        if Calendar.current.isDateInToday(event.start) {
            let h = mins / 60, m = mins % 60
            return m == 0 ? "Next up · in \(h) h" : "Next up · in \(h) h \(m) min"
        }
        return "Next up · \(DayFormat.relative(event.start))"
    }
}

/// Timer card. Controls sit edge to edge inside it, so it uses the control inset and
/// its inner corners are concentric with the card (20 - 8 = 12).
private struct TimerCard: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dynamicTypeSize) private var typeSize
    let timer: TimerState
    let activities: [String]
    @State private var activity = ""
    @State private var busy = false

    var body: some View {
        Card(padding: Theme.controlInset) {
            if timer.running, let started = timer.startedAt {
                let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 8)) : AnyLayout(HStackLayout(alignment: .center, spacing: 8))
                layout {
                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                        VStack(alignment: .leading, spacing: 0) {
                            Text(timer.activity.isEmpty ? "Timer running" : timer.activity)
                                .font(.subheadline.weight(.semibold)).foregroundStyle(Theme.text2)
                                .lineLimit(2)
                            Text(elapsed(from: started, to: ctx.date))
                                .font(.system(.largeTitle, design: .rounded).weight(.semibold))
                                .monospacedDigit()
                                .foregroundStyle(Theme.text)
                                .lineLimit(1)
                                .minimumScaleFactor(0.7)
                        }
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel("\(timer.activity.isEmpty ? "Timer" : timer.activity), running for \(spokenElapsed(from: started, to: ctx.date))")
                    }
                    .padding(.leading, 8).padding(.vertical, 4)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Button {
                        busy = true
                        Task { await model.stopTimer(); busy = false }
                    } label: {
                        Label("Stop", systemImage: "stop.fill")
                    }
                    .buttonStyle(PrimaryButtonStyle(fullWidth: typeSize.isAccessibilitySize))
                    .fixedSize(horizontal: !typeSize.isAccessibilitySize, vertical: false)
                    .accessibilityHint("Stops the timer and logs the time")
                    .disabled(busy)
                }
            } else {
                let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 8)) : AnyLayout(HStackLayout(spacing: 8))
                layout {
                    Menu {
                        Picker("Activity", selection: $activity) {
                            ForEach(activities, id: \.self) { Text($0).tag($0) }
                        }
                    } label: {
                        HStack(spacing: 8) {
                            Text(activity.isEmpty ? "Choose activity" : activity)
                                .foregroundStyle(activity.isEmpty ? Theme.text3 : Theme.text)
                                .lineLimit(1)
                            Spacer(minLength: 4)
                            Image(systemName: "chevron.up.chevron.down").font(.caption.weight(.semibold))
                                .foregroundStyle(Theme.text3).accessibilityHidden(true)
                        }
                        .padding(.horizontal, 14).frame(minHeight: 48)
                        .background(Theme.surface2, in: .control)
                        .contentShape(.control)
                    }
                    .accessibilityLabel("Activity")
                    .accessibilityValue(activity.isEmpty ? "None chosen" : activity)
                    Button {
                        busy = true
                        Task { await model.startTimer(activity: activity); busy = false }
                    } label: {
                        Label("Start", systemImage: "play.fill")
                    }
                    .buttonStyle(PrimaryButtonStyle(fullWidth: typeSize.isAccessibilitySize))
                    .fixedSize(horizontal: !typeSize.isAccessibilitySize, vertical: false)
                    .accessibilityLabel("Start timer")
                    .disabled(busy)
                }
                .onAppear { if activity.isEmpty { activity = activities.first ?? "" } }
            }
        }
    }

    private func elapsed(from start: Date, to now: Date) -> String {
        let s = max(0, Int(now.timeIntervalSince(start)))
        return String(format: "%d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
    }

    private func spokenElapsed(from start: Date, to now: Date) -> String {
        let m = max(0, Int(now.timeIntervalSince(start)) / 60)
        let h = m / 60
        return h > 0 ? "\(h) hours \(m % 60) minutes" : "\(m) minutes"
    }
}

private struct WeekCard: View {
    let week: WeekSummary
    private let letters = ["M", "T", "W", "T", "F", "S", "S"]
    private let names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    @ScaledMetric(relativeTo: .body) private var barHeight: CGFloat = 64

    var body: some View {
        Card {
            VStack(alignment: .leading, spacing: 12) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) { title; Spacer(minLength: 8); total }
                    VStack(alignment: .leading, spacing: 2) { title; total }
                }
                ProgressView(value: min(week.hours, week.target), total: max(week.target, 1))
                    .tint(Theme.accent)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("This week")
            .accessibilityValue("\(Hours.short(week.hours)) of \(Hours.short(week.target)) hours")

            HStack(alignment: .bottom, spacing: 8) {
                ForEach(Array(week.days.enumerated()), id: \.offset) { i, d in
                    VStack(spacing: 6) {
                        GeometryReader { geo in
                            VStack {
                                Spacer(minLength: 0)
                                RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    .fill(d.isToday ? AnyShapeStyle(Theme.gradient) : AnyShapeStyle(d.hours > 0 ? Theme.accent.opacity(0.45) : Theme.surface2))
                                    .frame(height: max(6, geo.size.height * min(d.hours / 10, 1)))
                            }
                        }
                        .frame(height: min(barHeight, 96))
                        Text(i < letters.count ? letters[i] : "")
                            .font(.caption.weight(d.isToday ? .bold : .regular))
                            .foregroundStyle(d.isToday ? Theme.text : Theme.text3)
                            .lineLimit(1)
                            .minimumScaleFactor(0.8)
                    }
                    .frame(maxWidth: .infinity)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("\(i < names.count ? names[i] : "")\(d.isToday ? ", today" : "")")
                    .accessibilityValue("\(Hours.short(d.hours)) hours")
                }
            }
        }
    }

    private var title: some View {
        Text("This week").font(.headline).foregroundStyle(Theme.text)
    }

    private var total: some View {
        Text(Hours.short(week.hours))
            .font(.system(.title2, design: .rounded).weight(.bold)).monospacedDigit()
            .foregroundStyle(Theme.text)
        + Text(" / \(Hours.short(week.target)) h")
            .font(.subheadline).foregroundStyle(Theme.text3)
    }
}
