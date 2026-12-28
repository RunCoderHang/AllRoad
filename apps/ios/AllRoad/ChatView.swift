import SwiftUI

struct ChatView: View {
    let conversation: Conversation
    @EnvironmentObject var model: AppModel

    @State private var messages: [Message] = []
    @State private var input = ""
    @State private var streamingText = ""
    @State private var isStreaming = false
    @State private var loading = true
    @State private var errorText: String?
    @State private var wsClient: WebSocketClient?
    @State private var pollTask: Task<Void, Never>?

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if loading && messages.isEmpty {
                            HStack {
                                Spacer()
                                ProgressView()
                                Spacer()
                            }
                            .padding(.top, 40)
                        }
                        ForEach(messages) { message in
                            MessageBubble(message: message)
                        }
                        if isStreaming {
                            StreamingBubble(text: streamingText)
                        }
                        Color.clear
                            .frame(height: 1)
                            .id("chat-bottom")
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 12)
                }
                .onChange(of: messages.count) { _ in
                    withAnimation(.easeOut(duration: 0.15)) {
                        proxy.scrollTo("chat-bottom", anchor: .bottom)
                    }
                }
                .onChange(of: streamingText) { _ in
                    proxy.scrollTo("chat-bottom", anchor: .bottom)
                }
            }
            .scrollDismissesKeyboard(.interactively)

            if let errorText {
                Text(errorText)
                    .font(.footnote)
                    .foregroundColor(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 14)
                    .padding(.bottom, 6)
            }

            composer
        }
        .navigationTitle(conversation.displayTitle)
        .navigationBarTitleDisplayMode(.inline)
        .task {
            await loadMessages()
            connectStream()
        }
        .onDisappear {
            wsClient?.disconnect()
            wsClient = nil
            pollTask?.cancel()
            pollTask = nil
        }
    }

    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            TextField("输入消息…", text: $input, axis: .vertical)
                .lineLimit(1...5)
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(Color(.secondarySystemBackground))
                .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
                .disabled(isStreaming)
            if isStreaming {
                Button {
                    stop()
                } label: {
                    Image(systemName: "stop.circle.fill")
                        .font(.system(size: 32))
                        .foregroundColor(.red)
                }
                .accessibilityLabel("停止生成")
            } else {
                Button {
                    send()
                } label: {
                    Image(systemName: "arrow.up.circle.fill")
                        .font(.system(size: 32))
                        .foregroundColor(canSend ? .accentColor : .gray.opacity(0.4))
                }
                .disabled(!canSend)
                .accessibilityLabel("发送")
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(.bar)
    }

    private var canSend: Bool {
        !input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func loadMessages() async {
        loading = true
        do {
            messages = try await model.client.messages(conversationId: conversation.id)
        } catch {
            errorText = error.localizedDescription
        }
        loading = false
    }

    private func connectStream() {
        guard
            let token = model.client.accessToken,
            let url = model.client.wsURL(token: token)
        else { return }
        let client = WebSocketClient()
        client.onEvent = { event in
            handleEvent(event)
        }
        client.connect(url: url)
        wsClient = client
    }

    private func handleEvent(_ event: [String: Any]) {
        guard
            let type = event["type"] as? String,
            let payload = event["payload"] as? [String: Any],
            (payload["conversation_id"] as? String) == conversation.id
        else { return }

        switch type {
        case "message.delta":
            if let delta = payload["delta"] as? String {
                streamingText += delta
            }
        case "message.created":
            guard
                let dict = payload["message"] as? [String: Any],
                let data = try? JSONSerialization.data(withJSONObject: dict),
                let message = try? APIJSON.decoder.decode(Message.self, from: data)
            else { return }
            if message.role == "assistant" {
                if !messages.contains(where: { $0.id == message.id }) {
                    messages.append(message)
                    messages.sort { $0.seq < $1.seq }
                }
                streamingText = ""
                isStreaming = false
                errorText = nil
                Task { await model.refreshConversations() }
            }
        case "agent.status":
            let status = payload["status"] as? String ?? ""
            switch status {
            case "thinking":
                isStreaming = true
                errorText = nil
            case "error":
                let detail = payload["detail"] as? String ?? "MODEL_NOT_AVAILABLE"
                errorText = detail == "MODEL_NOT_AVAILABLE" ? "模型暂时不可用，请稍后重试" : "模型错误：\(detail)"
                isStreaming = false
                streamingText = ""
            case "canceled":
                isStreaming = false
                streamingText = ""
            case "done":
                isStreaming = false
            default:
                break
            }
        default:
            break
        }
    }

    private func send() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isStreaming else { return }
        input = ""
        errorText = nil
        Task {
            do {
                let userMessage = try await model.client.sendMessage(conversationId: conversation.id, content: text)
                if !messages.contains(where: { $0.id == userMessage.id }) {
                    messages.append(userMessage)
                    messages.sort { $0.seq < $1.seq }
                }
                isStreaming = true
                streamingText = ""
                if wsClient == nil {
                    startPollingFallback()
                }
            } catch {
                errorText = error.localizedDescription
                input = text
            }
        }
    }

    private func stop() {
        Task {
            do {
                try await model.client.stopGeneration(conversationId: conversation.id)
            } catch {
                errorText = error.localizedDescription
            }
        }
    }

    /// WebSocket 不可用时的兜底轮询。
    private func startPollingFallback() {
        pollTask?.cancel()
        pollTask = Task {
            for _ in 0..<45 {
                try? await Task.sleep(nanoseconds: 1_500_000_000)
                if Task.isCancelled { return }
                if let latest = try? await model.client.messages(conversationId: conversation.id) {
                    messages = latest
                    if let last = latest.last, last.role == "assistant" {
                        isStreaming = false
                        streamingText = ""
                        await model.refreshConversations()
                        return
                    }
                }
            }
        }
    }
}

