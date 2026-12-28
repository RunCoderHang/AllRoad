import Foundation

/// 任意 JSON 值（用于解析消息 metadata 等动态字段）。
enum JSONValue: Codable, Equatable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case array([JSONValue])
    case object([String: JSONValue])
    case null

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let bool = try? container.decode(Bool.self) {
            self = .bool(bool)
        } else if let number = try? container.decode(Double.self) {
            self = .number(number)
        } else if let string = try? container.decode(String.self) {
            self = .string(string)
        } else if let array = try? container.decode([JSONValue].self) {
            self = .array(array)
        } else if let object = try? container.decode([String: JSONValue].self) {
            self = .object(object)
        } else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "不支持的 JSON 值")
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .number(let value): try container.encode(value)
        case .bool(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        case .null: try container.encodeNil()
        }
    }

    var stringValue: String? {
        if case .string(let value) = self { return value }
        return nil
    }

    var intValue: Int? {
        if case .number(let value) = self { return Int(value) }
        return nil
    }

    var arrayValue: [JSONValue]? {
        if case .array(let value) = self { return value }
        return nil
    }

    var objectValue: [String: JSONValue]? {
        if case .object(let value) = self { return value }
        return nil
    }
}

struct TokenPair: Codable, Equatable {
    let access_token: String
    let refresh_token: String?
}

struct EmptyResponse: Decodable {}

struct User: Codable, Identifiable, Equatable {
    let id: String
    let username: String
    let status: String
    let totp_enabled: Bool?
}

struct Conversation: Codable, Identifiable, Hashable {
    let id: String
    let title: String
    let agent_id: String?
    let model_id: String?
    let created_at: Date
    let updated_at: Date

    var displayTitle: String {
        let trimmed = title.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? "新会话" : trimmed
    }
}

struct ConversationListResponse: Codable {
    let items: [Conversation]
    let next_cursor: String?
}

struct Message: Codable, Identifiable, Equatable {
    let id: String
    let conversation_id: String?
    let role: String
    let content: String
    let seq: Int
    let created_at: Date?
    let metadata: [String: JSONValue]?

    var modelName: String? { metadata?["model"]?.stringValue }
    var memoryCount: Int { metadata?["memory_count"]?.intValue ?? 0 }

    var toolNames: [String] {
        guard let tools = metadata?["tools"]?.arrayValue else { return [] }
        return tools.compactMap { $0.objectValue?["name"]?.stringValue }
    }

    var kbChunkCount: Int {
        metadata?["kb"]?.objectValue?["chunks"]?.intValue ?? 0
    }
}

struct Agent: Codable, Identifiable, Equatable {
    let id: String
    let name: String
    let icon: String?
    let description: String?
    let tool_allowlist: [String]?
    let enabled: Bool?
}

struct ScheduledTask: Codable, Identifiable, Equatable {
    let id: String
    let name: String
    let prompt: String
    let agent_id: String?
    let schedule_kind: String
    let interval_minutes: Int?
    let time_of_day: String?
    let weekdays: [Int]?
    let cron_expr: String?
    let timezone: String
    let enabled: Bool
    let next_run_at: Date?
    let last_run_at: Date?
    let last_status: String?
    let last_error: String?

    var scheduleText: String {
        describeSchedule(
            kind: schedule_kind,
            intervalMinutes: interval_minutes,
            timeOfDay: time_of_day,
            weekdays: weekdays ?? [],
            cronExpr: cron_expr
        )
    }
}

struct TaskRun: Codable, Identifiable, Equatable {
    let id: String
    let task_id: String
    let conversation_id: String?
    let status: String
    let result: [String: JSONValue]?
    let error: String?
    let started_at: Date
    let finished_at: Date?

    var preview: String? { result?["preview"]?.stringValue }
}

struct Memory: Codable, Identifiable, Equatable {
    let id: String
    let kind: String
    let content: String
    let updated_at: Date
}
