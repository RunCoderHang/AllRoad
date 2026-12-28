import Foundation
import Network

struct APIError: Error, LocalizedError, Equatable {
    let code: String
    let message: String
    let status: Int

    var errorDescription: String? {
        message.isEmpty ? code : message
    }
}

/// 自托管场景下允许 IP 直连自签证书（域名 + 正式证书仍走系统默认校验）。
final class AllRoadURLSessionDelegate: NSObject, URLSessionDelegate, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        Self.handle(challenge: challenge, completionHandler: completionHandler)
    }

    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        Self.handle(challenge: challenge, completionHandler: completionHandler)
    }

    static func handle(
        challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        guard
            challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
            let trust = challenge.protectionSpace.serverTrust
        else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        let host = challenge.protectionSpace.host
        if IPv4Address(host) != nil || IPv6Address(host) != nil {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.performDefaultHandling, nil)
        }
    }
}

enum APIJSON {
    static let decoder: JSONDecoder = {
        let dec = JSONDecoder()
        dec.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let raw = try container.decode(String.self)
            guard let date = apiDate(from: raw) else {
                throw DecodingError.dataCorruptedError(in: container, debugDescription: "无效时间格式：\(raw)")
            }
            return date
        }
        return dec
    }()
}

@MainActor
final class APIClient {
    var baseURL: URL
    var accessToken: String?
    var refreshToken: String?
    var onTokensChanged: ((String?, String?) -> Void)?
    private let session: URLSession
    private let decoder: JSONDecoder

    init(baseURL: URL, session: URLSession? = nil) {
        self.baseURL = baseURL
        self.decoder = APIJSON.decoder
        if let session {
            self.session = session
        } else {
            let config = URLSessionConfiguration.default
            config.timeoutIntervalForRequest = 60
            config.timeoutIntervalForResource = 180
            config.waitsForConnectivity = true
            self.session = URLSession(
                configuration: config,
                delegate: AllRoadURLSessionDelegate(),
                delegateQueue: nil
            )
        }
    }

    func updateBaseURL(_ url: URL) {
        baseURL = url
    }

