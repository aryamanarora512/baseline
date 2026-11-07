@preconcurrency import AVFoundation
@preconcurrency import Speech
import SwiftUI

/// Push-to-talk. It listens only while switched on, recognises speech on this iPhone,
/// and keeps nothing: audio is never written down or sent anywhere. If this device can't
/// recognise speech by itself, it says so rather than using Apple's servers.
@MainActor @Observable
final class VoiceCapture {
    enum Phase: Equatable { case idle, requesting, listening, finishing }

    private(set) var phase = Phase.idle
    private(set) var level = 0.0
    private(set) var transcript = ""
    private(set) var problem: String?

    private static let silenceToStop: TimeInterval = 2.2
    private static let longestListen: TimeInterval = 30

    private let engine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var recognizer: SFSpeechRecognizer?
    private var watchdog: Task<Void, Never>?
    private var startedAt = Date()
    private var lastHeard = Date()

    var isListening: Bool { phase == .listening }

    func start() async {
        guard phase == .idle else { return }
        problem = nil
        transcript = ""
        phase = .requesting
        guard await Self.requestSpeechPermission() == .authorized else {
            fail("Speech recognition is off for Baseline. You can turn it on in Settings, or type instead.")
            return
        }
        guard await AVAudioApplication.requestRecordPermission() else {
            fail("The microphone is off for Baseline. You can turn it on in Settings, or type instead.")
            return
        }
        let recognizer = SFSpeechRecognizer(locale: Locale.current) ?? SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
        guard let recognizer, recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
            fail("This device can't recognise speech by itself, and Baseline won't send your voice anywhere. Type instead.")
            return
        }
        self.recognizer = recognizer
        do {
            let audio = AVAudioSession.sharedInstance()
            try audio.setCategory(.record, mode: .measurement, options: .duckOthers)
            try audio.setActive(true, options: .notifyOthersOnDeactivation)

            let request = SFSpeechAudioBufferRecognitionRequest()
            request.requiresOnDeviceRecognition = true
            request.shouldReportPartialResults = true
            request.taskHint = .dictation
            request.addsPunctuation = true
            request.contextualStrings = ["intervals", "tempo", "threshold", "long run", "FTP", "zone 2", "Romanian deadlift"]
            self.request = request

            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            guard format.sampleRate > 0, format.channelCount > 0 else {
                fail("No microphone is available. Type instead.")
                return
            }
            input.installTap(onBus: 0, bufferSize: 1024, format: format, block: Self.tap(request: request) { [weak self] value in
                Task { @MainActor in self?.level = value }
            })
            task = recognizer.recognitionTask(with: request, resultHandler: Self.handler { [weak self] text, isFinal, failed in
                Task { @MainActor in self?.heard(text, isFinal: isFinal, failed: failed) }
            })
            engine.prepare()
            try engine.start()
        } catch {
            fail("The microphone couldn't start. Type instead.")
            return
        }
        startedAt = Date()
        lastHeard = Date()
        phase = .listening
        watchdog = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(300))
                self?.checkForEnd()
            }
        }
    }

    /// Finished speaking: stop listening, and let the last words come through.
    func stop() {
        guard phase == .listening else { return }
        phase = .finishing
        stopAudio()
        request?.endAudio()
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(1.5))
            self?.tearDown()
        }
    }

    /// Changed their mind: nothing is kept.
    func cancel() {
        task?.cancel()
        transcript = ""
        tearDown()
    }

    private func checkForEnd() {
        guard phase == .listening else { return }
        let now = Date()
        let quiet = !transcript.isEmpty && now.timeIntervalSince(lastHeard) > Self.silenceToStop
        if quiet || now.timeIntervalSince(startedAt) > Self.longestListen { stop() }
    }

    private func heard(_ text: String?, isFinal: Bool, failed: Bool) {
        if let text, !text.isEmpty {
            if text != transcript { lastHeard = Date() }
            transcript = text
        }
        if isFinal || failed {
            if failed && transcript.isEmpty && phase == .listening { problem = "I didn't catch that. Try again, or type." }
            tearDown()
        }
    }

    private func fail(_ message: String) {
        problem = message
        tearDown()
    }

    private func stopAudio() {
        if engine.isRunning { engine.stop() }
        engine.inputNode.removeTap(onBus: 0)
    }

    private func tearDown() {
        guard phase != .idle else { return }
        watchdog?.cancel()
        watchdog = nil
        stopAudio()
        task = nil
        request = nil
        recognizer = nil
        level = 0
        phase = .idle
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    // These run on the audio and speech threads, so they're kept off the main actor.

    private nonisolated static func requestSpeechPermission() async -> SFSpeechRecognizerAuthorizationStatus {
        await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
    }

    private nonisolated static func tap(request: SFSpeechAudioBufferRecognitionRequest,
                                        onLevel: @escaping @Sendable (Double) -> Void) -> AVAudioNodeTapBlock {
        { buffer, _ in
            request.append(buffer)
            guard let samples = buffer.floatChannelData?[0], buffer.frameLength > 0 else { return }
            var sum: Float = 0
            for index in 0..<Int(buffer.frameLength) { sum += samples[index] * samples[index] }
            onLevel(min(1, Double((sum / Float(buffer.frameLength)).squareRoot()) * 14))
        }
    }

    private nonisolated static func handler(_ onResult: @escaping @Sendable (String?, Bool, Bool) -> Void)
        -> (SFSpeechRecognitionResult?, Error?) -> Void {
        { result, error in
            onResult(result?.bestTranscription.formattedString, result?.isFinal ?? false, error != nil)
        }
    }
}

/// Optional spoken replies, with the iPhone's own voice. Nothing is downloaded or sent.
@MainActor
final class CoachSpeaker {
    private let synthesizer = AVSpeechSynthesizer()

    func say(_ text: String) {
        stop()
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio, options: .duckOthers)
        try? AVAudioSession.sharedInstance().setActive(true)
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice.speechVoices()
            .filter { $0.language == "en-US" }
            .max { $0.quality.rawValue < $1.quality.rawValue }
        synthesizer.speak(utterance)
    }

    func stop() {
        if synthesizer.isSpeaking { synthesizer.stopSpeaking(at: .immediate) }
    }
}
