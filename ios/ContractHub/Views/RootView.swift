import SwiftUI

struct RootView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        Group {
            if model.isPaired {
                TabView(selection: $model.tab) {
                    TodayView()
                        .tabItem { Label("Today", systemImage: "sun.max") }
                        .tag(Tab.today)
                    CalendarView()
                        .tabItem { Label("Calendar", systemImage: "calendar") }
                        .tag(Tab.calendar)
                    TasksView()
                        .tabItem { Label("Tasks", systemImage: "checklist") }
                        .tag(Tab.tasks)
                    NotesView()
                        .tabItem { Label("Notes", systemImage: "note.text") }
                        .tag(Tab.notes)
                    SettingsView()
                        .tabItem { Label("Settings", systemImage: "gearshape") }
                        .tag(Tab.settings)
                }
            } else {
                PairingView()
            }
        }
        .tint(Theme.accent)
        .overlay(alignment: .top) {
            if let toast = model.toast {
                Toast(text: toast)
                    .padding(.top, 8)
                    .transition(.move(edge: .top).combined(with: .opacity))
                    .task(id: toast) {
                        try? await Task.sleep(for: .seconds(2.2))
                        withAnimation { model.toast = nil }
                    }
                    .accessibilityAddTraits(.isStaticText)
            }
        }
        .animation(.spring(duration: 0.35), value: model.toast)
        .onChange(of: model.toast) { _, new in
            if let new { UIAccessibility.post(notification: .announcement, argument: new) }
        }
    }
}
