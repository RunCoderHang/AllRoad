import XCTest
@testable import AllRoad

final class MockURLProtocol: URLProtocol {
    static var handler: ((URLRequest) throws -> (HTTPURLResponse, Data))?
    static var requests: [URLRequest] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        Self.requests.append(request)
        guard let handler = Self.handler else {
            client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
            return
        }
        do {
            let (response, data) = try handler(request)
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}

    static func bodyString(of request: URLRequest) -> String {
        if let body = request.httpBody {
            return String(data: body, encoding: .utf8) ?? ""
        }
        guard let stream = request.httpBodyStream else { return "" }
        stream.open()
        defer { stream.close() }
        var data = Data()
        let bufferSize = 4096
        let buffer = UnsafeMutablePointer<UInt8>.allocate(capacity: bufferSize)
        defer { buffer.deallocate() }
        while stream.hasBytesAvailable {
            let read = stream.read(buffer, maxLength: bufferSize)
            if read <= 0 { break }
            data.append(buffer, count: read)
        }
        return String(data: data, encoding: .utf8) ?? ""
    }
}

final class ModelsAndFormattersTests: XCTestCase {
    func testAPIDateParsingVariants() {
        XCTAssertNotNil(apiDate(from: "2026-12-21T15:03:01.071234Z"))
        XCTAssertNotNil(apiDate(from: "2026-12-21T15:03:01Z"))
        XCTAssertNotNil(apiDate(from: "2026-12-21T15:03:01+00:00"))
        XCTAssertNotNil(apiDate(from: "2026-12-21T15:03:01.071Z"))
        XCTAssertNil(apiDate(from: "not-a-date"))
        XCTAssertNil(apiDate(from: ""))
    }

