import SwiftUI
import UserNotifications

@main
struct ContractHubApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model: AppModel
    @Environment(\.scenePhase) private var phase

    init() {
        let args = ProcessInfo.processInfo.arguments
        let m = AppModel(demo: args.contains("-demo") || UserDefaults.standard.bool(forKey: "hub.demo"))
        if let i = args.firstIndex(of: "-tab"), i + 1 < args.count {
            m.tab = ["calendar": .calendar, "tasks": .tasks, "notes": .notes, "settings": .settings][args[i + 1]] ?? .today
        }
        // Screenshot hooks used by CI: -note <id> opens a note, -sheet capture|addtask opens a sheet.
        if let i = args.firstIndex(of: "-note"), i + 1 < args.count { m.launchNoteID = Int(args[i + 1]) }
        if let i = args.firstIndex(of: "-sheet"), i + 1 < args.count { m.launchSheet = args[i + 1] }
        _model = State(initialValue: m)
        AppDelegate.model = m
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .onOpenURL { url in Task { await model.handle(url: url) } }
        }
        .onChange(of: phase) { _, newPhase in
            if newPhase == .active { Task { await model.refreshAll() } }
        }
        .backgroundTask(.appRefresh(ReminderScheduler.refreshTaskID)) {
            await model.refreshReminders()
        }
    }
}

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    @MainActor static var model: AppModel?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        ReminderScheduler.registerCategories()
        return true
    }

    // Show reminders as banners even when the app is open.
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let content = response.notification.request.content
        let link = content.userInfo["link"] as? String ?? "today"
        let action = response.actionIdentifier
        Task { @MainActor in
            await Self.handle(action: action, link: link, content: content)
            completionHandler()
        }
    }

    @MainActor
    private static func handle(action: String, link: String, content: UNNotificationContent) async {
        switch action {
        case ReminderScheduler.Action.done:
            if link.hasPrefix("task/"), let id = Int(link.dropFirst(5)) {
                await model?.completeTask(id: id)
            }
        case ReminderScheduler.Action.snooze:
            await ReminderScheduler.snooze(content)
        default:
            model?.open(link: link)
        }
    }
}
