import SwiftUI

struct AgentsView: View {
    @EnvironmentObject var model: AppModel
    @State private var path: [Conversation] = []
    @State private var startingId: String?

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if model.agents.isEmpty {
                    Text("还没有智能体，可在 Web 端「智能体」页面创建")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
                ForEach(model.agents) { agent in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 6) {
                            if let icon = agent.icon, !icon.isEmpty {
                                Text(icon)
                            }
                            Text(agent.name)
                                .font(.headline)
                            if agent.enabled == false {
                                Text("已停用")
                                    .font(.caption2)
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(Capsule().fill(Color.secondary.opacity(0.15)))
                            }
                        }
                        if let description = agent.description, !description.isEmpty {
                            Text(description)
                                .font(.subheadline)
                                .foregroundColor(.secondary)
                                .lineLimit(2)
                        }
                        if let tools = agent.tool_allowlist, !tools.isEmpty {
                            Text("工具：\(tools.joined(separator: "、"))")
                                .font(.caption2)
                                .foregroundColor(.secondary)
                                .lineLimit(1)
                        }
                        Button {
                            startChat(with: agent)
                        } label: {
                            if startingId == agent.id {
                                ProgressView()
                                    .controlSize(.small)
                            } else {
                                Text("用该智能体开始对话")
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .disabled(startingId != nil)
                        .padding(.top, 2)
                    }
                    .padding(.vertical, 4)
                }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("智能体")
            .refreshable {
                await model.refreshAgents()
            }
            .navigationDestination(for: Conversation.self) { conversation in
                ChatView(conversation: conversation)
            }
            .task {
                await model.refreshAgents()
            }
        }
    }

    private func startChat(with agent: Agent) {
        guard startingId == nil else { return }
        startingId = agent.id
        Task {
            if let conversation = await model.createConversation(agentId: agent.id) {
                path.append(conversation)
            }
            startingId = nil
        }
    }
}
