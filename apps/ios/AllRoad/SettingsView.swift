import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var model: AppModel
    @State private var serverURL = ""
    @State private var loggingOut = false

    var body: some View {
        NavigationStack {
            Form {
                Section("服务器") {
                    TextField("服务器地址", text: $serverURL)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Text("当前：\(model.baseURLString)")
                        .font(.caption)
                        .foregroundColor(.secondary)
                    Button("保存地址并重新登录") {
                        model.setBaseURL(serverURL)
                        loggingOut = true
                        Task {
                            await model.logout()
                            loggingOut = false
                        }
                    }
                    .disabled(serverURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }

                Section("账户") {
                    HStack {
                        Text("用户名")
                        Spacer()
                        Text(model.currentUser?.username ?? "—")
                            .foregroundColor(.secondary)
                    }
                    HStack {
                        Text("状态")
                        Spacer()
                        Text(model.currentUser?.status ?? "—")
                            .foregroundColor(.secondary)
                    }
                    if model.currentUser?.totp_enabled == true {
                        HStack {
                            Text("两步验证")
                            Spacer()
                            Text("已开启")
                                .foregroundColor(.secondary)
                        }
                    }
                }

                Section {
                    Button(role: .destructive) {
                        loggingOut = true
                        Task {
                            await model.logout()
                            loggingOut = false
                        }
                    } label: {
                        HStack {
                            Text("退出登录")
                            if loggingOut {
                                Spacer()
                                ProgressView()
                            }
                        }
                    }
                    .disabled(loggingOut)
                }

                Section {
                    Text("AllRoad iOS 0.1.0")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                    Text("与 Web / CLI 共享同一账号、会话、智能体、定时任务与长期记忆。")
                        .font(.footnote)
                        .foregroundColor(.secondary)
                }
            }
            .navigationTitle("设置")
            .onAppear {
                serverURL = model.baseURLString
            }
        }
    }
}
