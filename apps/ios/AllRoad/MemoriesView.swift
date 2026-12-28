import SwiftUI

struct MemoriesView: View {
    @EnvironmentObject var model: AppModel
    @State private var query = ""
    @State private var showAdd = false

    private var filtered: [Memory] {
        let keyword = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !keyword.isEmpty else { return model.memories }
        return model.memories.filter { $0.content.localizedCaseInsensitiveContains(keyword) }
    }

    var body: some View {
        NavigationStack {
            List {
                if model.memories.isEmpty {
                    Text("还没有长期记忆。在对话中说「请记住：……」，或点击右上角手动添加。")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
                ForEach(filtered) { memory in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            Text(memoryKindLabel(memory.kind))
                                .font(.caption2)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Capsule().fill(Color.accentColor.opacity(0.14)))
                                .foregroundColor(.accentColor)
                            Spacer()
                            Text(formatShortDateTime(memory.updated_at))
                                .font(.caption2)
                                .foregroundColor(.secondary)
                        }
                        Text(memory.content)
                            .font(.subheadline)
                    }
                    .padding(.vertical, 2)
                    .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                        Button(role: .destructive) {
                            Task { await delete(memory) }
                        } label: {
                            Label("删除", systemImage: "trash")
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .searchable(text: $query, prompt: "搜索记忆内容")
            .navigationTitle("长期记忆")
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        showAdd = true
                    } label: {
                        Image(systemName: "plus")
                    }
                    .accessibilityLabel("添加记忆")
                }
            }
            .refreshable {
                await model.refreshMemories()
            }
            .sheet(isPresented: $showAdd) {
                AddMemorySheet()
            }
            .task {
                await model.refreshMemories()
            }
        }
    }

    private func delete(_ memory: Memory) async {
        do {
            try await model.client.deleteMemory(id: memory.id)
            await model.refreshMemories()
        } catch {
            model.bannerError = error.localizedDescription
        }
    }
}

struct AddMemorySheet: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var kind = "preference"
    @State private var content = ""
    @State private var busy = false
    @State private var errorText: String?

    private let kinds: [(String, String)] = [
        ("preference", "偏好习惯"),
        ("profile", "身份背景"),
        ("project", "项目约定"),
        ("fact", "其他事实"),
    ]

    var body: some View {
        NavigationStack {
            Form {
                Section("类型") {
                    Picker("类型", selection: $kind) {
                        ForEach(kinds, id: \.0) { item in
                            Text(item.1).tag(item.0)
                        }
                    }
                }
                Section("内容（一条独立、可脱离上下文理解的陈述）") {
                    TextEditor(text: $content)
                        .frame(minHeight: 100)
                }
                if let errorText {
                    Section {
                        Text(errorText).font(.footnote).foregroundColor(.red)
                    }
                }
            }
            .navigationTitle("添加记忆")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("取消") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(busy ? "保存中…" : "保存") {
                        save()
                    }
                    .disabled(busy || content.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }

    private func save() {
        let text = content.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        busy = true
        errorText = nil
        Task {
            do {
                _ = try await model.client.createMemory(kind: kind, content: text)
                await model.refreshMemories()
                dismiss()
            } catch {
                errorText = error.localizedDescription
            }
            busy = false
        }
    }
}
