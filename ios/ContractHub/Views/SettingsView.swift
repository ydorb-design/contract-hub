import SwiftUI

struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @State private var confirmUnpair = false

    var body: some View {
        @Bindable var model = model
        NavigationStack {
            Form {
                Section {
                    LabeledContent("Hub", value: model.demo ? "Sample data" : model.address)
                    LabeledContent("Status") {
                        if model.lastError != nil {
                            Label("Can't connect", systemImage: "exclamationmark.triangle.fill").foregroundStyle(Theme.red)
                        } else if let s = model.lastSynced {
                            Text("Updated \(s.formatted(.relative(presentation: .named)))").foregroundStyle(Theme.text2)
                        } else {
                            Text("Not checked yet").foregroundStyle(Theme.text3)
                        }
                    }
                    Button("Refresh now") { Task { await model.refreshAll() } }
                } header: {
                    Text("Connection")
                } footer: {
                    Text("Away from home, the phone reaches the hub through Tailscale. Keep the Tailscale app connected.")
                }
                .listRowBackground(Theme.surface)

                Section {
                    if model.notificationsAllowed == false {
                        Button {
                            Task {
                                if await ReminderScheduler.authorisation() == .notDetermined {
                                    await ReminderScheduler.requestPermission()
                                    await model.refreshReminders()
                                } else if let url = URL(string: UIApplication.openNotificationSettingsURLString) {
                                    openURL(url)
                                }
                            }
                        } label: {
                            Label("Turn on notifications", systemImage: "bell.badge")
                        }
                    }
                    Toggle("Meetings", isOn: $model.prefs.meetings)
                    if model.prefs.meetings {
                        Picker("Remind me", selection: $model.prefs.meetingLead) {
                            Text("When it starts").tag(0)
                            Text("5 min before").tag(5)
                            Text("10 min before").tag(10)
                            Text("15 min before").tag(15)
                            Text("30 min before").tag(30)
                        }
                    }
                    Toggle("Tasks due", isOn: $model.prefs.tasks)
                    Toggle("Timesheet due", isOn: $model.prefs.timesheet)
                    Toggle("Tracker update", isOn: $model.prefs.tracker)
                    if model.prefs.tasks || model.prefs.timesheet {
                        Picker("Morning reminders at", selection: $model.prefs.taskHour) {
                            ForEach([7, 8, 9, 10], id: \.self) { h in Text("\(h):00 am").tag(h) }
                        }
                    }
                    Button("Send a test notification") { Task { await ReminderScheduler.sendTest() } }
                } header: {
                    Text("Reminders")
                } footer: {
                    Text(model.notificationsAllowed == false
                         ? "Notifications are off for Contract Hub, so no reminders will show. Turn them on above."
                         : "\(model.scheduledCount) reminders are set for the next 7 days. The app refreshes them whenever you open it, and in the background when iOS allows, so a meeting added in the last few hours might be missed until you open the app.")
                }
                .listRowBackground(Theme.surface)

                Section {
                    if let expiry = InstallInfo.expiry {
                        LabeledContent("Install expires") {
                            Text(expiry.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).hour().minute()))
                                .foregroundStyle(expiry.timeIntervalSinceNow < 86_400 ? Theme.red : Theme.text2)
                        }
                    }
                    LabeledContent("Version", value: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0")
                } header: {
                    Text("This install")
                } footer: {
                    Text("With a free Apple ID, apps installed from Xcode stop opening after 7 days. You'll get a reminder the day before. To renew, plug in your iPhone and press Run in Xcode. Your settings stay.")
                }
                .listRowBackground(Theme.surface)

                Section {
                    if model.demo {
                        Button("Leave sample data") { model.leaveDemo() }
                    } else {
                        Button("Unpair this phone", role: .destructive) { confirmUnpair = true }
                    }
                }
                .listRowBackground(Theme.surface)
            }
            .scrollContentBackground(.hidden)
            .background(Theme.bg)
            .navigationTitle("Settings")
            .confirmationDialog("Unpair this phone?", isPresented: $confirmUnpair, titleVisibility: .visible) {
                Button("Unpair", role: .destructive) { model.unpair() }
            } message: {
                Text("Reminders stop until you scan the pairing code again.")
            }
        }
    }
}