struct MessageBubble: View {
    let message: Message

    private var isUser: Bool { message.role == "user" }

    var body: some View {
        HStack {
            if isUser { Spacer(minLength: 40) }
            VStack(alignment: isUser ? .trailing : .leading, spacing: 4) {
                Text(message.content.isEmpty ? "…" : message.content)
                    .textSelection(.enabled)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 9)
                    .background(isUser ? Color.accentColor : Color(.secondarySystemBackground))
                    .foregroundColor(isUser ? .white : .primary)
                    .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                if !isUser && hasBadges {
                    badges
                }
            }
            if !isUser { Spacer(minLength: 40) }
        }
    }

    private var hasBadges: Bool {
        message.modelName != nil || message.memoryCount > 0 || message.kbChunkCount > 0 || !message.toolNames.isEmpty
    }

    private var badges: some View {
        HStack(spacing: 6) {
            if let modelName = message.modelName {
                Text(modelName)
            }
            if message.memoryCount > 0 {
                Text("📌 记忆 \(message.memoryCount) 条")
            }
            if message.kbChunkCount > 0 {
                Text("📚 知识库 \(message.kbChunkCount) 条")
            }
            if !message.toolNames.isEmpty {
                Text("🔧 \(message.toolNames.joined(separator: "、"))")
            }
        }
        .font(.caption2)
        .foregroundColor(.secondary)
        .lineLimit(1)
    }
}

struct StreamingBubble: View {
    let text: String

    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 6) {
                if text.isEmpty {
                    HStack(spacing: 8) {
                        ProgressView()
                            .controlSize(.small)
                        Text("思考中…")
                            .font(.subheadline)
                            .foregroundColor(.secondary)
                    }
                } else {
                    Text(text)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 9)
                        .background(Color(.secondarySystemBackground))
                        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                }
            }
            Spacer(minLength: 40)
        }
    }
}
