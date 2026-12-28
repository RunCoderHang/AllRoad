import Foundation

/// 解析后端返回的 ISO8601 时间（兼容微秒/毫秒/无小数秒、Z 或 +00:00）。
func apiDate(from string: String) -> Date? {
    let normalized = string.trimmingCharacters(in: .whitespacesAndNewlines)
    if normalized.isEmpty { return nil }

    let withFraction = ISO8601DateFormatter()
    withFraction.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    if let date = withFraction.date(from: normalized) { return date }

    let plain = ISO8601DateFormatter()
    plain.formatOptions = [.withInternetDateTime]
    if let date = plain.date(from: normalized) { return date }

    // 将 6 位微秒裁剪为 3 位毫秒后重试
    if let dot = normalized.firstIndex(of: ".") {
        let afterDot = normalized.index(after: dot)
        let tzIdx = normalized[afterDot...].firstIndex(where: { $0 == "Z" || $0 == "+" || $0 == "-" })
        if let tzIdx {
            let frac = normalized[afterDot..<tzIdx]
            if frac.count > 3 {
                let trimmed = String(normalized[..<dot]) + "." + String(frac.prefix(3)) + String(normalized[tzIdx...])
                if let date = withFraction.date(from: trimmed) { return date }
            }
        }
    }
    return nil
}

private let _dateTimeFormatter: DateFormatter = {
    let f = DateFormatter()
    f.locale = Locale(identifier: "zh_CN")
    f.dateFormat = "M月d日 HH:mm"
    return f
}()

func formatShortDateTime(_ date: Date?) -> String {
    guard let date else { return "—" }
    let calendar = Calendar.current
    if calendar.component(.year, from: date) != calendar.component(.year, from: Date()) {
        let f = DateFormatter()
        f.locale = Locale(identifier: "zh_CN")
        f.dateFormat = "yyyy年M月d日 HH:mm"
        return f.string(from: date)
    }
    return _dateTimeFormatter.string(from: date)
}

struct ConversationGroup: Identifiable, Equatable {
    let id: String
    let title: String
    let items: [Conversation]
}

/// 历史会话按自然日分组：今天 / 昨天 / M月d日 / yyyy年M月d日。
func groupConversationsByDay(
    _ items: [Conversation],
    now: Date = Date(),
    calendar: Calendar = .current
) -> [ConversationGroup] {
    let todayStart = calendar.startOfDay(for: now)
    var order: [String] = []
    var buckets: [String: [Conversation]] = [:]
    var labels: [String: String] = [:]

    for conv in items {
        let day = calendar.startOfDay(for: conv.updated_at)
        let comps = calendar.dateComponents([.year, .month, .day], from: day)
        let key = String(format: "%04d-%02d-%02d", comps.year ?? 0, comps.month ?? 0, comps.day ?? 0)
        if buckets[key] == nil {
            order.append(key)
            buckets[key] = []
            let diff = calendar.dateComponents([.day], from: day, to: todayStart).day ?? 0
            if diff == 0 {
                labels[key] = "今天"
            } else if diff == 1 {
                labels[key] = "昨天"
            } else if comps.year == calendar.component(.year, from: now) {
                labels[key] = "\(comps.month ?? 0)月\(comps.day ?? 0)日"
            } else {
                labels[key] = "\(comps.year ?? 0)年\(comps.month ?? 0)月\(comps.day ?? 0)日"
            }
        }
        buckets[key]?.append(conv)
    }
    return order.map { key in
        ConversationGroup(id: key, title: labels[key] ?? key, items: buckets[key] ?? [])
    }
}

private let weekdayNames = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"]

func describeSchedule(
    kind: String,
    intervalMinutes: Int?,
    timeOfDay: String?,
    weekdays: [Int],
    cronExpr: String?
) -> String {
    switch kind {
    case "interval":
        let minutes = intervalMinutes ?? 0
        if minutes >= 60 && minutes % 60 == 0 {
            return "每 \(minutes / 60) 小时"
        }
        return "每 \(minutes) 分钟"
    case "daily":
        return "每天 \(timeOfDay ?? "09:00")"
    case "weekly":
        let names = weekdays.sorted().map { $0 >= 1 && $0 <= 7 ? weekdayNames[$0] : "周\($0)" }.joined(separator: "、")
        return "每\(names.isEmpty ? "周一" : names) \(timeOfDay ?? "09:00")"
    case "cron":
        return "Cron：\(cronExpr ?? "")"
    default:
        return kind
    }
}

func memoryKindLabel(_ kind: String) -> String {
    switch kind {
    case "profile": return "身份背景"
    case "preference": return "偏好习惯"
    case "project": return "项目约定"
    case "fact": return "其他事实"
    default: return kind
    }
}

func runStatusLabel(_ status: String?) -> String {
    switch status {
    case "running": return "运行中"
    case "succeeded": return "成功"
    case "failed": return "失败"
    case "canceled": return "已取消"
    default: return "未运行"
    }
}
