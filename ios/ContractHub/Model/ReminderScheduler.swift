import Foundation
import UserNotifications
import BackgroundTasks

/// Turns the hub's reminder list into local notifications on the phone.
/// No Apple push service: the phone schedules them itself, so a free Apple ID is enough.
enum ReminderScheduler {
    static let refreshTaskID = "hub.refresh-reminders"
    static let prefix = "hub."
    static let expiryID = "app.install-expiry"
    /// iOS keeps at most 64 pending notifications per app. Leave room for the expiry reminder.
    static let cap = 60

    enum Category {
        static let task = "TASK"
        static let meeting = "MEETING"
    }

    enum Action {
        static let done = "TASK_DONE"
        static let snooze = "SNOOZE_10"
    }

    static func registerCategories() {
        let done = UNNotificationAction(identifier: Action.done, title: "Mark done", options: [], icon: UNNotificationActionIcon(systemImageName: "checkmark.circle"))
        let snooze = UNNotificationAction(identifier: Action.snooze, title: "Remind me in 10 min", options: [], icon: UNNotificationActionIcon(systemImageName: "clock"))
        UNUserNotificationCenter.current().setNotificationCategories([
            UNNotificationCategory(identifier: Category.task, actions: [done, snooze], intentIdentifiers: []),
            UNNotificationCategory(identifier: Category.meeting, actions: [snooze], intentIdentifiers: []),
        ])
    }

    static func authorisation() async -> UNAuthorizationStatus {
        await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
    }

    @discardableResult
    static func requestPermission() async -> Bool {
        (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
    }

    /// Replaces every hub reminder with the new list. Returns how many were scheduled.
    @discardableResult
    static func replace(with reminders: [Reminder]) async -> Int {
        let center = UNUserNotificationCenter.current()
        let pending = await center.pendingNotificationRequests()
        center.removePendingNotificationRequests(withIdentifiers: pending.map(\.identifier).filter { $0.hasPrefix(prefix) })
        var count = 0
        for r in reminders.sorted(by: { $0.fireAt < $1.fireAt }) where r.fireAt > .now {
            guard count < cap else { break }
            let content = UNMutableNotificationContent()
            content.title = r.title
            content.body = r.body
            content.sound = .default
            content.threadIdentifier = r.kind
            content.userInfo = ["link": r.link]
            content.categoryIdentifier = r.kind == "task" ? Category.task : (r.kind == "meeting" ? Category.meeting : "")
            content.interruptionLevel = .active
            let comps = Calendar.current.dateComponents([.year, .month, .day, .hour, .minute, .second], from: r.fireAt)
            let trigger = UNCalendarNotificationTrigger(dateMatching: comps, repeats: false)
            try? await center.add(UNNotificationRequest(identifier: prefix + r.id, content: content, trigger: trigger))
            count += 1
        }
        return count
    }

    static func clearAll() {
        let center = UNUserNotificationCenter.current()
        Task {
            let pending = await center.pendingNotificationRequests()
            center.removePendingNotificationRequests(withIdentifiers: pending.map(\.identifier).filter { $0.hasPrefix(prefix) })
        }
    }

    static func snooze(_ content: UNNotificationContent, minutes: Int = 10) async {
        let copy = (content.mutableCopy() as? UNMutableNotificationContent) ?? UNMutableNotificationContent()
        let trigger = UNTimeIntervalNotificationTrigger(timeInterval: TimeInterval(minutes * 60), repeats: false)
        try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "snooze." + UUID().uuidString, content: copy, trigger: trigger))
    }

    static func sendTest() async {
        let content = UNMutableNotificationContent()
        content.title = "Reminders are working"
        content.body = "This is what a meeting or task reminder from your hub will look like."
        content.sound = .default
        let trigger = UNTimeIntervalNotificationTrigger(timeInterval: 5, repeats: false)
        try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "test." + UUID().uuidString, content: content, trigger: trigger))
    }

    /// Asks iOS to wake the app now and then to pick up new meetings and tasks.
    /// iOS decides when (usually a few times a day for apps you use), so it's best effort.
    static func scheduleBackgroundRefresh() {
        let request = BGAppRefreshTaskRequest(identifier: refreshTaskID)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 60 * 60)
        try? BGTaskScheduler.shared.submit(request)
    }

    // MARK: Free Apple ID install expiry

    /// Free Apple ID installs stop opening after 7 days. Remind the day before, at 9 am.
    static func scheduleExpiryReminder() {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [expiryID])
        guard let expiry = InstallInfo.expiry else { return }
        let dayBefore = Calendar.current.date(byAdding: .day, value: -1, to: expiry) ?? expiry
        var comps = Calendar.current.dateComponents([.year, .month, .day], from: dayBefore)
        comps.hour = 9
        guard let fire = Calendar.current.date(from: comps), fire > .now else { return }
        let content = UNMutableNotificationContent()
        content.title = "Contract Hub needs a refresh"
        // Fires the day before, so "tomorrow" is always right when it shows.
        content.body = "The app stops opening tomorrow at \(expiry.clock). Plug in your iPhone and press Run in Xcode to renew it for another week."
        content.sound = .default
        center.add(UNNotificationRequest(identifier: expiryID, content: content,
                                         trigger: UNCalendarNotificationTrigger(dateMatching: Calendar.current.dateComponents([.year, .month, .day, .hour, .minute], from: fire), repeats: false)))
    }
}

/// Reads the install's provisioning profile to find when a free Apple ID install expires.
enum InstallInfo {
    static let expiry: Date? = {
        guard let url = Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision"),
              let data = try? Data(contentsOf: url) else { return nil }
        let text = String(decoding: data, as: UTF8.self)
        guard let start = text.range(of: "<?xml"), let end = text.range(of: "</plist>") else { return nil }
        let xml = Data(text[start.lowerBound..<end.upperBound].utf8)
        guard let plist = try? PropertyListSerialization.propertyList(from: xml, format: nil) as? [String: Any] else { return nil }
        return plist["ExpirationDate"] as? Date
    }()
}
