import Foundation

/// Made-up sample data for "Look around with sample data" and screenshots.
/// Keep it generic: this repo is public.
@MainActor
enum DemoData {
    private static func at(_ dayOffset: Int, _ hour: Int, _ minute: Int = 0) -> Date {
        let cal = Calendar.current
        let day = cal.date(byAdding: .day, value: dayOffset, to: cal.startOfDay(for: .now))!
        return cal.date(bySettingHour: hour, minute: minute, second: 0, of: day)!
    }

    private static func day(_ offset: Int) -> String {
        DayFormat.string(Calendar.current.date(byAdding: .day, value: offset, to: .now)!)
    }

    static let events: [HubEvent] = [
        HubEvent(id: 1, title: "Design huddle", start: at(0, 10), end: at(0, 10, 30), allDay: false, location: "", online: true, noteId: nil),
        HubEvent(id: 2, title: "Form patterns review", start: at(0, 13, 30), end: at(0, 14, 30), allDay: false, location: "Level 3, Room 2", online: false, noteId: 4),
        HubEvent(id: 3, title: "Weekly check-in", start: at(0, 16), end: at(0, 16, 30), allDay: false, location: "", online: true, noteId: nil),
        HubEvent(id: 4, title: "Usability testing plan", start: at(1, 9, 30), end: at(1, 10, 30), allDay: false, location: "", online: true, noteId: nil),
        HubEvent(id: 5, title: "Content design sync", start: at(1, 14), end: at(1, 15), allDay: false, location: "", online: true, noteId: nil),
        HubEvent(id: 6, title: "Showcase", start: at(3, 11), end: at(3, 12), allDay: false, location: "Main boardroom", online: false, noteId: nil),
    ]

    static let tasks: [HubTask] = [
        HubTask(id: 1, title: "Update the deliverable tracker", status: "todo", priority: "high", dueDate: day(0), overdue: false, notes: "", repeat: "weekly", repeatLabel: "Every week", rolled: nil),
        HubTask(id: 2, title: "Send wireframe feedback", status: "todo", priority: "normal", dueDate: day(-1), overdue: true, notes: "", repeat: "", repeatLabel: "", rolled: nil),
        HubTask(id: 3, title: "Audit error message patterns", status: "doing", priority: "normal", dueDate: day(2), overdue: false, notes: "", repeat: "", repeatLabel: "", rolled: nil),
        HubTask(id: 4, title: "Draft research questions", status: "todo", priority: "normal", dueDate: day(1), overdue: false, notes: "", repeat: "", repeatLabel: "", rolled: nil),
        HubTask(id: 5, title: "Book usability participants", status: "todo", priority: "low", dueDate: day(5), overdue: false, notes: "", repeat: "", repeatLabel: "", rolled: nil),
        HubTask(id: 7, title: "Explore a dark mode for the form library", status: "backlog", priority: "low", dueDate: nil, overdue: false, notes: "", repeat: "", repeatLabel: "", rolled: nil),
        HubTask(id: 6, title: "Tidy component naming", status: "todo", priority: "normal", dueDate: nil, overdue: false, notes: "", repeat: "", repeatLabel: "", rolled: nil),
    ]

    static let notes: [NoteSummary] = [
        NoteSummary(id: 1, title: "Don't know yet", kind: "doc", kindLabel: "Docs", date: day(-2), pinned: true, tags: "#question", preview: "Open questions to ask the team this week"),
        NoteSummary(id: 2, title: day(0), kind: "daily", kindLabel: "Daily notes", date: day(0), pinned: false, tags: "", preview: "Focus: form patterns, error states"),
        NoteSummary(id: 3, title: "Design huddle", kind: "meeting", kindLabel: "Meeting notes", date: day(-1), pinned: false, tags: "#forms", preview: "Agreed to start with the address pattern"),
        NoteSummary(id: 4, title: "Form patterns review", kind: "meeting", kindLabel: "Meeting notes", date: day(-3), pinned: false, tags: "#forms #a11y", preview: "Error summary at the top, inline errors under fields"),
        NoteSummary(id: 5, title: "Design system primer", kind: "doc", kindLabel: "Docs", date: day(-6), pinned: false, tags: "#design-system", preview: "Grid, breakpoints and spacing tokens"),
    ]

    static func noteDetail(_ id: Int) -> NoteDetail {
        let n = notes.first { $0.id == id } ?? notes[0]
        let body = """
        ## Summary
        Agreed to start with the **address pattern**, then error states. See [[Design system primer]] for spacing.

        ## Decisions
        - Error summary sits at the top of the page
        - Inline errors go *under* the field, not beside it
        - Keep labels above inputs on all breakpoints

        ## Actions
        - [ ] Share the draft pattern with [[Sam]]
        - [x] Check contrast on the error red
        - [ ] Add the pattern to #forms

        > Test with a screen reader before the showcase.
        """
        return NoteDetail(id: n.id, title: n.title, kindLabel: n.kindLabel, date: n.date, tags: n.tags, attendees: "Sam, Alex", body: body)
    }

    static func load(into m: AppModel) {
        let cal = Calendar.current
        let monday = cal.date(from: cal.dateComponents([.yearForWeekOfYear, .weekOfYear], from: .now)) ?? .now
        let hours = [8.0, 7.5, 8.0, 3.5, 0, 0, 0]
        let todayIndex = (cal.component(.weekday, from: .now) + 5) % 7
        let days = (0..<7).map { i -> WeekDay in
            let d = cal.date(byAdding: .day, value: i, to: monday)!
            return WeekDay(date: DayFormat.string(d), hours: i < todayIndex ? hours[i] : (i == todayIndex ? 3.5 : 0), isToday: i == todayIndex)
        }
        let todays = events.filter { cal.isDateInToday($0.start) }
        m.today = TodaySummary(
            date: DayFormat.string(.now), greeting: "Good morning", name: "Sam",
            week: WeekSummary(start: DayFormat.string(monday), hours: days.reduce(0) { $0 + $1.hours }, target: 38, days: days),
            nextMeeting: todays.first, meetingsToday: todays,
            tasksDue: tasks.filter { ($0.dueDate ?? "9999") <= DayFormat.string(.now) && $0.status != "done" },
            tasksDoing: tasks.filter { $0.status == "doing" },
            timer: TimerState(running: true, startedAt: Date(timeIntervalSinceNow: -(52 * 60)), activity: "Design", description: "", loggedHours: nil),
            activities: ["Design", "Research", "Workshops", "Meetings", "Admin"],
            tracker: TrackerState(due: at(0, 12), overdue: false, url: ""),
            timesheet: nil,
            oneThing: OneThing(task: tasks[2], picked: true, overdue: false, nextStep: "List every error message in the address form", stepsDone: 1, stepsTotal: 4),
            focus: nil, openCaptures: 2)
        m.events = events
        m.tasks = tasks
        m.notes = notes
        m.lastSynced = .now
        m.scheduledCount = 14
        m.notificationsAllowed = true
    }
}
