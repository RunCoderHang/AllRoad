import SwiftUI

struct TasksView: View {
    @EnvironmentObject var model: AppModel
    @State private var path: [Conversation] = []
    @State private var runsTask: ScheduledTask?
    @State private var runningId: String?

    var body: some View {
        NavigationStack(path: $path) {
            List {
                if model.tasks.isEmpty {
                    Text("还没有定时任务，可在 Web 端或 CLI 创建")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
                ForEach(model.tasks) { task in
                    taskCard(task)
                }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("定时任务")
            .refreshable {
                await model.refreshTasks()
            }
            .navigationDestination(for: Conversation.self) { conversation in
                ChatView(conversation: conversation)
            }
            .sheet(item: $runsTask) { task in
                NavigationStack {
                    TaskRunsView(task: task) { conversation in
                        runsTask = nil
                        path.append(conversation)
                    }
                }
            }
            .task {
                await model.refreshTasks()
            }
        }
    }

    private func taskCard(_ task: ScheduledTask) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(task.name)
                    .font(.headline)
                Spacer()
                Toggle(
                    "",
                    isOn: Binding(
                        get: { task.enabled },
                        set: { newValue in
                            Task { await toggle(task, enabled: newValue) }
                        }
                    )
                )
                .labelsHidden()
            }
            Text("\(model.agentName(for: task.agent_id)) · \(task.scheduleText)（\(task.timezone)）")
                .font(.caption)
                .foregroundColor(.secondary)
            Text("下次：\(formatShortDateTime(task.next_run_at)) · 上次：\(formatShortDateTime(task.last_run_at)) · 最近：\(runStatusLabel(task.last_status))")
                .font(.caption2)
                .foregroundColor(.secondary)
            if let error = task.last_error, !error.isEmpty {
                Text(error)
                    .font(.caption2)
                    .foregroundColor(.red)
                    .lineLimit(2)
            }
            HStack(spacing: 10) {
                Button {
                    runNow(task)
                } label: {
                    if runningId == task.id {
                        ProgressView().controlSize(.small)
                    } else {
                        Text("立即运行")
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(runningId != nil)

                Button("运行历史") {
                    runsTask = task
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
            .padding(.top, 2)
        }
        .padding(.vertical, 4)
    }

    private func toggle(_ task: ScheduledTask, enabled: Bool) async {
        do {
            _ = try await model.client.patchTask(id: task.id, body: ["enabled": enabled])
            await model.refreshTasks()
        } catch {
            model.bannerError = error.localizedDescription
            await model.refreshTasks()
        }
    }

    private func runNow(_ task: ScheduledTask) {
        guard runningId == nil else { return }
        runningId = task.id
        Task {
            do {
                _ = try await model.client.runTask(id: task.id)
                try? await Task.sleep(nanoseconds: 1_200_000_000)
                await model.refreshTasks()
            } catch {
                model.bannerError = error.localizedDescription
            }
            runningId = nil
        }
    }
}

struct TaskRunsView: View {
    let task: ScheduledTask
    let onOpenConversation: (Conversation) -> Void

    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var runs: [TaskRun] = []
    @State private var loading = true
    @State private var errorText: String?

    var body: some View {
        List {
            if let errorText {
                Text(errorText).font(.footnote).foregroundColor(.red)
            }
            if !loading && runs.isEmpty {
                Text("暂无运行记录，可在任务页点击「立即运行」")
                    .font(.footnote)
                    .foregroundColor(.secondary)
            }
            ForEach(runs) { run in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(runStatusLabel(run.status))
                            .font(.subheadline.bold())
                        Spacer()
                        Text(formatShortDateTime(run.started_at))
                            .font(.caption2)
                            .foregroundColor(.secondary)
                    }
                    if let preview = run.preview, !preview.isEmpty {
                        Text(preview)
                            .font(.subheadline)
                            .foregroundColor(.secondary)
                            .lineLimit(3)
                    }
                    if let error = run.error, !error.isEmpty {
                        Text(error)
                            .font(.caption)
                            .foregroundColor(.red)
                    }
                    if let conversationId = run.conversation_id {
                        Button("打开会话 →") {
                            let placeholder = Conversation(
                                id: conversationId,
                                title: "任务：\(task.name)",
                                agent_id: task.agent_id,
                                model_id: nil,
                                created_at: run.started_at,
                                updated_at: run.started_at
                            )
                            onOpenConversation(placeholder)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .padding(.top, 2)
                    }
                }
                .padding(.vertical, 2)
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("运行历史")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .navigationBarTrailing) {
                Button("关闭") { dismiss() }
            }
        }
        .task {
            await loadRuns()
        }
        .refreshable {
            await loadRuns()
        }
    }

    private func loadRuns() async {
        loading = true
        do {
            runs = try await model.client.taskRuns(id: task.id)
            errorText = nil
        } catch {
            errorText = error.localizedDescription
        }
        loading = false
    }
}
