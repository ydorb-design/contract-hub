import SwiftUI

struct NotesView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var query = ""
    @State private var path: [NoteSummary] = []
    @State private var loaded = false

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if let error = model.lastError {
                    ErrorBanner(message: error) { Task { await model.loadNotes(query: query) } }
                        .listRowBackground(Color.clear).listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                }
                let pinned = model.notes.filter(\.pinned)
                let rest = query.isEmpty ? model.notes.filter { !$0.pinned } : model.notes
                if !pinned.isEmpty && query.isEmpty {
                    Section("Pinned") { rows(pinned) }
                }
                if !rest.isEmpty {
                    Section(query.isEmpty ? "Recent" : "Results") { rows(rest) }
                }
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Theme.bg)
            .overlay {
                if !loaded && model.notes.isEmpty {
                    ProgressView()
                } else if model.notes.isEmpty && model.lastError == nil {
                    EmptyState(icon: "note.text", title: query.isEmpty ? "No notes yet" : "No matches",
                               message: query.isEmpty ? "Notes you write in the hub show up here." : "Try another word, a person or a #tag.")
                }
            }
            .navigationTitle("Notes")
            .navigationDestination(for: NoteSummary.self) { NoteDetailView(summary: $0) }
            .searchable(text: $query, prompt: "Search notes, people, #tags")
            .task(id: query) {
                if !query.isEmpty { try? await Task.sleep(for: .milliseconds(300)) }
                guard !Task.isCancelled else { return }
                await model.loadNotes(query: query)
                loaded = true
            }
            .refreshable { await model.loadNotes(query: query) }
            .onAppear(perform: openLaunchNote)
            .onChange(of: model.notes) { _, _ in openLaunchNote() }
        }
    }

    private func meta(_ n: NoteSummary) -> String {
        var parts = [n.pinned ? "Pinned \(n.kindLabel.lowercased())" : n.kindLabel]
        if let d = n.date.flatMap(DayFormat.parse) { parts.append(DayFormat.relative(d)) }
        return parts.joined(separator: " · ")
    }

    /// Daily notes are titled 2026-12-09 in the hub; show them as a readable date.
    private func displayTitle(_ n: NoteSummary) -> String { Self.displayTitle(n.title, kind: n.kind) }

    static func displayTitle(_ title: String, kind: String) -> String {
        guard kind == "daily", let d = DayFormat.parse(title) else { return title }
        return d.formatted(.dateTime.weekday(.wide).day().month(.wide))
    }

    private func openLaunchNote() {
        if let id = model.launchNoteID, let n = model.notes.first(where: { $0.id == id }) {
            model.launchNoteID = nil
            path = [n]
        }
    }

    private func rows(_ notes: [NoteSummary]) -> some View {
        ForEach(notes) { n in
            NavigationLink(value: n) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(displayTitle(n)).font(.body.weight(.semibold)).foregroundStyle(Theme.text).lineLimit(2)
                    Text(meta(n))
                        .font(.footnote).foregroundStyle(Theme.text3)
                    if !n.preview.isEmpty {
                        Text(n.preview).font(.subheadline).foregroundStyle(Theme.text2).lineLimit(typeSize.isAccessibilitySize ? 4 : 2)
                    }
                }
                .padding(.vertical, 4)
                .accessibilityElement(children: .combine)
            }
            .listRowBackground(Theme.surface)
        }
    }
}

struct NoteDetailView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dynamicTypeSize) private var typeSize
    let summary: NoteSummary
    @State private var note: NoteDetail?
    @State private var error: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(summary.kindLabel.uppercased())
                        .font(.footnote.weight(.semibold)).tracking(0.6)
                        .foregroundStyle(Theme.accentText)
                    Text(NotesView.displayTitle(note?.title ?? summary.title, kind: summary.kind))
                        .font(.title.weight(.bold))
                        .fixedSize(horizontal: false, vertical: true)
                        .foregroundStyle(Theme.text)
                        .accessibilityAddTraits(.isHeader)
                    if !detailLine.isEmpty {
                        Text(detailLine)
                            .font(.subheadline).foregroundStyle(Theme.text3)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Divider().overlay(Theme.border)
                if let note {
                    if let points = note.tldr, !points.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            Text("TL;DR").font(.footnote.weight(.bold)).tracking(0.6).foregroundStyle(Theme.accentText)
                            ForEach(points, id: \.self) { p in
                                HStack(alignment: .firstTextBaseline, spacing: 10) {
                                    Text("•").foregroundStyle(Theme.accent).accessibilityHidden(true)
                                    Text(MarkdownView.attributed(p)).foregroundStyle(Theme.text)
                                }
                            }
                        }
                        .padding(14)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Theme.accentSoft, in: .card)
                        .accessibilityElement(children: .combine)
                    }
                    MarkdownView(text: note.body)
                } else if let error {
                    ErrorBanner(message: error) { Task { await load() } }
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
                }
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            .frame(maxWidth: 680, alignment: .leading)
        }
        .background(Theme.bg)
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
    }

    /// "Monday 7 December 2026 · Sam, Alex", wrapping as one sentence at large text sizes.
    private var detailLine: String {
        var parts: [String] = []
        if let d = summary.date.flatMap(DayFormat.parse) { parts.append(d.formatted(.dateTime.weekday(.wide).day().month(.wide).year())) }
        if let a = note?.attendees, !a.isEmpty { parts.append(a) }
        return parts.joined(separator: " · ")
    }

    private func load() async {
        do {
            note = try await model.note(summary.id)
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }
}
