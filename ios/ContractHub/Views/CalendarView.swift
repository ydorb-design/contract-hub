import SwiftUI

struct CalendarView: View {
    @Environment(AppModel.self) private var model

    private var days: [(Date, [HubEvent])] {
        let groups = Dictionary(grouping: model.events) { Calendar.current.startOfDay(for: $0.start) }
        return groups.keys.sorted().map { ($0, groups[$0]!.sorted { $0.start < $1.start }) }
    }

    var body: some View {
        NavigationStack {
            List {
                if let error = model.lastError {
                    ErrorBanner(message: error) { Task { await model.refreshAll() } }
                        .listRowBackground(Color.clear).listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                }
                ForEach(days, id: \.0) { day, events in
                    Section {
                        ForEach(events) { e in
                            if let noteID = e.noteId {
                                NavigationLink(value: NoteSummary(id: noteID, title: e.title, kind: "meeting", kindLabel: "Meeting notes",
                                                                  date: DayFormat.string(e.start), pinned: false, tags: "", preview: "")) {
                                    EventRow(event: e)
                                }
                                .accessibilityHint("Opens the meeting notes")
                                .listRowBackground(Theme.surface)
                            } else {
                                EventRow(event: e).listRowBackground(Theme.surface)
                            }
                        }
                    } header: {
                        Text(header(for: day))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(Calendar.current.isDateInToday(day) ? Theme.accentText : Theme.text2)
                            .textCase(nil)
                            .accessibilityAddTraits(.isHeader)
                    }
                }
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Theme.bg)
            .overlay {
                if model.events.isEmpty && model.lastError == nil {
                    EmptyState(icon: "calendar", title: "No meetings", message: "Nothing in the next two weeks. Meetings come from the calendar link in the hub's Settings.")
                }
            }
            .refreshable { await model.refreshAll() }
            .navigationTitle("Calendar")
            .navigationDestination(for: NoteSummary.self) { NoteDetailView(summary: $0) }
        }
    }

    private func header(for day: Date) -> String {
        let rel = DayFormat.relative(day)
        let full = day.formatted(.dateTime.weekday(.wide).day().month(.wide))
        return rel == "Today" || rel == "Tomorrow" ? "\(rel) · \(full)" : full
    }
}
