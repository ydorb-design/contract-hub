import Foundation

// Shapes returned by the hub's /api/v1 endpoints (app/mobile_api.py).

struct Ping: Decodable {
    let ok: Bool
    let apiVersion: Int
    let name: String
    let project: String
}

struct HubEvent: Decodable, Identifiable, Hashable {
    let id: Int
    let title: String
    let start: Date
    let end: Date?
    let allDay: Bool
    let location: String
    let online: Bool
    let noteId: Int?
}

struct HubTask: Decodable, Identifiable, Hashable {
    let id: Int
    var title: String
    var status: String
    var priority: String
    var dueDate: String?
    var overdue: Bool
    var notes: String
    var `repeat`: String
    var repeatLabel: String
    var rolled: Bool?
    var stepsDone: Int? = nil
    var stepsTotal: Int? = nil

    var due: Date? { dueDate.flatMap(DayFormat.parse) }
    var isDone: Bool { status == "done" }
    var isHigh: Bool { priority == "high" }
}

struct WeekDay: Decodable, Hashable {
    let date: String
    let hours: Double
    let isToday: Bool
}

struct WeekSummary: Decodable {
    let start: String
    let hours: Double
    let target: Double
    let days: [WeekDay]
}

struct TimerState: Decodable {
    let running: Bool
    let startedAt: Date?
    let activity: String
    let description: String
    let loggedHours: Double?
}

struct TrackerState: Decodable {
    let due: Date?
    let overdue: Bool
    let url: String
}

struct TimesheetState: Decodable {
    let weekStart: String
    let due: String
    let hours: Double
}

struct TodaySummary: Decodable {
    let date: String
    let greeting: String
    let name: String
    let week: WeekSummary
    let nextMeeting: HubEvent?
    let meetingsToday: [HubEvent]
    let tasksDue: [HubTask]
    let tasksDoing: [HubTask]
    let timer: TimerState
    let activities: [String]
    let tracker: TrackerState?
    let timesheet: TimesheetState?
    var oneThing: OneThing? = nil
    var focus: FocusBlock? = nil
    var openCaptures: Int? = nil
}

struct OneThing: Decodable {
    let task: HubTask
    let picked: Bool
    let overdue: Bool
    let nextStep: String?
    let stepsDone: Int
    let stepsTotal: Int
}

struct FocusBlock: Decodable {
    let end: Date
    let minutes: Int
    let taskTitle: String?
}

struct NoteSummary: Decodable, Identifiable, Hashable {
    let id: Int
    let title: String
    let kind: String
    let kindLabel: String
    let date: String?
    let pinned: Bool
    let tags: String
    let preview: String
}

struct NoteDetail: Decodable {
    let id: Int
    let title: String
    let kindLabel: String
    let date: String?
    let tags: String
    let attendees: String
    let body: String
    var tldr: [String]? = nil
}

struct Reminder: Decodable, Identifiable {
    let id: String
    let kind: String
    let fireAt: Date
    let title: String
    let body: String
    let link: String
}

struct EventsResponse: Decodable { let events: [HubEvent] }
struct TasksResponse: Decodable { let tasks: [HubTask] }
struct NotesResponse: Decodable { let notes: [NoteSummary] }
struct RemindersResponse: Decodable { let reminders: [Reminder] }

/// "YYYY-MM-DD" dates from the hub, read in the phone's time zone.
enum DayFormat {
    private static let iso: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_AU_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    static func parse(_ s: String) -> Date? { iso.date(from: s) }
    static func string(_ d: Date) -> String { iso.string(from: d) }

    /// "Today", "Tomorrow", "Yesterday" or "Thu 11 Dec".
    static func relative(_ d: Date, now: Date = .now) -> String {
        let cal = Calendar.current
        if cal.isDateInToday(d) { return "Today" }
        if cal.isDateInTomorrow(d) { return "Tomorrow" }
        if cal.isDateInYesterday(d) { return "Yesterday" }
        return d.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated))
    }
}

extension Date {
    /// "9:30 am" in the Australian style.
    var clock: String {
        formatted(.dateTime.hour(.defaultDigits(amPM: .abbreviated)).minute().locale(Locale(identifier: "en_AU")))
    }
}