struct PairingView: View {
    @Environment(AppModel.self) private var model
    @State private var address = ""
    @State private var key = ""
    @State private var error: String?
    @State private var busy = false
    @State private var manual = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                ZStack {
                    RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Theme.gradient)
                    Image(systemName: "checklist").font(.system(size: 34, weight: .semibold)).foregroundStyle(Theme.onAccent)
                }
                .frame(width: 76, height: 76)
                .accessibilityHidden(true)
                .padding(.top, 40)

                VStack(alignment: .leading, spacing: 8) {
                    Text("Connect to your hub")
                        .font(.largeTitle.weight(.bold)).foregroundStyle(Theme.text)
                        .accessibilityAddTraits(.isHeader)
                    Text("Meetings, tasks and hours from your contract hub, with reminders on this phone.")
                        .font(.body).foregroundStyle(Theme.text2)
                }

                VStack(alignment: .leading, spacing: 14) {
                    Step(n: 1, text: "On your computer, open the hub and go to Settings > iPhone app.")
                    Step(n: 2, text: "Turn it on to show a pairing code.")
                    Step(n: 3, text: "Point your iPhone camera at the code and tap the banner.")
                }
                .padding(Theme.cardPadding)
                .background(Theme.surface, in: .card)

                if let error = error ?? model.pairingError {
                    Label(error, systemImage: "exclamationmark.triangle.fill")
                        .font(.subheadline).foregroundStyle(Theme.red)
                        .fixedSize(horizontal: false, vertical: true)
                }

                DisclosureGroup(isExpanded: $manual) {
                    VStack(spacing: 12) {
                        TextField("Hub address, e.g. http://100.64.0.5:7091", text: $address)
                            .textContentType(.URL).keyboardType(.URL)
                            .textInputAutocapitalization(.never).autocorrectionDisabled()
                            .modifier(FieldStyle())
                        SecureField("Pairing key", text: $key)
                            .textInputAutocapitalization(.never).autocorrectionDisabled()
                            .modifier(FieldStyle())
                        Button {
                            busy = true
                            Task {
                                error = await model.pair(address: address, token: key)
                                busy = false
                            }
                        } label: {
                            if busy { ProgressView().tint(Theme.onAccent) } else { Text("Connect") }
                        }
                        .buttonStyle(PrimaryButtonStyle())
                        .disabled(address.isEmpty || key.isEmpty || busy)
                    }
                    .padding(.top, 12)
                } label: {
                    Text("Enter the address and key by hand").font(.subheadline.weight(.semibold)).foregroundStyle(Theme.text)
                }
                .tint(Theme.text2)

                VStack(alignment: .leading, spacing: 8) {
                    Button("Look around with sample data") { model.enterDemo() }
                        .buttonStyle(SecondaryButtonStyle())
                    Text("Made-up meetings and tasks, so you can try the app before pairing. Leave it from Settings.")
                        .font(.footnote).foregroundStyle(Theme.text3)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 40)
        }
        .background(Theme.bg)
    }
}

private struct FieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        content
            .padding(.horizontal, 14).frame(minHeight: 48)
            .background(Theme.surface, in: .control)
            .overlay(RoundedRectangle.control.strokeBorder(Theme.border, lineWidth: 1))
    }
}

private struct Step: View {
    let n: Int
    let text: String
    @ScaledMetric(relativeTo: .subheadline) private var size: CGFloat = 26

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Text("\(n)")
                .font(.subheadline.weight(.bold)).monospacedDigit()
                .foregroundStyle(Theme.onAccent)
                .frame(width: size, height: size)
                .background(Theme.gradient, in: Circle())
                .accessibilityHidden(true)
            Text(text).font(.body).foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Step \(n). \(text)")
    }
}
