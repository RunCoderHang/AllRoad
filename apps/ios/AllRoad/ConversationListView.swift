import SwiftUI

struct ConversationListView: View {
    @EnvironmentObject var model: AppModel
    @State private var path: [Conversation] = []
    @State private var creating = false

    private var groups: [ConversationGroup] {
        groupConversationsByDay(model.conversations)
    }

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if let banner = model.bannerError {
                    Section {
                        Text(banner)
                            .font(.footnote)
                            .foregroundColor(.red)
                    }
                }
                ForEach(groups) { group in
                    Section {
                        ForEach(group.items) { conversation in
                            NavigationLink(value: conversation) {
                                row(conversation)
                            }
                            .swipeActions(edge: .trailing, allowsFullSwipe: false) {
                                Button(role: .destructive) {
                                    Task { await model.deleteConversation(conversation.id) }
                                } label: {
                                    Label("删除", systemImage: "trash")
                                }
                            }
                        }
                    } header: {
                        HStack {
                            Text(group.title)
                            Spacer()
                            Text("\(group.items.count)")
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .overlay {
                if model.conversations.isEmpty {
                    VStack(spacing: 10) {
                        Image(systemName: "bubble.left.and.bubble.right")
                            .font(.system(size: 34))
                            .foregroundColor(.secondary)
                        Text("还没有会话")
                            .font(.headline)
                        Text("点击右上角按钮开始新对话")
                            .font(.footnote)
                            .foregroundColor(.secondary)
                    }
                }
            }
            .navigationTitle("会话")
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        createNew()
                    } label: {
                        if creating {
                            ProgressView()
                        } else {
                            Image(systemName: "square.and.pencil")
                        }
                    }
                    .disabled(creating)
                    .accessibilityLabel("新建会话")
                }
            }
            .refreshable {
                await model.refreshConversations()
            }
            .navigationDestination(for: Conversation.self) { conversation in
                ChatView(conversation: conversation)
            }
            .task {
                await model.refreshConversations()
            }
        }
    }

    private func row(_ conversation: Conversation) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(conversation.displayTitle)
                .font(.body)
                .lineLimit(2)
            Text(formatShortDateTime(conversation.updated_at))
                .font(.caption2)
                .foregroundColor(.secondary)
        }
        .padding(.vertical, 2)
    }

    private func createNew() {
        guard !creating else { return }
        creating = true
        Task {
            if let conversation = await model.createConversation() {
                path.append(conversation)
            }
            creating = false
        }
    }
}
