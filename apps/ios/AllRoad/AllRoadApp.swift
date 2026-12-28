import SwiftUI

@main
struct AllRoadApp: App {
    @StateObject private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
        }
    }
}

struct RootView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Group {
            switch model.authState {
            case .checking:
                VStack(spacing: 12) {
                    ProgressView()
                    Text("正在连接 AllRoad…").font(.footnote).foregroundColor(.secondary)
                }
            case .loggedOut:
                LoginView()
            case .loggedIn:
                MainTabView()
            }
        }
        .task {
            await model.bootstrap()
        }
    }
}
