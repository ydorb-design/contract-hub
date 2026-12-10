import Foundation
import Observation
import SwiftUI

enum Tab: Hashable { case today, calendar, tasks, notes, settings }

struct ReminderPrefs: Codable, Equatable {
    var meetings = true
    var meetingLead = 10
    var tasks = true
    var taskHour = 9
    var timesheet = true
    var tracker = true

    var kinds: String {
        [meetings ? "meetings" : nil, tasks ? "tasks" : nil, timesheet ? "timesheet" : nil, tracker ? "tracker" : nil]
            .compactMap { $0 }.joined(separator: ",")
    }
}

@Observable
@MainActor
final class AppModel {
    // Connection
    var address: String { didSet { UserDefaults.standard.set(address, forKey: "hub.address") } }
    private(set) var token: String
    var hubName = ""
    private(set) var demo: Bool
    var pairingError: String?

    // Data
    var today: TodaySummary?
    var events: [HubEvent] = []
    var tasks: [HubTask] = []
    var notes: [NoteSummary] = []

    // State
    var tab: Tab = .today
    var launchNoteID: Int?
    var launchSheet: String?
    var focusTaskID: Int?
    var isLoading = false
    var lastError: String?
    var toast: String?
    var lastSynced: Date?
    var scheduledCount = 0
    var notificationsAllowed: Bool?

    var prefs: ReminderPrefs {
        didSet {
            guard prefs != oldValue else { return }
            if let data = try? JSONEncoder().encode(prefs) { UserDefaults.standard.set(data, forKey: "hub.prefs") }
            Task { await refreshReminders() }
        }
    }

    var isPaired: Bool { demo || (!address.isEmpty && !token.isEmpty) }

    init(demo: Bool = false) {
        self.demo = demo
        address = UserDefaults.standard.string(forKey: "hub.address") ?? ""
        token = demo ? "" : Keychain.read()
        if let data = UserDefaults.standard.data(forKey: "hub.prefs"), let p = try? JSONDecoder().decode(ReminderPrefs.self, from: data) {
            prefs = p
        } else {
            prefs = ReminderPrefs()
        }
        if demo { DemoData.load(into: self) }
    }

    private func client() throws -> HubClient {
        guard !address.isEmpty, !token.isEmpty else { throw HubError.notPaired }
        return try HubClient(address: address, token: token)
    }

    // MARK: Pairing

    /// Handles contracthub://pair?url=...&token=... from the QR code in the hub's Settings.
    func handle(url: URL) async {
        guard url.scheme == "contracthub", url.host == "pair",
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems,
              let addr = items.first(where: { $0.name == "url" })?.value,
              let tok = items.first(where: { $0.name == "token" })?.value else { return }
        let wasPaired = isPaired && !demo
        pairingError = await pair(address: addr, token: tok)
        if let err = pairingError, wasPaired { lastError = "Couldn't pair with that code. \(err)" }
    }

    /// Checks the address and key work, then saves them. Returns an error message if not.
    func pair(address addr: String, token tok: String) async -> String? {
        do {
            let c = try HubClient(address: addr, token: tok.trimmingCharacters(in: .whitespacesAndNewlines))
            let ping: Ping = try await c.get("/ping")
            if demo {
                demo = false
                UserDefaults.standard.set(false, forKey: "hub.demo")
            }
            address = c.baseURL.absoluteString
            token = c.token
            Keychain.save(c.token)
            hubName = ping.name
            lastError = nil
            pairingError = nil
            tab = .today
            toast = "Paired with your hub"
            if await ReminderScheduler.authorisation() == .notDetermined {
                await ReminderScheduler.requestPermission()
            }
            await refreshAll()
            return nil
        } catch {
            return error.localizedDescription
        }
    }

    func enterDemo() {
        UserDefaults.standard.set(true, forKey: "hub.demo")
        demo = true
        DemoData.load(into: self)
        tab = .today
    }

    func leaveDemo() {
        UserDefaults.standard.set(false, forKey: "hub.demo")
        demo = false
        today = nil; events = []; tasks = []; notes = []
        lastSynced = nil
        tab = .today
        Task { await refreshAll() }
    }

    func unpair() {
        token = ""
        Keychain.save("")
        today = nil; events = []; tasks = []; notes = []
        ReminderScheduler.clearAll()
        scheduledCount = 0
    }

    // MARK: Loading

    func refreshAll() async {
        guard !demo else { return }
        guard isPaired else { return }
        isLoading = true
        defer { isLoading = false }
        do {
            let c = try client()
            async let t: TodaySummary = c.get("/today")
            async let e: EventsResponse = c.get("/events", query: ["days": "14"])
            async let k: TasksResponse = c.get("/tasks")
            today = try await t
            events = try await e.events
            tasks = try await k.tasks
            lastSynced = .now
            lastError = nil
        } catch {
            lastError = error.localizedDescription
        }
        await refreshReminders()
    }

