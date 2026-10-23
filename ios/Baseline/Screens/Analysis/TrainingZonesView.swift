import SwiftUI

/// FTP (with its dated history) and threshold heart rate: the anchors for power
/// and heart-rate zones, intensity, and training load.
struct TrainingZonesView: View {
    @Environment(Session.self) private var session
    @State private var state: FtpState?
    @State private var watts: Int? = 250
    @State private var effective = Date()
    @State private var fromTest = false
    @State private var thresholdText = ""
    @State private var notice: String?
    @State private var problem: APIError?

    var body: some View {
        Page {
            VStack(alignment: .leading, spacing: Spacing.s) {
                Eyebrow("Functional threshold power")
                Text("The highest power you can hold for about an hour. Baseline uses the FTP you enter; it never estimates one from your rides.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                if let current = state?.current {
                    Text("Current: \(current.watts) W, from \(current.effectiveDate)").font(Typeface.headline)
                }
            }
            FtpStepper(value: $watts)
            DatePicker("Applies from", selection: $effective, in: ...Date(), displayedComponents: .date)
                .font(Typeface.label)
            Toggle(isOn: $fromTest) { Text("This came from a test I did") }.toggleStyle(CheckboxToggleStyle())
            FormAlert(message: problem?.errorDescription)
            FormAlert(message: notice, tone: .info)
            Button("Save FTP") { Task { await saveFtp() } }.buttonStyle(.primary)

            if let history = state?.history, !history.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    Text("FTP history").font(Typeface.label).padding(.bottom, Spacing.s)
                    Rule()
                    ForEach(history) { record in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("\(record.watts) W").monospacedDigit()
                                Text("From \(record.effectiveDate) · \(record.sourceLabel)").font(Typeface.caption).foregroundStyle(.inkMuted)
                            }
                            Spacer()
                            Button { Task { try? await session.deleteFtp(id: record.id); await load() } } label: {
                                Image(systemName: "xmark").frame(width: 36, height: 36)
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel("Delete \(record.watts) watts from \(record.effectiveDate)")
                        }
                        .padding(.vertical, Spacing.s)
                        .overlay(alignment: .bottom) { Rule() }
                    }
                    Text("Each ride uses the FTP that applied on its date.").font(Typeface.caption).foregroundStyle(.inkMuted).padding(.top, Spacing.s)
                }
            }

            VStack(alignment: .leading, spacing: Spacing.s) {
                Eyebrow("Threshold heart rate")
                Text("The heart rate you can hold for about an hour of hard riding, often the average of the last 20 minutes of a 30-minute solo effort. Used for heart-rate zones when a ride has no power.")
                    .font(Typeface.callout).foregroundStyle(.inkMuted).fixedSize(horizontal: false, vertical: true)
                HStack(spacing: Spacing.m) {
                    TextField("", text: $thresholdText)
                        .keyboardType(.numberPad)
                        .monospacedDigit()
                        .padding(.horizontal, Spacing.m)
                        .frame(width: 110, height: Metrics.touch)
                        .background(.surface, in: .rect(cornerRadius: Metrics.radius))
                        .overlay(RoundedRectangle(cornerRadius: Metrics.radius).stroke(Color.inkFaint, lineWidth: 1))
                        .accessibilityLabel("Threshold heart rate in beats per minute")
                    Text("bpm").foregroundStyle(.inkMuted)
                }
                Button("Save threshold heart rate") { Task { await saveThreshold() } }.buttonStyle(.secondary)
            }
            .scrollBlur(.uniform)
        }
        .navigationTitle("Training zones")
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
    }

    private func load() async {
        state = try? await session.ftpState()
        if let current = state?.current { watts = current.watts }
        if let bpm = session.account?.profile.thresholdHr { thresholdText = String(bpm) }
    }

    private func saveFtp() async {
        guard let watts else { return }
        problem = nil
        do {
            _ = try await session.saveFtp(FtpInput(watts: watts, effectiveDate: DateText.string(from: effective),
                                                   source: fromTest ? "test" : "entered"))
            notice = "Saved \(watts) W."
            await load()
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }

    private func saveThreshold() async {
        problem = nil
        let trimmed = thresholdText.trimmingCharacters(in: .whitespaces)
        guard trimmed.isEmpty || Int(trimmed) != nil else {
            problem = .rejected(message: "Enter whole beats per minute, or leave it empty to clear it.", fields: [:])
            return
        }
        do {
            try await session.setThresholdHeartRate(trimmed.isEmpty ? nil : Int(trimmed))
            notice = trimmed.isEmpty ? "Threshold heart rate cleared." : "Saved \(trimmed) bpm."
        } catch {
            problem = error as? APIError ?? .unreachable
        }
    }
}
