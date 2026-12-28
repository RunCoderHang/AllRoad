import Foundation

/// 基于 URLSessionWebSocketTask 的轻量流式事件客户端。
final class WebSocketClient {
    private var task: URLSessionWebSocketTask?
    private let session: URLSession
    private var closed = false
    var onEvent: (([String: Any]) -> Void)?
    var onStateChange: ((Bool) -> Void)?

    init() {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 3600
        self.session = URLSession(
            configuration: config,
            delegate: AllRoadURLSessionDelegate(),
            delegateQueue: nil
        )
    }

    func connect(url: URL) {
        closed = false
        let wsTask = session.webSocketTask(with: url)
        task = wsTask
        wsTask.resume()
        receiveLoop()
    }

    func disconnect() {
        closed = true
        task?.cancel(with: .goingAway, reason: nil)
        task = nil
        onStateChange?(false)
    }

    private func receiveLoop() {
        guard let task, !closed else { return }
        task.receive { [weak self] result in
            guard let self else { return }
            switch result {
            case .success(let message):
                let data: Data?
                switch message {
                case .string(let text): data = text.data(using: .utf8)
                case .data(let raw): data = raw
                @unknown default: data = nil
                }
                if
                    let data,
                    let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
                {
                    DispatchQueue.main.async { self.onEvent?(obj) }
                }
                self.receiveLoop()
            case .failure:
                DispatchQueue.main.async {
                    self.onStateChange?(false)
                }
            }
        }
    }
}