    func refreshReminders() async {
        notificationsAllowed = await ReminderScheduler.authorisation() == .authorized
        ReminderScheduler.scheduleExpiryReminder()
        ReminderScheduler.scheduleBackgroundRefresh()
        guard !demo, isPaired else { return }
        do {
            let r: RemindersResponse = try await client().get("/reminders", query: [
                "days": "7", "meeting_lead": String(prefs.meetingLead), "task_hour": String(prefs.taskHour), "kinds": prefs.kinds,
            ])
            scheduledCount = await ReminderScheduler.replace(with: r.reminders)
        } catch {
            // Keep the reminders already scheduled if the hub can't be reached.
        }
    }

    func loadNotes(query: String = "") async {
        guard !demo else {
            notes = query.isEmpty ? DemoData.notes : DemoData.notes.filter { $0.title.localizedCaseInsensitiveContains(query) || $0.preview.localizedCaseInsensitiveContains(query) }
            return
        }
        do {
            let r: NotesResponse = try await client().get("/notes", query: query.isEmpty ? [:] : ["q": query])
            notes = r.notes
        } catch {
            lastError = error.localizedDescription
        }
    }

    func note(_ id: Int) async throws -> NoteDetail {
        if demo { return DemoData.noteDetail(id) }
        return try await client().get("/notes/\(id)")
    }

    // MARK: Actions

    func setStatus(_ task: HubTask, _ status: String) async {
        if demo {
            if let i = tasks.firstIndex(where: { $0.id == task.id }) { tasks[i].status = status }
            if status == "done" { tasks.removeAll { $0.id == task.id } }
            return
        }
        do {
            let updated: HubTask = try await client().post("/tasks/\(task.id)/status", body: ["status": status])
            if updated.rolled == true, let next = updated.due {
                toast = "Done. Next one is \(DayFormat.relative(next).lowercased())."
            } else if status == "done" {
                toast = "Done"
            }
            await refreshAll()
        } catch {
            lastError = error.localizedDescription
        }
    }

    /// Called from a notification's "Mark done" button, possibly while the app is in the background.
    func completeTask(id: Int) async {
        guard !demo, let c = try? client() else { return }
        let _: HubTask? = try? await c.post("/tasks/\(id)/status", body: ["status": "done"])
        await refreshReminders()
    }

    func addTask(title: String, due: Date?, priority: String, status: String = "todo") async -> Bool {
        if demo { return true }
        var body = ["title": title, "priority": priority, "status": status]
        if let due { body["due_date"] = DayFormat.string(due) }
        do {
            let _: HubTask = try await client().post("/tasks", body: body)
            toast = status == "backlog" ? "Added to backlog" : "Task added"
            await refreshAll()
            return true
        } catch {
            lastError = error.localizedDescription
            return false
        }
    }

    func startTimer(activity: String) async {
        if demo { return }
        do {
            let _: TimerState = try await client().post("/timer/start", body: ["activity": activity])
            await refreshAll()
        } catch { lastError = error.localizedDescription }
    }

    func stopTimer() async {
        if demo { return }
        do {
            let r: TimerState = try await client().post("/timer/stop")
            if let h = r.loggedHours, h > 0 { toast = "Logged \(Hours.text(h))" }
            await refreshAll()
        } catch { lastError = error.localizedDescription }
    }

    /// Quick capture: lands in the hub's capture box on Today, to sort later.
    func capture(_ text: String) async -> String? {
        if demo { toast = "Captured"; return nil }
        struct Captured: Decodable { let ok: Bool; let open: Int }
        do {
            let r: Captured = try await client().post("/capture", body: ["body": text])
            toast = "Captured. \(r.open) waiting in the hub."
            await refreshAll()
            return nil
        } catch {
            return error.localizedDescription
        }
    }

    // MARK: Deep links from notifications

    func open(link: String) {
        let parts = link.split(separator: "/")
        switch parts.first {
        case "task":
            tab = .tasks
            focusTaskID = parts.count > 1 ? Int(parts[1]) : nil
        case "event": tab = .calendar
        default: tab = .today
        }
    }
}

enum Hours {
    /// 7.5 -> "7.5 h", 0.25 -> "15 min"
    static func text(_ h: Double) -> String {
        if h > 0, h < 1 { return "\(Int((h * 60).rounded())) min" }
        return "\(short(h)) h"
    }

    /// 7 -> "7", 7.5 -> "7.5", 7.25 -> "7.25"
    static func short(_ h: Double) -> String {
        var s = String(format: "%.2f", h)
        while s.hasSuffix("0") { s.removeLast() }
        if s.hasSuffix(".") { s.removeLast() }
        return s
    }
}
