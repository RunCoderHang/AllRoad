import SwiftUI

struct LoginView: View {
    @EnvironmentObject var model: AppModel
    @State private var serverURL = ""
    @State private var username = ""
    @State private var password = ""
    @State private var totp = ""
    @State private var needTotp = false
    @State private var errorText: String?
    @State private var busy = false

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                VStack(spacing: 10) {
                    Image(systemName: "road.lanes")
                        .font(.system(size: 46))
                        .foregroundColor(.accentColor)
                    Text("AllRoad")
                        .font(.largeTitle.bold())
                    Text("条条大路，皆通你的智能体")
                        .font(.subheadline)
                        .foregroundColor(.secondary)
                }
                .padding(.top, 56)

                VStack(spacing: 12) {
                    inputRow(icon: "server.rack") {
                        TextField("服务器地址", text: $serverURL)
                            .keyboardType(.URL)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                    }
                    inputRow(icon: "person") {
                        TextField("用户名", text: $username)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                    }
                    inputRow(icon: "lock") {
                        SecureField("密码", text: $password)
                    }
                    if needTotp {
                        inputRow(icon: "number") {
                            TextField("二次验证动态码（6 位）", text: $totp)
                                .keyboardType(.numberPad)
                        }
                    }
                    if let errorText {
                        Text(errorText)
                            .font(.footnote)
                            .foregroundColor(.red)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    Button {
                        submit()
                    } label: {
                        HStack {
                            if busy { ProgressView().tint(.white) }
                            Text(busy ? "登录中…" : "登 录")
                                .fontWeight(.semibold)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(busy)
                    .padding(.top, 4)
                }
            }
            .padding(.horizontal, 24)
        }
        .onAppear {
            if serverURL.isEmpty {
                serverURL = model.baseURLString
            }
        }
    }

    private func inputRow<Content: View>(icon: String, @ViewBuilder content: () -> Content) -> some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .foregroundColor(.secondary)
                .frame(width: 20)
            content()
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 12)
        .background(Color(.secondarySystemBackground))
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
    }

    private func submit() {
        let trimmedUser = username.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmedUser.isEmpty else {
            errorText = "请输入用户名"
            return
        }
        guard !password.isEmpty else {
            errorText = "请输入密码"
            return
        }
        if needTotp && totp.trimmingCharacters(in: .whitespaces).count != 6 {
            errorText = "请输入 6 位动态验证码"
            return
        }
        busy = true
        errorText = nil
        Task {
            do {
                try await model.login(
                    username: trimmedUser,
                    password: password,
                    totpCode: needTotp ? totp.trimmingCharacters(in: .whitespaces) : nil
                )
            } catch let apiError as APIError {
                if apiError.code == "TOTP_REQUIRED" {
                    needTotp = true
                }
                if apiError.code == "TOTP_INVALID" {
                    totp = ""
                }
                errorText = apiError.message
            } catch {
                errorText = error.localizedDescription
            }
            busy = false
        }
    }
}
