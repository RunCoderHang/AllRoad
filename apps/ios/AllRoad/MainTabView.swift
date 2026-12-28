import SwiftUI

struct MainTabView: View {
    var body: some View {
        TabView {
            ConversationListView()
                .tabItem { Label("会话", systemImage: "bubble.left.and.bubble.right") }
            AgentsView()
                .tabItem { Label("智能体", systemImage: "person.2.wave.2") }
            TasksView()
                .tabItem { Label("任务", systemImage: "clock.arrow.2.circlepath") }
            MemoriesView()
                .tabItem { Label("记忆", systemImage: "pin") }
            SettingsView()
                .tabItem { Label("设置", systemImage: "gearshape") }
        }
    }
}