    func testGroupConversationsByDay() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        let now = apiDate(from: "2026-12-28T08:00:00Z")! // 上海时间 12-28 16:00
        func make(_ id: String, _ iso: String) -> Conversation {
            let date = apiDate(from: iso)!
            return Conversation(id: id, title: id, agent_id: nil, model_id: nil, created_at: date, updated_at: date)
        }
        let items = [
            make("a", "2026-12-28T02:00:00Z"),
            make("b", "2026-12-28T01:00:00Z"),
            make("c", "2026-12-27T15:00:00Z"),
            make("d", "2026-12-21T10:00:00Z"),
            make("e", "2025-12-01T10:00:00Z"),
        ]
        let groups = groupConversationsByDay(items, now: now, calendar: calendar)
        XCTAssertEqual(groups.map(\.title), ["今天", "昨天", "12月21日", "2025年12月1日"])
        XCTAssertEqual(groups[0].items.map(\.id), ["a", "b"])
        XCTAssertEqual(groups[1].items.map(\.id), ["c"])
        XCTAssertEqual(groups[0].id, "2026-12-28")
    }

    func testDescribeSchedule() {
        XCTAssertEqual(
            describeSchedule(kind: "interval", intervalMinutes: 120, timeOfDay: nil, weekdays: [], cronExpr: nil),
            "每 2 小时"
        )
        XCTAssertEqual(
            describeSchedule(kind: "interval", intervalMinutes: 30, timeOfDay: nil, weekdays: [], cronExpr: nil),
            "每 30 分钟"
        )
        XCTAssertEqual(
            describeSchedule(kind: "daily", intervalMinutes: nil, timeOfDay: "09:30", weekdays: [], cronExpr: nil),
            "每天 09:30"
        )
        XCTAssertEqual(
            describeSchedule(kind: "weekly", intervalMinutes: nil, timeOfDay: "09:00", weekdays: [3, 1], cronExpr: nil),
            "每周一、周三 09:00"
        )
        XCTAssertEqual(
            describeSchedule(kind: "cron", intervalMinutes: nil, timeOfDay: nil, weekdays: [], cronExpr: "0 9 * * 1-5"),
            "Cron：0 9 * * 1-5"
        )
        XCTAssertEqual(memoryKindLabel("preference"), "偏好习惯")
        XCTAssertEqual(runStatusLabel("succeeded"), "成功")
    }

    func testDecodeModels() throws {
        let decoder = APIJSON.decoder

        let convJSON = """
        {"id":"c1","title":"测试会话","agent_id":null,"model_id":null,"created_at":"2026-12-28T02:00:00.123456Z","updated_at":"2026-12-28T03:00:00Z"}
        """.data(using: .utf8)!
        let conv = try decoder.decode(Conversation.self, from: convJSON)
        XCTAssertEqual(conv.id, "c1")
        XCTAssertEqual(conv.displayTitle, "测试会话")

        let msgJSON = """
        {"id":"m1","conversation_id":"c1","role":"assistant","content":"你好","seq":2,"created_at":"2026-12-28T03:00:00Z",
         "metadata":{"model":"agnes-3.0-flash","memory_count":2,"kb":{"chunks":1},"tools":[{"name":"calc","status":"ok"}]}}
        """.data(using: .utf8)!
        let msg = try decoder.decode(Message.self, from: msgJSON)
        XCTAssertEqual(msg.modelName, "agnes-3.0-flash")
        XCTAssertEqual(msg.memoryCount, 2)
        XCTAssertEqual(msg.kbChunkCount, 1)
        XCTAssertEqual(msg.toolNames, ["calc"])

        let taskJSON = """
        {"id":"t1","name":"早报","prompt":"总结新闻","agent_id":"a1","schedule_kind":"weekly","interval_minutes":null,
         "time_of_day":"09:00","weekdays":[1,5],"cron_expr":null,"timezone":"Asia/Shanghai","enabled":true,
         "next_run_at":"2026-12-29T01:00:00Z","last_run_at":null,"last_status":null,"last_error":null}
        """.data(using: .utf8)!
        let task = try decoder.decode(ScheduledTask.self, from: taskJSON)
        XCTAssertEqual(task.scheduleText, "每周一、周五 09:00")

        let runJSON = """
        {"id":"r1","task_id":"t1","conversation_id":"c2","status":"succeeded",
         "result":{"preview":"任务完成","conversation_id":"c2"},"error":null,
         "started_at":"2026-12-28T01:00:00Z","finished_at":"2026-12-28T01:00:05Z"}
        """.data(using: .utf8)!
        let run = try decoder.decode(TaskRun.self, from: runJSON)
        XCTAssertEqual(run.preview, "任务完成")

        let memoryJSON = """
        {"id":"mem1","kind":"preference","content":"用户喜欢简洁回答","created_at":"2026-12-28T01:00:00Z","updated_at":"2026-12-28T01:00:00Z"}
        """.data(using: .utf8)!
        let memory = try decoder.decode(Memory.self, from: memoryJSON)
        XCTAssertEqual(memory.kind, "preference")

        let agentJSON = """
        {"id":"a1","name":"代码评审","icon":"🤖","description":"评审代码","system_prompt":"你是评审","tool_allowlist":["calc"],"enabled":true}
        """.data(using: .utf8)!
        let agent = try decoder.decode(Agent.self, from: agentJSON)
        XCTAssertEqual(agent.name, "代码评审")
        XCTAssertEqual(agent.tool_allowlist, ["calc"])
    }
}

@MainActor
final class APIClientTests: XCTestCase {
    override func setUp() {
        super.setUp()
        MockURLProtocol.handler = nil
        MockURLProtocol.requests = []
    }

    private func makeClient() -> APIClient {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [MockURLProtocol.self]
        let session = URLSession(configuration: config)
        return APIClient(baseURL: URL(string: "https://example.test")!, session: session)
    }