    func url(_ path: String, query: [URLQueryItem] = []) -> URL {
        var comps = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)!
        var basePath = comps.path
        if basePath.hasSuffix("/") { basePath.removeLast() }
        comps.path = basePath + path
        if !query.isEmpty { comps.queryItems = query }
        return comps.url!
    }

    func wsURL(token: String) -> URL? {
        var comps = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)
        comps?.scheme = baseURL.scheme == "https" ? "wss" : "ws"
        var basePath = comps?.path ?? ""
        if basePath.hasSuffix("/") { basePath.removeLast() }
        comps?.path = basePath + "/v1/stream"
        comps?.queryItems = [
            URLQueryItem(name: "token", value: token),
            URLQueryItem(name: "cursor", value: "1000000000000"),
        ]
        return comps?.url
    }

    // MARK: - 底层请求

    private func rawRequest(
        method: String,
        url: URL,
        body: [String: Any]?,
        auth: Bool
    ) async throws -> (Data, HTTPURLResponse) {
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        if auth, let token = accessToken, !token.isEmpty {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        do {
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else {
                throw APIError(code: "INVALID_RESPONSE", message: "服务器返回无效响应", status: 0)
            }
            return (data, http)
        } catch let error as APIError {
            throw error
        } catch {
            throw APIError(code: "NETWORK_ERROR", message: "无法连接服务器：\(error.localizedDescription)", status: 0)
        }
    }

    private func parseError(data: Data, status: Int) -> APIError {
        if
            let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = obj["code"] as? String
        {
            return APIError(code: code, message: (obj["message"] as? String) ?? code, status: status)
        }
        return APIError(code: "HTTP_\(status)", message: "请求失败（HTTP \(status)）", status: status)
    }

    func request<T: Decodable>(
        _ method: String,
        _ path: String,
        query: [URLQueryItem] = [],
        body: [String: Any]? = nil,
        auth: Bool = true,
        retry: Bool = true
    ) async throws -> T {
        let (data, http) = try await rawRequest(
            method: method,
            url: url(path, query: query),
            body: body,
            auth: auth
        )
        if http.statusCode == 401, auth, retry, refreshToken != nil {
            if await refreshTokens() {
                return try await request(method, path, query: query, body: body, auth: auth, retry: false)
            }
        }
        guard (200..<300).contains(http.statusCode) else {
            throw parseError(data: data, status: http.statusCode)
        }
        if T.self == EmptyResponse.self {
            return EmptyResponse() as! T
        }
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIError(code: "DECODING_ERROR", message: "解析响应失败：\(error.localizedDescription)", status: http.statusCode)
        }
    }

    func requestVoid(
        _ method: String,
        _ path: String,
        query: [URLQueryItem] = [],
        body: [String: Any]? = nil,
        auth: Bool = true,
        retry: Bool = true
    ) async throws {
        let (data, http) = try await rawRequest(
            method: method,
            url: url(path, query: query),
            body: body,
            auth: auth
        )
        if http.statusCode == 401, auth, retry, refreshToken != nil {
            if await refreshTokens() {
                try await requestVoid(method, path, query: query, body: body, auth: auth, retry: false)
                return
            }
        }
        guard (200..<300).contains(http.statusCode) else {
            throw parseError(data: data, status: http.statusCode)
        }
    }

    // MARK: - 认证

    @discardableResult
    func refreshTokens() async -> Bool {
        guard let refresh = refreshToken, !refresh.isEmpty else { return false }
        guard
            let (data, http) = try? await rawRequest(
                method: "POST",
                url: url("/v1/auth/refresh"),
                body: ["refresh_token": refresh],
                auth: false
            ),
            http.statusCode == 200
        else { return false }
        guard let pair = try? decoder.decode(TokenPair.self, from: data) else { return false }
        accessToken = pair.access_token
        if let newRefresh = pair.refresh_token, !newRefresh.isEmpty {
            refreshToken = newRefresh
        }
        onTokensChanged?(accessToken, refreshToken)
        return true
    }

    func login(username: String, password: String, totpCode: String?, deviceName: String) async throws -> TokenPair {
        var body: [String: Any] = [
            "username": username,
            "password": password,
            "remember_me": true,
            "device_name": deviceName,
            "platform": "ios",
            "token_mode": "bearer",
        ]
        if let totpCode, !totpCode.isEmpty {
            body["totp_code"] = totpCode
        }
        let pair: TokenPair = try await request("POST", "/v1/auth/login", body: body, auth: false)
        accessToken = pair.access_token
        refreshToken = pair.refresh_token
        onTokensChanged?(accessToken, refreshToken)
        return pair
    }

    func logout() async {
        var body: [String: Any] = [:]
        if let refresh = refreshToken, !refresh.isEmpty {
            body["refresh_token"] = refresh
        }
        _ = try? await rawRequest(method: "POST", url: url("/v1/auth/logout"), body: body, auth: false)
    }

    func me() async throws -> User {
        try await request("GET", "/v1/me")
    }

    // MARK: - 业务接口

    func agents() async throws -> [Agent] {
        try await request("GET", "/v1/agents")
    }

    func conversations(limit: Int = 50) async throws -> [Conversation] {
        let response: ConversationListResponse = try await request(
            "GET",
            "/v1/conversations",
            query: [URLQueryItem(name: "limit", value: String(limit))]
        )
        return response.items
    }

    func createConversation(agentId: String? = nil, modelId: String? = nil) async throws -> Conversation {
        var body: [String: Any] = [:]
        if let agentId { body["agent_id"] = agentId }
        if let modelId { body["model_id"] = modelId }
        return try await request("POST", "/v1/conversations", body: body)
    }

    func messages(conversationId: String) async throws -> [Message] {
        try await request("GET", "/v1/conversations/\(conversationId)/messages")
    }

    func sendMessage(conversationId: String, content: String) async throws -> Message {
        try await request("POST", "/v1/conversations/\(conversationId)/messages", body: ["content": content])
    }

    func stopGeneration(conversationId: String) async throws {
        try await requestVoid("POST", "/v1/conversations/\(conversationId)/stop", body: [:])
    }

    func deleteConversation(id: String) async throws {
        try await requestVoid("DELETE", "/v1/conversations/\(id)")
    }

    func tasks() async throws -> [ScheduledTask] {
        try await request("GET", "/v1/tasks")
    }

    func patchTask(id: String, body: [String: Any]) async throws -> ScheduledTask {
        try await request("PATCH", "/v1/tasks/\(id)", body: body)
    }

    func runTask(id: String) async throws -> TaskRun {
        try await request("POST", "/v1/tasks/\(id)/run", body: [:])
    }

    func taskRuns(id: String) async throws -> [TaskRun] {
        try await request("GET", "/v1/tasks/\(id)/runs")
    }

    func memories() async throws -> [Memory] {
        try await request("GET", "/v1/memories")
    }

    func createMemory(kind: String, content: String) async throws -> Memory {
        try await request("POST", "/v1/memories", body: ["kind": kind, "content": content])
    }

    func deleteMemory(id: String) async throws {
        try await requestVoid("DELETE", "/v1/memories/\(id)")
    }
}
