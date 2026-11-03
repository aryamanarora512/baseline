import SwiftUI

enum AuthRoute: Hashable {
    case signUp, logIn, forgotPassword
}

/// Everything a signed-out person can reach: the opening screen and the account forms.
struct WelcomeFlow: View {
    var body: some View {
        NavigationStack {
            WelcomeView()
                .navigationDestination(for: AuthRoute.self) { route in
                    switch route {
                    case .signUp: SignUpView()
                    case .logIn: LogInView()
                    case .forgotPassword: ForgotPasswordView()
                    }
                }
        }
    }
}

struct WelcomeView: View {
    var body: some View {
        GeometryReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    Wordmark()
                    Spacer(minLength: Spacing.xxxl)

                    HStack(spacing: Spacing.xl) {
                        ForEach([SportView.cycling, .running, .swimming, .strength]) { SportIcon(sport: $0, size: 40) }
                    }
                    .padding(.vertical, Spacing.xl)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .overlay(alignment: .top) { Rule() }
                    .overlay(alignment: .bottom) { Rule() }
                    .padding(.bottom, Spacing.xxl)

                    Text("See your progress.")
                        .font(Typeface.display)
                        .accessibilityAddTraits(.isHeader)
                        .padding(.bottom, Spacing.l)
                    Text("Progress becomes clearer when you can see it. Bring your training together, follow the changes that matter, and explore deeper insights across your sport.")
                        .font(Typeface.lead)
                        .foregroundStyle(.inkMuted)
                        .lineSpacing(3)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, Spacing.xxl)

                    VStack(spacing: Spacing.m) {
                        NavigationLink("Get started", value: AuthRoute.signUp).buttonStyle(.primary)
                        NavigationLink("Log in", value: AuthRoute.logIn).buttonStyle(.secondary)
                    }

                    Spacer(minLength: Spacing.xxl)
                    Text("Baseline organizes and explains the training you record, and suggests what to do next. It doesn't give medical advice.")
                        .font(Typeface.caption)
                        .foregroundStyle(.inkMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, Spacing.l)
                .padding(.vertical, Spacing.xl)
                .frame(minHeight: proxy.size.height)
            }
        }
        .scrollBounceBehavior(.basedOnSize)
        .softTopEdge()
        .pageBackground()
        .toolbar(.hidden, for: .navigationBar)
    }
}

/// Shared layout for the account forms.
struct AuthPage<Content: View>: View {
    let title: String
    var intro: String?
    @ViewBuilder let content: () -> Content

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                VStack(alignment: .leading, spacing: Spacing.s) {
                    Text(title).font(Typeface.title).accessibilityAddTraits(.isHeader)
                    if let intro {
                        Text(intro).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                    }
                }
                content()
            }
            .padding(Spacing.l)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollDismissesKeyboard(.interactively)
        .softTopEdge()
        .pageBackground()
        .navigationBarTitleDisplayMode(.inline)
    }
}

struct SignUpView: View {
    @Environment(Session.self) private var session
    @State private var email = ""
    @State private var password = ""
    @State private var problem: APIError?
    @State private var busy = false

    var body: some View {
        AuthPage(title: "Create your account", intro: "Your training history stays private to your account.") {
            FormAlert(message: problem?.errorDescription)
            LabeledField(label: "Email", errors: problem?.errors(for: "email") ?? []) {
                TextField("", text: $email)
                    .textContentType(.username)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            LabeledField(label: "Password", hint: "At least 10 characters. Avoid common passwords.",
                         errors: problem?.errors(for: "password") ?? []) {
                SecureField("", text: $password).textContentType(.newPassword)
            }
            Button(busy ? "Creating account…" : "Create account") { Task { await submit() } }
                .buttonStyle(.primary)
                .disabled(busy)
            HStack(spacing: Spacing.xs) {
                Text("Already have an account?")
                NavigationLink("Log in", value: AuthRoute.logIn).underline()
            }
            .font(Typeface.callout)
        }
    }

    private func submit() async {
        busy = true
        problem = nil
        do {
            try await session.signUp(email: email, password: password)
        } catch {
            problem = error as? APIError ?? .unreachable
        }
        busy = false
    }
}

struct LogInView: View {
    @Environment(Session.self) private var session
    @State private var email = ""
    @State private var password = ""
    @State private var problem: APIError?
    @State private var busy = false

    var body: some View {
        AuthPage(title: "Log in") {
            FormAlert(message: problem?.errorDescription)
            LabeledField(label: "Email", errors: problem?.errors(for: "email") ?? []) {
                TextField("", text: $email)
                    .textContentType(.username)
                    .keyboardType(.emailAddress)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            LabeledField(label: "Password", errors: problem?.errors(for: "password") ?? []) {
                SecureField("", text: $password).textContentType(.password)
            }
            Button(busy ? "Logging in…" : "Log in") { Task { await submit() } }
                .buttonStyle(.primary)
                .disabled(busy)
            VStack(alignment: .leading, spacing: Spacing.m) {
                NavigationLink("Forgot your password?", value: AuthRoute.forgotPassword).underline()
                HStack(spacing: Spacing.xs) {
                    Text("New to Baseline?")
                    NavigationLink("Create an account", value: AuthRoute.signUp).underline()
                }
            }
            .font(Typeface.callout)
        }
    }

    private func submit() async {
        busy = true
        problem = nil
        do {
            try await session.logIn(email: email, password: password)
        } catch {
            problem = error as? APIError ?? .unreachable
        }
        busy = false
    }
}

struct ForgotPasswordView: View {
    @Environment(Session.self) private var session
    @State private var email = ""
    @State private var problem: APIError?
    @State private var sentMessage: String?
    @State private var busy = false

    var body: some View {
        AuthPage(title: "Reset your password",
                 intro: sentMessage == nil ? "Enter the email you signed up with. We'll send a link to choose a new password in your browser." : nil) {
            if let sentMessage {
                FormAlert(message: sentMessage, tone: .info)
                #if DEBUG
                Text("Local development: no email is sent. The reset link is printed in the Django server's terminal.")
                    .font(Typeface.callout)
                    .foregroundStyle(.inkMuted)
                #endif
            } else {
                FormAlert(message: problem?.errorDescription)
                LabeledField(label: "Email", errors: problem?.errors(for: "email") ?? []) {
                    TextField("", text: $email)
                        .textContentType(.username)
                        .keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                }
                Button(busy ? "Sending…" : "Send reset link") { Task { await submit() } }
                    .buttonStyle(.primary)
                    .disabled(busy)
            }
        }
    }

    private func submit() async {
        busy = true
        problem = nil
        do {
            sentMessage = try await session.requestPasswordReset(email: email)
        } catch {
            problem = error as? APIError ?? .unreachable
        }
        busy = false
    }
}
