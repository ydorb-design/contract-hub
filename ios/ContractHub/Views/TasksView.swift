import SwiftUI

struct TasksView: View {
    @Environment(AppModel.self) private var model
    @State private var adding = false

    private var sections: [(String, [HubTask])] {
        let today = DayFormat.string(.now)
        let open = model.tasks.filter { !$0.isDone }
        let doing = open.filter { $0.status == "doing" }
        let rest = open.filter { $0.status != "doing" && $0.status != "backlog" }
        let backlog = open.filter { $0.status == "backlog" }
        // Worked out on the phone too, so a task due yesterday still lands in Overdue if the app
        // was left open past midnight before the next refresh.
        let isOverdue: (HubTask) -> Bool = { $0.overdue || (!($0.dueDate ?? "").isEmpty && $0.dueDate! < today) }
        let overdue = rest.filter(isOverdue)
        let dueToday = rest.filter { !isOverdue($0) && $0.dueDate == today }
        // Repeating tasks that aren't due yet get their own section, like the Recurring column on the web.
        let upcoming = rest.filter { ($0.dueDate ?? "") > today && $0.`repeat`.isEmpty }
        let recurring = rest.filter { ($0.dueDate ?? "") > today && !$0.`repeat`.isEmpty }
        let someday = rest.filter { ($0.dueDate ?? "").isEmpty }
        return [("In progress", doing), ("Overdue", overdue), ("Today", dueToday), ("Coming up", upcoming), ("No date", someday),
                ("Recurring", recurring), ("Backlog", backlog)]
            .filter { !$0.1.isEmpty }
    }

    var body: some View {
        NavigationStack {
            ScrollViewReader { proxy in
                List {
                    if let error = model.lastError {
                        ErrorBanner(message: error) { Task { await model.refreshAll() } }
                            .listRowBackground(Color.clear).listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                    }
                    ForEach(sections, id: \.0) { title, tasks in
                        Section {
                            ForEach(tasks) { task in
                                TaskRow(task: task)
                                    .id(task.id)
                                    .listRowInsets(EdgeInsets(top: 0, leading: 4, bottom: 0, trailing: 8))
                                    .listRowBackground(model.focusTaskID == task.id ? Theme.accentSoft : Theme.surface)
                                    .swipeActions(edge: .trailing) {
                                        Button { Task { await model.setStatus(task, "done") } } label: { Label("Done", systemImage: "checkmark") }
                                            .tint(.green)
                                    }
                                    .swipeActions(edge: .leading) {
                                        if task.status == "doing" {
                                            Button { Task { await model.setStatus(task, "todo") } } label: { Label("To do", systemImage: "circle") }
                                                .tint(.gray)
                                        } else if task.status == "backlog" {
                                            Button { Task { await model.setStatus(task, "todo") } } label: { Label("Plan it", systemImage: "arrow.up.circle") }
                                                .tint(.blue)
                                        } else {
                                            Button { Task { await model.setStatus(task, "doing") } } label: { Label("Start", systemImage: "circle.lefthalf.filled") }
                                                .tint(.purple)
                                            Button { Task { await model.setStatus(task, "backlog") } } label: { Label("Later", systemImage: "tray") }
                                                .tint(.gray)
                                        }
                                    }
                            }
                        } header: {
                            HStack {
                                Text(title)
                                Spacer()
                                Text("\(tasks.count)").monospacedDigit()
                            }
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(title == "Overdue" ? Theme.red : Theme.text2)
                            .textCase(nil)
                            .accessibilityElement(children: .ignore)
                            .accessibilityLabel("\(title), \(tasks.count) \(tasks.count == 1 ? "task" : "tasks")")
                            .accessibilityAddTraits(.isHeader)
                        }
                    }
                }
                .listStyle(.insetGrouped)
                .scrollContentBackground(.hidden)
                .background(Theme.bg)
                .overlay {
                    if sections.isEmpty && model.lastError == nil {
                        EmptyState(icon: "checkmark.circle", title: "All clear", message: "No open tasks. Add one with the + button.")
                    }
                }
                .refreshable { await model.refreshAll() }
                .onChange(of: model.focusTaskID) { _, id in
                    guard let id else { return }
                    withAnimation { proxy.scrollTo(id, anchor: .center) }
                    Task { try? await Task.sleep(for: .seconds(2.5)); model.focusTaskID = nil }
                }
            }
            .navigationTitle("Tasks")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { adding = true } label: { Label("Add task", systemImage: "plus") }
                }
            }
            .sheet(isPresented: $adding) { AddTaskSheet() }
            .onAppear {
                if model.launchSheet == "addtask" { model.launchSheet = nil; adding = true }
            }
        }
    }
}

struct AddTaskSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var title = ""
    @State private var list = "todo"
    @State private var hasDue = true
    @State private var due = Date.now
    @State private var priority = "normal"
    @State private var saving = false
    @FocusState private var focused: Bool

    private var trimmed: String { title.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("What needs doing?", text: $title, axis: .vertical)
                        .focused($focused)
                        .accessibilityLabel("Task title")
                }
                .listRowBackground(Theme.surface)
                Section {
                    Picker("Add to", selection: $list) {
                        Text("To do").tag("todo")
                        Text("Backlog").tag("backlog")
                    }
                    .onChange(of: list) { _, new in withAnimation { hasDue = new == "todo" } }
                    Toggle("Due date", isOn: $hasDue.animation())
                    if hasDue {
                        if typeSize.isAccessibilitySize {
                            VStack(alignment: .leading, spacing: 6) {
                                Text("Due")
                                DatePicker("Due", selection: $due, displayedComponents: .date).labelsHidden()
                            }
                        } else {
                            DatePicker("Due", selection: $due, displayedComponents: .date)
                        }
                    }
                } footer: {
                    if list == "backlog" {
                        Text("Backlog tasks stay off Today and out of reminders until you plan them.")
                    }
                }
                .listRowBackground(Theme.surface)
                Section("Priority") {
                    Picker("Priority", selection: $priority) {
                        Text("Low").tag("low")
                        Text("Normal").tag("normal")
                        Text("High").tag("high")
                    }
                    .modifier(PriorityPickerStyle(segmented: !typeSize.isAccessibilitySize))
                }
                .listRowBackground(Theme.surface)
            }
            .scrollContentBackground(.hidden)
            .background(Theme.bg)
            .navigationTitle("New task")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        saving = true
                        Task {
                            if await model.addTask(title: trimmed, due: hasDue ? due : nil, priority: priority, status: list) {
                                dismiss()
                            }
                            saving = false
                        }
                    }
                    .fontWeight(.semibold)
                    .disabled(trimmed.isEmpty || saving)
                }
            }
            .onAppear { focused = true }
        }
        .presentationDetents([.medium, .large])
    }
}

/// Segmented at normal text sizes; a menu at accessibility sizes, where segments would truncate.
private struct PriorityPickerStyle: ViewModifier {
    let segmented: Bool
    func body(content: Content) -> some View {
        if segmented {
            content.pickerStyle(.segmented).labelsHidden()
        } else {
            content.pickerStyle(.menu)
        }
    }
}