    private func response(_ status: Int, _ json: String) -> (HTTPURLResponse, Data) {
        let url = URL(string: "https://example.test")!
        let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: ["Content-Type": "application/json"])!
        return (response, Data(json.utf8))
    }

    func testLoginStoresTokensAndSendsBody() async throws {
        MockURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertTrue(request.url?.path.hasSuffix("/v1/auth/login") == true)
            XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            let body = MockURLProtocol.bodyString(of: request)
            XCTAssertTrue(body.contains("\"username\":\"allroad\""))
            XCTAssertTrue(body.contains("\"platform\":\"ios\""))
            XCTAssertTrue(body.contains("\"totp_code\":\"123456\""))
            return self.response(200, #"{"access_token":"at1","refresh_token":"rt1","token_type":"bearer","expires_in":900}"#)
        }
        let client = makeClient()
        var saved: [String?] = []
        client.onTokensChanged = { access, _ in saved.append(access) }
        let pair = try await client.login(username: "allroad", password: "pw", totpCode: "123456", deviceName: "iPhone")
        XCTAssertEqual(pair.access_token, "at1")
        XCTAssertEqual(client.accessToken, "at1")
        XCTAssertEqual(client.refreshToken, "rt1")
        XCTAssertEqual(saved.last ?? nil, "at1")
    }

    func testErrorMapping() async {
        MockURLProtocol.handler = { _ in
            self.response(401, #"{"code":"AUTH_INVALID_CREDENTIALS","message":"用户名或密码错误","details":{"request_id":"r1"}}"#)
        }
        let client = makeClient()
        do {
            _ = try await client.login(username: "allroad", password: "bad", totpCode: nil, deviceName: "iPhone")
            XCTFail("应当抛出错误")
        } catch let error as APIError {
            XCTAssertEqual(error.code, "AUTH_INVALID_CREDENTIALS")
            XCTAssertEqual(error.message, "用户名或密码错误")
            XCTAssertEqual(error.status, 401)
        } catch {
            XCTFail("错误类型不符：\(error)")
        }
    }

    func testRefreshOn401AndRetry() async throws {
        var call = 0
        MockURLProtocol.handler = { request in
            call += 1
            if call == 1 {
                XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer old-access")
                XCTAssertTrue(request.url?.path.hasSuffix("/v1/me") == true)
                return self.response(401, #"{"code":"AUTH_TOKEN_EXPIRED","message":"登录已过期"}"#)
            }
            if call == 2 {
                XCTAssertTrue(request.url?.path.hasSuffix("/v1/auth/refresh") == true)
                let body = MockURLProtocol.bodyString(of: request)
                XCTAssertTrue(body.contains("\"refresh_token\":\"old-refresh\""))
                return self.response(200, #"{"access_token":"new-access","refresh_token":"new-refresh"}"#)
            }
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer new-access")
            return self.response(200, #"{"id":"u1","username":"allroad","status":"active"}"#)
        }
        let client = makeClient()
        client.accessToken = "old-access"
        client.refreshToken = "old-refresh"
        let user = try await client.me()
        XCTAssertEqual(user.username, "allroad")
        XCTAssertEqual(client.accessToken, "new-access")
        XCTAssertEqual(client.refreshToken, "new-refresh")
        XCTAssertEqual(call, 3)
    }

    func testSendMessageDecodesMessageWithMetadata() async throws {
        MockURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertTrue(request.url?.path.hasSuffix("/v1/conversations/c1/messages") == true)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer token-1")
            return self.response(202, """
            {"id":"m1","conversation_id":"c1","role":"user","content":"你好","seq":1,
             "created_at":"2026-12-28T03:00:00Z","metadata":{}}
            """)
        }
        let client = makeClient()
        client.accessToken = "token-1"
        let message = try await client.sendMessage(conversationId: "c1", content: "你好")
        XCTAssertEqual(message.id, "m1")
        XCTAssertEqual(message.role, "user")
        XCTAssertEqual(message.seq, 1)
    }

    func testWSURLUsesSecureSchemeForHTTPS() {
        let client = makeClient()
        let url = client.wsURL(token: "tok en")
        XCTAssertEqual(url?.scheme, "wss")
        XCTAssertEqual(url?.path, "/v1/stream")
        XCTAssertTrue(url?.query?.contains("token=tok%20en") == true)
        XCTAssertTrue(url?.query?.contains("cursor=") == true)
    }
}
