import Foundation
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    enum AuthState: Equatable {
        case checking
        case loggedOut
        case loggedIn(User)
    }

    @Published var authState: AuthState = .checking
    @Published var baseURLString: String
    @Published var conversations: [Conversation] = []
    @Published var agents: [Agent] = []
    @Published var tasks: [ScheduledTask] = []
    @Published var memories: [Memory] = []
    @Published var bannerError: String?

    let client: APIClient
    private static let baseURLKey = "allroad.baseURL"
    static let defaultBaseURL = "https://121.40.40.75"

    init() {
        let saved = UserDefaults.standard.string(forKey: Self.baseURLKey) ?? Self.defaultBaseURL
        baseURLString = saved
        let url = URL(string: saved) ?? URL(string: Self.defaultBaseURL)!
        client = APIClient(baseURL: url)
        client.accessToken = KeychainStore.read(KeychainStore.accessTokenKey)
        client.refreshToken = KeychainStore.read(KeychainStore.refreshTokenKey)
        client.onTokensChanged = { access, refresh in
            KeychainStore.save(access, for: KeychainStore.accessTokenKey)
            KeychainStore.save(refresh, for: KeychainStore.refreshTokenKey)
        }
    }

    var currentUser: User? {
        if case .loggedIn(let user) = authState { return user }
        return nil
    }

    func setBaseURL(_ value: String) {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        baseURLString = trimmed
        UserDefaults.standard.set(trimmed, forKey: Self.baseURLKey)
        if let url = URL(string: trimmed) {
            client.updateBaseURL(url)
        }
    }

    func bootstrap() async {
        guard
            (client.accessToken?.isEmpty == false) || (client.refreshToken?.isEmpty == false)
        else {
            authState = .loggedOut
            return
        }
        do {
            let user = try await client.me()
            authState = .loggedIn(user)
            await loadAll()
        } catch {
            KeychainStore.clear()
            client.accessToken = nil
            client.refreshToken = nil
            authState = .loggedOut
        }
    }

    func login(username: String, password: String, totpCode: String?) async throws {
        let trimmedURL = baseURLString.trimmingCharacters(in: .whitespacesAndNewlines)
        guard
            let url = URL(string: trimmedURL),
            let scheme = url.scheme?.lowercased(),
            ["http", "https"].contains(scheme),
            url.host?.isEmpty == false
        else {
            throw APIError(code: "VALIDATION_ERROR", message: "服务器地址格式不正确，例如 https://121.40.40.75", status: 0)
        }
        setBaseURL(trimmedURL)
        let deviceName = "iPhone · AllRoad"
        _ = try await client.login(
            username: username,
            password: password,
            totpCode: totpCode,
            deviceName: deviceName
        )
        let user = try await client.me()
        authState = .loggedIn(user)
        await loadAll()
    }

    func logout() async {
        await client.logout()
        KeychainStore.clear()
        client.accessToken = nil
        client.refreshToken = nil
        conversations = []
        agents = []
        tasks = []
        memories = []
        authState = .loggedOut
    }

    func loadAll() async {
        await refreshConversations()
        await refreshAgents()
        await refreshTasks()
        await refreshMemories()
    }

    func refreshConversations() async {
        if let list = try? await client.conversations() {
            conversations = list
        }
    }

    func refreshAgents() async {
        if let list = try? await client.agents() {
            agents = list
        }
    }

    func refreshTasks() async {
        if let list = try? await client.tasks() {
            tasks = list
        }
    }

    func refreshMemories() async {
        if let list = try? await client.memories() {
            memories = list
        }
    }

    func agentName(for id: String?) -> String {
        guard let id else { return "默认智能体" }
        return agents.first(where: { $0.id == id })?.name ?? "已删除的智能体"
    }

    func deleteConversation(_ id: String) async {
        do {
            try await client.deleteConversation(id: id)
            conversations.removeAll { $0.id == id }
        } catch {
            bannerError = error.localizedDescription
        }
    }

    func createConversation(agentId: String? = nil) async -> Conversation? {
        do {
            let conv = try await client.createConversation(agentId: agentId)
            await refreshConversations()
            return conv
        } catch {
            bannerError = error.localizedDescription
            return nil
        }
    }
}
