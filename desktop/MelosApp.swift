// Melos — coque AppKit/WKWebView pour Melos Cloud, avec agent d’ingestion Python embarqué.
// Un seul fichier, aucun paquet tiers. Compilé par desktop/build.sh avec :
//   swiftc -O -swift-version 5 -target arm64-apple-macosx13.0
//          -framework Cocoa -framework WebKit -framework UserNotifications

import AppKit
import Darwin
import ServiceManagement
import UserNotifications
import WebKit

private enum Palette {
    static let background = NSColor(srgbRed: 15.0 / 255.0, green: 16.0 / 255.0, blue: 18.0 / 255.0, alpha: 1.0)
    static let fieldBackground = NSColor(srgbRed: 26.0 / 255.0, green: 28.0 / 255.0, blue: 32.0 / 255.0, alpha: 1.0)
    static let text = NSColor(srgbRed: 0.93, green: 0.93, blue: 0.94, alpha: 1.0)
    static let secondaryText = NSColor(srgbRed: 0.62, green: 0.63, blue: 0.66, alpha: 1.0)
    static let errorText = NSColor(srgbRed: 1.0, green: 0.42, blue: 0.36, alpha: 1.0)
}

private struct CloudConfig {
    let url: URL
    let token: String

    static var fileURL: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".config/melos/cloud.json")
    }

    static func normalizedURL(from raw: String?) -> URL? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              !trimmed.isEmpty,
              let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              let host = url.host,
              !host.isEmpty else {
            return nil
        }
        return URL(string: trimmed.hasSuffix("/") ? String(trimmed.dropLast()) : trimmed)
    }

    static func load() -> CloudConfig? {
        let env = ProcessInfo.processInfo.environment
        var fileObj: [String: Any] = [:]
        if let data = try? Data(contentsOf: fileURL),
           let parsed = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            fileObj = parsed
        }
        let url = normalizedURL(from: env["MELOS_CLOUD_URL"])
            ?? normalizedURL(from: fileObj["url"] as? String)
            ?? normalizedURL(from: UserDefaults.standard.string(forKey: "cloudURL"))
        let token = [
            env["MELOS_SYNC_TOKEN"],
            fileObj["token"] as? String,
        ]
            .compactMap { $0?.trimmingCharacters(in: .whitespacesAndNewlines) }
            .first(where: { !$0.isEmpty })

        guard let validURL = url, let validToken = token else {
            return nil
        }
        return CloudConfig(url: validURL, token: validToken)
    }

    static func save(rawURL: String, rawToken: String) throws -> CloudConfig {
        guard let url = normalizedURL(from: rawURL) else {
            throw NSError(
                domain: "MelosCloudConfig",
                code: 1,
                userInfo: [NSLocalizedDescriptionKey: "Adresse invalide : indique une URL http:// ou https:// complète."]
            )
        }
        let token = rawToken.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !token.isEmpty else {
            throw NSError(
                domain: "MelosCloudConfig",
                code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Le jeton de synchronisation est requis."]
            )
        }
        let dir = fileURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: dir.path)
        let payload: [String: String] = ["url": url.absoluteString, "token": token]
        var data = try JSONSerialization.data(withJSONObject: payload, options: [.prettyPrinted, .sortedKeys])
        data.append(0x0A)
        try data.write(to: fileURL, options: [.atomic])
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: fileURL.path)
        UserDefaults.standard.removeObject(forKey: "cloudURL")
        return CloudConfig(url: url, token: token)
    }
}

let melosApplication = NSApplication.shared
let melosDelegate = AppDelegate()
melosApplication.delegate = melosDelegate
melosApplication.setActivationPolicy(.regular)
melosApplication.run()

final class BackdropView: NSView {
    override var isOpaque: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        Palette.background.setFill()
        dirtyRect.fill()
    }
}

/// Fenêtre de Melos. Intercepte ⌘←, ⌘→, ⌘↑ et ⌘↓ avant WebKit.
final class MelosWindow: NSWindow {
    var shortcutHandler: ((NSEvent) -> Bool)?

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if let shortcutHandler, shortcutHandler(event) { return true }
        return super.performKeyEquivalent(with: event)
    }
}

/// Vue web acceptant le glisser-déposer de fichiers ou dossiers locaux depuis le Finder.
final class MelosWebView: WKWebView {
    var onFileDrop: (([String]) -> Bool)?
    private var nativeDrag = false

    static func fileDropPaths(from pasteboard: NSPasteboard) -> [String] {
        let objects = pasteboard.readObjects(
            forClasses: [NSURL.self],
            options: [.urlReadingFileURLsOnly: true]
        ) ?? []
        var seen: Set<String> = []
        var paths: [String] = []
        for case let url as URL in objects where url.isFileURL {
            let path = url.standardizedFileURL.path
            if path.hasPrefix("/"), seen.insert(path).inserted {
                paths.append(path)
            }
        }
        return paths
    }

    private func dropOperation(_ sender: NSDraggingInfo) -> NSDragOperation {
        guard onFileDrop != nil, !Self.fileDropPaths(from: sender.draggingPasteboard).isEmpty else { return [] }
        let mask = sender.draggingSourceOperationMask
        if mask.contains(.copy) { return .copy }
        if mask.contains(.generic) { return .generic }
        return []
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        nativeDrag = sender.draggingSource == nil
        return nativeDrag ? dropOperation(sender) : super.draggingEntered(sender)
    }

    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation {
        nativeDrag ? dropOperation(sender) : super.draggingUpdated(sender)
    }

    override func draggingExited(_ sender: NSDraggingInfo?) {
        if !nativeDrag { super.draggingExited(sender) }
    }

    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool {
        nativeDrag ? !dropOperation(sender).isEmpty : super.prepareForDragOperation(sender)
    }

    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        guard nativeDrag else { return super.performDragOperation(sender) }
        let paths = Self.fileDropPaths(from: sender.draggingPasteboard)
        guard !paths.isEmpty, let onFileDrop else { return false }
        return onFileDrop(paths)
    }

    override func concludeDragOperation(_ sender: NSDraggingInfo?) {
        if !nativeDrag { super.concludeDragOperation(sender) }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private enum Screen {
        case setup
        case web
    }

    private static let restartDelays: [TimeInterval] = [5.0, 15.0, 30.0]
    private static let healthyUptimeSeconds: TimeInterval = 60.0

    private static let leftArrow = String(UnicodeScalar(UInt32(NSLeftArrowFunctionKey))!)
    private static let rightArrow = String(UnicodeScalar(UInt32(NSRightArrowFunctionKey))!)
    private static let upArrow = String(UnicodeScalar(UInt32(NSUpArrowFunctionKey))!)
    private static let downArrow = String(UnicodeScalar(UInt32(NSDownArrowFunctionKey))!)

    private var window: NSWindow!
    private var container: BackdropView!
    private var webView: MelosWebView!

    private var activeConfig: CloudConfig?
    private var screen: Screen = .setup

    private var child: Process?
    private var childStartedAt: Date?
    private var restartAttempts = 0
    private var pendingRestart: DispatchWorkItem?
    private var pendingReload: DispatchWorkItem?
    private var pendingSessionRetry: DispatchWorkItem?
    private let childLock = NSLock()
    private var childMirror: Process?
    private var terminating = false
    private var isQuitting = false
    private var isInstallingUpdate = false

    private var logHandle: FileHandle?
    private let logQueue = DispatchQueue(label: "fr.aurelientrouble.melos.log")
    private var signalSources: [DispatchSourceSignal] = []
    private let signalQueue = DispatchQueue(label: "fr.aurelientrouble.melos.signals")
    private var activityToken: NSObjectProtocol?

    private var loginItemMenu: NSMenuItem?
    private var cloudAgentMenu: NSMenuItem?
    private var playPauseMenu: NSMenuItem?
    private var webEditing = false
    private var loadedURL: URL?

    private var setupURLField: NSTextField?
    private var setupTokenField: NSSecureTextField?
    private var setupErrorLabel: NSTextField?

    // MARK: - Bundle et chemins

    private var version: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? "1.0.0"
    }

    private var resourcesURL: URL {
        Bundle.main.resourceURL ?? Bundle.main.bundleURL.appendingPathComponent("Contents/Resources", isDirectory: true)
    }

    private var pythonURL: URL {
        resourcesURL.appendingPathComponent("python/bin/python3")
    }

    private var serverURL: URL {
        resourcesURL.appendingPathComponent("server", isDirectory: true)
    }

    private var sitePackagesURL: URL {
        resourcesURL.appendingPathComponent("site-packages", isDirectory: true)
    }

    private var logFileURL: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/Melos", isDirectory: true)
            .appendingPathComponent("server.log")
    }

    // MARK: - Cycle de vie

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        buildMenu()
        buildWindow()
        buildWebView()
        activityToken = ProcessInfo.processInfo.beginActivity(
            options: .userInitiatedAllowingIdleSystemSleep,
            reason: "Agent Melos Cloud actif"
        )
        refreshLoginItemMenu()
        Notifier.shared.onOpen = { [weak self] route in self?.open(route: route) }
        Notifier.shared.start { [weak self] line in self?.appendLog(line) }
        NSApp.activate(ignoringOtherApps: true)
        installSignalHandlers()

        if let config = CloudConfig.load() {
            connect(to: config)
        } else {
            appendLog("Configuration Melos Cloud absente : affichage de l’écran de connexion.")
            showSetupScreen(cancellable: false)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { showMainWindow() }
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        isQuitting = true
        pendingRestart?.cancel()
        pendingRestart = nil
        pendingReload?.cancel()
        pendingReload = nil
        pendingSessionRetry?.cancel()
        pendingSessionRetry = nil
        guard let proc = child, proc.isRunning else {
            logQueue.sync {
                try? self.logHandle?.close()
                self.logHandle = nil
            }
            return .terminateNow
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            if let self {
                self.stopChild(proc, grace: 3.0)
                self.logQueue.sync {
                    try? self.logHandle?.close()
                    self.logHandle = nil
                }
            }
            Self.runOnMainRunLoop {
                NSApp.reply(toApplicationShouldTerminate: true)
            }
        }
        return .terminateLater
    }

    private static func runOnMainRunLoop(_ block: @escaping () -> Void) {
        let rl = CFRunLoopGetMain()
        CFRunLoopPerformBlock(rl, CFRunLoopMode.commonModes.rawValue, block)
        CFRunLoopWakeUp(rl)
    }

    private func scheduleTermination(after delay: TimeInterval) {
        Self.runOnMainRunLoop {
            let timer = Timer(timeInterval: delay, repeats: false) { _ in
                NSApp.terminate(nil)
            }
            RunLoop.main.add(timer, forMode: .common)
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        pendingRestart?.cancel()
        pendingRestart = nil
        pendingReload?.cancel()
        pendingReload = nil
        pendingSessionRetry?.cancel()
        pendingSessionRetry = nil
        if let token = activityToken {
            ProcessInfo.processInfo.endActivity(token)
            activityToken = nil
        }
    }

    // MARK: - Signaux

    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            signal(sig, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: sig, queue: signalQueue)
            source.setEventHandler { [weak self] in self?.terminateFromSignal(sig) }
            source.resume()
            signalSources.append(source)
        }
    }

    private func terminateFromSignal(_ sig: Int32) {
        guard beginTermination() else { return }
        appendLog("Signal \(sig) reçu : arrêt de l’agent puis fermeture.")
        DispatchQueue.main.async { [weak self] in
            self?.isQuitting = true
            self?.pendingRestart?.cancel()
            self?.pendingRestart = nil
        }
        let proc = mirroredChild()
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { exit(0) }
            if let proc, proc.isRunning {
                self.stopChild(proc, grace: 3.0)
            }
            self.logQueue.sync {
                try? self.logHandle?.close()
                self.logHandle = nil
            }
            exit(0)
        }
    }

    // MARK: - Fenêtre

    private func buildWindow() {
        container = BackdropView(frame: NSRect(x: 0, y: 0, width: 1280, height: 820))
        let window = MelosWindow(
            contentRect: container.frame,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.shortcutHandler = { [weak self] event in
            self?.handleShortcut(event) ?? false
        }
        self.window = window
        window.title = "Melos"
        window.titlebarAppearsTransparent = true
        window.backgroundColor = Palette.background
        window.minSize = NSSize(width: 380, height: 560)
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.contentView = container
        if !window.setFrameUsingName("MelosMainWindow") {
            window.center()
        }
        window.setFrameAutosaveName("MelosMainWindow")
        window.makeKeyAndOrderFront(nil)
    }

    @objc private func showMainWindow() {
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    // MARK: - WKWebView et pont JavaScript

    private func buildWebView() {
        let controller = WKUserContentController()
        controller.addUserScript(WKUserScript(
            source: Self.bridgeScript(version: version),
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true
        ))
        controller.add(self, name: "melos")

        let config = WKWebViewConfiguration()
        config.userContentController = controller
        config.mediaTypesRequiringUserActionForPlayback = []
        config.defaultWebpagePreferences.allowsContentJavaScript = true

        webView = MelosWebView(frame: container.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.onFileDrop = { [weak self] paths in self?.deliverDrop(paths) ?? false }
        if webView.responds(to: Selector(("setDrawsBackground:"))) {
            webView.setValue(false, forKey: "drawsBackground")
        }
        webView.underPageBackgroundColor = Palette.background
        if #available(macOS 13.3, *) {
            webView.isInspectable = true
        }
    }

    private static func bridgeScript(version: String) -> String {
        let template = """
        window.melosNative = { platform: 'macos', version: '__MELOS_VERSION__', _n: 0, _cb: {},
          _call(type, payload = {}) { return new Promise((resolve) => { const id = ++this._n; this._cb[id] = resolve; window.webkit.messageHandlers.melos.postMessage({ type, id, ...payload }); }); },
          pickAndPush() { window.webkit.messageHandlers.melos.postMessage({ type: 'pickAndPush' }); },
          restartAgent() { window.webkit.messageHandlers.melos.postMessage({ type: 'restartAgent' }); },
          runBackup() { window.webkit.messageHandlers.melos.postMessage({ type: 'runBackup' }); },
          configureCloud() { window.webkit.messageHandlers.melos.postMessage({ type: 'configureCloud' }); },
          loginItem() { return this._call('loginItem'); },
          setLoginItem(on) { return this._call('setLoginItem', { value: !!on }); },
          checkAppUpdate(force = false) { return this._call('checkAppUpdate', { force: !!force }); },
          installAppUpdate() { return this._call('installAppUpdate'); },
          ytdlpStatus() { return this._call('ytdlpStatus'); },
          updateYtdlp() { return this._call('updateYtdlp'); },
          _resolve(id, value) { const cb = this._cb[id]; delete this._cb[id]; if (cb) cb(value); },
          _onCloudPush: null,
          openExternal(url) { window.webkit.messageHandlers.melos.postMessage({ type: 'openExternal', url }); } };
        (() => {
          const editable = (el) => !!el && (el.isContentEditable === true || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName || ''));
          const report = (value) => window.webkit.messageHandlers.melos.postMessage({ type: 'editing', value });
          document.addEventListener('focusin', (e) => report(editable(e.target)), true);
          document.addEventListener('focusout', () => setTimeout(() => report(editable(document.activeElement)), 0), true);
          window.addEventListener('blur', () => report(false));
        })();
        """
        let safeVersion = version.replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "'", with: "\\'")
        return template.replacingOccurrences(of: "__MELOS_VERSION__", with: safeVersion)
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "melos",
              let body = message.body as? [String: Any],
              let type = body["type"] as? String else { return }

        switch type {
        case "pickAndPush":
            presentPushPanel()
        case "restartAgent":
            restartCloudAgent()
        case "runBackup":
            runCloudBackup()
        case "configureCloud":
            configureCloud()
        case "loginItem":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            resolve(id: id, value: loginItemEnabled)
        case "setLoginItem":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            let wanted = (body["value"] as? Bool) ?? false
            let service = SMAppService.mainApp
            do {
                if wanted && service.status != .enabled { try service.register() }
                if !wanted && service.status == .enabled { try service.unregister() }
            } catch {
                appendLog("ouverture à la connexion refusée : \(error.localizedDescription)")
            }
            refreshLoginItemMenu()
            resolve(id: id, value: loginItemEnabled)
        case "checkAppUpdate":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            let force = (body["force"] as? Bool) ?? false
            runUpdater(args: force ? ["check", "--force"] : ["check"]) { [weak self] json in
                self?.resolveJSON(id: id, json: json)
            }
        case "installAppUpdate":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            if isInstallingUpdate || isQuitting {
                resolveJSON(id: id, json: "{\"ok\":false,\"error\":\"Une mise à jour est déjà en cours.\"}")
                return
            }
            isInstallingUpdate = true
            runUpdater(args: ["install"]) { [weak self] json in
                guard let self else { return }
                let ok = Self.jsonBool(json, key: "ok") == true
                self.resolveJSON(id: id, json: json)
                if ok {
                    self.appendLog("Mise à jour Melos prête : fermeture pour remplacement.")
                    self.scheduleTermination(after: 0.4)
                } else {
                    Self.runOnMainRunLoop { self.isInstallingUpdate = false }
                }
            }
        case "ytdlpStatus":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            runUpdater(args: ["ytdlp-status"]) { [weak self] json in
                self?.resolveJSON(id: id, json: json)
            }
        case "updateYtdlp":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            runUpdater(args: ["ytdlp-update"]) { [weak self] json in
                guard let self else { return }
                if Self.jsonBool(json, key: "updated") == true {
                    self.appendLog("yt-dlp mis à jour : relance de l’agent Cloud.")
                    Self.runOnMainRunLoop { [weak self] in
                        self?.restartCloudAgent()
                    }
                }
                self.resolveJSON(id: id, json: json)
            }
        case "openExternal":
            if let raw = body["url"] as? String, let url = URL(string: raw) {
                NSWorkspace.shared.open(url)
            }
        case "editing":
            webEditing = (body["value"] as? Bool) ?? false
            playPauseMenu?.isEnabled = !webEditing
        default:
            break
        }
    }

    private func resolve(id: Int, value: Bool) {
        webView.evaluateJavaScript("window.melosNative._resolve(\(id), \(value ? "true" : "false"))",
                                   completionHandler: nil)
    }

    private static func jsonBool(_ raw: String, key: String) -> Bool? {
        let safe = sanitizedJSON(raw)
        guard let data = safe.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        return obj[key] as? Bool
    }

    private static func sanitizedJSON(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        let candidates: [String] = trimmed.isEmpty
            ? []
            : [trimmed] + trimmed.components(separatedBy: .newlines).reversed()
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
        for candidate in candidates {
            if let data = candidate.data(using: .utf8),
               let obj = try? JSONSerialization.jsonObject(with: data),
               let cleanData = try? JSONSerialization.data(withJSONObject: obj),
               var clean = String(data: cleanData, encoding: .utf8) {
                clean = clean
                    .replacingOccurrences(of: "\u{2028}", with: "\\u2028")
                    .replacingOccurrences(of: "\u{2029}", with: "\\u2029")
                return clean
            }
        }
        return "{\"ok\":false,\"error\":\"Réponse invalide du moteur de mise à jour.\"}"
    }

    private func resolveJSON(id: Int, json: String) {
        let safe = Self.sanitizedJSON(json)
        Self.runOnMainRunLoop { [weak self] in
            self?.webView?.evaluateJavaScript("window.melosNative._resolve(\(id), \(safe))") { _, error in
                if let error {
                    self?.appendLog("pont JS (_resolve \(id)) échoué : \(error.localizedDescription)")
                }
            }
        }
    }

    private func runUpdater(args: [String], completion: @escaping (String) -> Void) {
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            completion("{\"ok\":false,\"error\":\"Moteur Python introuvable.\"}")
            return
        }
        let py = pythonURL
        let cwd = serverURL
        let env = pythonEnvironment(for: activeConfig)
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let proc = Process()
            proc.executableURL = py
            proc.arguments = ["-m", "melos.updater"] + args
            proc.currentDirectoryURL = cwd
            proc.environment = env
            let outPipe = Pipe()
            let errPipe = Pipe()
            proc.standardOutput = outPipe
            proc.standardError = errPipe
            do {
                try proc.run()
                var errData = Data()
                let group = DispatchGroup()
                group.enter()
                DispatchQueue.global(qos: .utility).async {
                    errData = errPipe.fileHandleForReading.readDataToEndOfFile()
                    group.leave()
                }
                let data = outPipe.fileHandleForReading.readDataToEndOfFile()
                group.wait()
                proc.waitUntilExit()
                if let text = String(data: data, encoding: .utf8),
                   !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    completion(text)
                } else {
                    let errText = String(data: errData, encoding: .utf8) ?? ""
                    self?.appendLog("updater (\(args.joined(separator: " "))) échec : \(errText.prefix(200))")
                    completion("{\"ok\":false,\"error\":\"Opération impossible.\"}")
                }
            } catch {
                self?.appendLog("updater impossible : \(error.localizedDescription)")
                completion("{\"ok\":false,\"error\":\"Moteur de mise à jour indisponible.\"}")
            }
        }
    }

    // MARK: - Ouverture à la connexion

    private var loginItemEnabled: Bool {
        SMAppService.mainApp.status == .enabled
    }

    private func refreshLoginItemMenu() {
        loginItemMenu?.state = loginItemEnabled ? .on : .off
    }

    @objc private func toggleLoginItem(_ sender: Any?) {
        let service = SMAppService.mainApp
        do {
            if service.status == .enabled {
                try service.unregister()
            } else {
                try service.register()
            }
        } catch {
            let alert = NSAlert()
            alert.messageText = "macOS n’a pas accepté l’ouverture à la connexion"
            alert.informativeText = "Tu peux l’ajouter à la main : Réglages Système › Général › Ouverture à la connexion.\n\n\(error.localizedDescription)"
            alert.runModal()
        }
        refreshLoginItemMenu()
    }

    // MARK: - Import / Push vers R2

    private func presentPushPanel() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = true
        panel.canCreateDirectories = false
        panel.prompt = "Importer"
        panel.message = "Choisis des fichiers audio ou un dossier à envoyer vers Melos Cloud."
        panel.title = "Importer dans Melos Cloud"

        if window.isVisible {
            panel.beginSheetModal(for: window) { [weak self] response in
                guard response == .OK else { return }
                let paths = panel.urls.filter(\.isFileURL).map { $0.standardizedFileURL.path }
                if !paths.isEmpty { self?.deliverDrop(paths) }
            }
        } else if panel.runModal() == .OK {
            let paths = panel.urls.filter(\.isFileURL).map { $0.standardizedFileURL.path }
            if !paths.isEmpty { deliverDrop(paths) }
        }
    }

    private func notifyCloudPush(state: String, message: String) {
        let payload: [String: String] = ["state": state, "message": message]
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8) else { return }
        DispatchQueue.main.async { [weak self] in
            self?.webView?.evaluateJavaScript(
                "if (window.melosNative && typeof window.melosNative._onCloudPush === 'function') { const p = \(json); window.melosNative._onCloudPush(p.state, p.message); }",
                completionHandler: nil
            )
        }
    }

    private func pythonEnvironment(for config: CloudConfig?) -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let pylib = home + "/Library/Application Support/Melos/pylib"
        env["PYTHONPATH"] = pylib + ":" + serverURL.path + ":" + sitePackagesURL.path
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["MELOS_BUNDLE"] = "1"
        env["MELOS_APP_PATH"] = Bundle.main.bundlePath
        if let config {
            env["MELOS_CLOUD_URL"] = config.url.absoluteString
            env["MELOS_SYNC_TOKEN"] = config.token
        }
        env["MELOS_PARENT_PID"] = String(ProcessInfo.processInfo.processIdentifier)
        env.removeValue(forKey: "PYTHONHOME")
        let extra = "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin"
        if let current = env["PATH"], !current.isEmpty {
            env["PATH"] = extra + ":" + current
        } else {
            env["PATH"] = extra + ":/usr/bin:/bin:/usr/sbin:/sbin"
        }
        return env
    }

    @discardableResult
    private func deliverDrop(_ paths: [String]) -> Bool {
        guard screen == .web, let config = activeConfig else {
            appendLog("dépôt ignoré : Melos Cloud non connecté")
            return false
        }
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            notifyCloudPush(state: "error", message: "Moteur Python introuvable pour l’envoi cloud.")
            return false
        }
        notifyCloudPush(state: "start", message: "Envoi vers Melos Cloud (\(paths.count) élément(s))…")
        let py = pythonURL
        let cwd = serverURL
        let env = pythonEnvironment(for: config)
        let handle = serverLogHandle()
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }
            let proc = Process()
            proc.executableURL = py
            proc.arguments = ["-m", "melos.cloud_sync", "push"] + paths
            proc.currentDirectoryURL = cwd
            proc.environment = env
            proc.standardOutput = handle
            proc.standardError = handle
            do {
                try proc.run()
                proc.waitUntilExit()
                if proc.terminationStatus == 0 {
                    self.appendLog("envoi cloud terminé (\(paths.count) élément(s))")
                    self.notifyCloudPush(state: "done", message: "Envoyé vers Melos Cloud.")
                } else {
                    self.appendLog("envoi cloud échoué (code \(proc.terminationStatus))")
                    self.notifyCloudPush(state: "error", message: "Envoi cloud échoué (voir le journal).")
                }
            } catch {
                self.appendLog("envoi cloud impossible : \(error.localizedDescription)")
                self.notifyCloudPush(state: "error", message: "Envoi cloud impossible.")
            }
        }
        return true
    }

    // MARK: - Navigation

    func webView(_ webView: WKWebView,
                 decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        if navigationAction.targetFrame == nil || isExternalURL(url) {
            if isExternalURL(url) { NSWorkspace.shared.open(url) }
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView,
                 createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url, isExternalURL(url) {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pendingReload?.cancel()
        pendingReload = nil
    }

    func webView(_ webView: WKWebView,
                 didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        let nsError = error as NSError
        if nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled {
            return
        }
        guard screen == .web, let url = activeConfig?.url else { return }
        appendLog("chargement initial impossible (\(nsError.localizedDescription)) ; nouvelle tentative dans 3s.")
        pendingReload?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self, !self.isQuitting, self.screen == .web, self.activeConfig?.url == url else { return }
            self.webView.load(URLRequest(url: url))
        }
        pendingReload = item
        DispatchQueue.main.asyncAfter(deadline: .now() + 3.0, execute: item)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if screen == .web { webView.reload() }
    }

    private func isAllowedHost(_ host: String) -> Bool {
        guard let cloudHost = activeConfig?.url.host?.lowercased() else { return false }
        if host == cloudHost { return true }
        let cloudIsLocal = cloudHost == "127.0.0.1" || cloudHost == "localhost" || cloudHost == "::1"
        return cloudIsLocal && (host == "127.0.0.1" || host == "localhost" || host == "::1")
    }

    private func isExternalURL(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased() else { return false }
        switch scheme {
        case "about", "blob", "data":
            return false
        case "http", "https":
            return !isAllowedHost((url.host ?? "").lowercased())
        default:
            return true
        }
    }

    // MARK: - Écrans

    private func show(_ view: NSView) {
        container.subviews.forEach { $0.removeFromSuperview() }
        view.frame = container.bounds
        view.autoresizingMask = [.width, .height]
        container.addSubview(view)
    }

    private func showWebView(url: URL) {
        screen = .web
        setupURLField = nil
        setupTokenField = nil
        setupErrorLabel = nil
        show(webView)
        if loadedURL == url {
            webView.reload()
        } else {
            loadedURL = url
            webView.load(URLRequest(url: url))
        }
        window.makeFirstResponder(webView)
    }

    private func showSetupScreen(cancellable: Bool) {
        pendingReload?.cancel()
        pendingReload = nil
        pendingSessionRetry?.cancel()
        pendingSessionRetry = nil
        screen = .setup
        let view = BackdropView(frame: container.bounds)
        view.autoresizingMask = [.width, .height]

        let title = NSTextField(labelWithString: "Connecter Melos Cloud")
        title.font = NSFont.systemFont(ofSize: 22, weight: .semibold)
        title.textColor = Palette.text
        title.alignment = .center

        let subtitle = NSTextField(wrappingLabelWithString: "Renseigne l’adresse de ton Worker Melos Cloud et ton jeton de synchronisation (enregistrés localement dans ~/.config/melos/cloud.json).")
        subtitle.font = NSFont.systemFont(ofSize: 13)
        subtitle.textColor = Palette.secondaryText
        subtitle.alignment = .center
        subtitle.preferredMaxLayoutWidth = 420

        let urlLabel = NSTextField(labelWithString: "Adresse du serveur")
        urlLabel.font = NSFont.systemFont(ofSize: 12, weight: .medium)
        urlLabel.textColor = Palette.secondaryText

        let urlField = NSTextField()
        urlField.placeholderString = "https://melos-cloud.example.workers.dev"
        urlField.stringValue = activeConfig?.url.absoluteString ?? ""
        urlField.textColor = Palette.text
        urlField.backgroundColor = Palette.fieldBackground
        urlField.isBezeled = true
        urlField.bezelStyle = .roundedBezel
        urlField.translatesAutoresizingMaskIntoConstraints = false
        urlField.widthAnchor.constraint(equalToConstant: 400).isActive = true

        let tokenLabel = NSTextField(labelWithString: "Jeton de synchronisation")
        tokenLabel.font = NSFont.systemFont(ofSize: 12, weight: .medium)
        tokenLabel.textColor = Palette.secondaryText

        let tokenField = NSSecureTextField()
        tokenField.placeholderString = "SYNC_TOKEN"
        tokenField.stringValue = activeConfig?.token ?? ""
        tokenField.textColor = Palette.text
        tokenField.backgroundColor = Palette.fieldBackground
        tokenField.isBezeled = true
        tokenField.bezelStyle = .roundedBezel
        tokenField.translatesAutoresizingMaskIntoConstraints = false
        tokenField.widthAnchor.constraint(equalToConstant: 400).isActive = true

        let errorLabel = NSTextField(wrappingLabelWithString: "")
        errorLabel.font = NSFont.systemFont(ofSize: 12)
        errorLabel.textColor = Palette.errorText
        errorLabel.alignment = .center
        errorLabel.preferredMaxLayoutWidth = 400
        errorLabel.isHidden = true

        let saveButton = NSButton(title: "Enregistrer et connecter", target: self, action: #selector(submitSetup))
        saveButton.bezelStyle = .rounded
        saveButton.keyEquivalent = "\r"

        var buttonViews: [NSView] = []
        if cancellable, activeConfig != nil {
            let cancelButton = NSButton(title: "Annuler", target: self, action: #selector(cancelSetup))
            cancelButton.bezelStyle = .rounded
            cancelButton.keyEquivalent = "\u{1b}"
            buttonViews.append(cancelButton)
        }
        buttonViews.append(saveButton)

        let buttons = NSStackView(views: buttonViews)
        buttons.orientation = .horizontal
        buttons.spacing = 10

        let form = NSStackView(views: [urlLabel, urlField, tokenLabel, tokenField])
        form.orientation = .vertical
        form.alignment = .leading
        form.spacing = 6
        form.setCustomSpacing(14, after: urlField)

        let stack = NSStackView(views: [title, subtitle, form, errorLabel, buttons])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 16
        stack.setCustomSpacing(24, after: subtitle)
        stack.translatesAutoresizingMaskIntoConstraints = false

        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 460),
        ])

        setupURLField = urlField
        setupTokenField = tokenField
        setupErrorLabel = errorLabel
        show(view)
        window.makeFirstResponder(urlField.stringValue.isEmpty ? urlField : tokenField)
    }

    @objc private func submitSetup() {
        let rawURL = setupURLField?.stringValue ?? ""
        let rawToken = setupTokenField?.stringValue ?? ""
        do {
            let config = try CloudConfig.save(rawURL: rawURL, rawToken: rawToken)
            appendLog("Configuration Melos Cloud enregistrée (\(config.url.absoluteString)).")
            connect(to: config, forceAgentRestart: true)
        } catch {
            setupErrorLabel?.stringValue = error.localizedDescription
            setupErrorLabel?.isHidden = false
        }
    }

    @objc private func cancelSetup() {
        guard let config = activeConfig else { return }
        showWebView(url: config.url)
    }

    // MARK: - Agent Cloud

    private func connect(to config: CloudConfig, forceAgentRestart: Bool = false) {
        activeConfig = config
        appendLog("Connexion à Melos Cloud : \(config.url.absoluteString)")
        ensureCloudSession(for: config, retryAttempt: 0) { [weak self] in
            guard let self, !self.isQuitting, self.activeConfig?.url == config.url else { return }
            self.showWebView(url: config.url)
        }
        if forceAgentRestart {
            restartCloudAgent()
        } else {
            launchCloudAgent(config: config)
        }
    }

    /// Ouvre ou prolonge automatiquement la session WebKit depuis le jeton local (`cloud.json`)
    /// pour éviter toute saisie du code d’accès dans l’app macOS.
    private func ensureCloudSession(for config: CloudConfig, retryAttempt: Int, completion: (() -> Void)? = nil) {
        pendingSessionRetry?.cancel()
        pendingSessionRetry = nil
        let endpoint = config.url.appendingPathComponent("api/auth/sync-session")
        var req = URLRequest(url: endpoint)
        req.httpMethod = "POST"
        req.timeoutInterval = 3.0
        req.setValue("Bearer \(config.token)", forHTTPHeaderField: "Authorization")

        let finish: () -> Void = {
            if let completion {
                DispatchQueue.main.async { completion() }
            }
        }

        let task = URLSession.shared.dataTask(with: req) { [weak self] _, response, error in
            guard let self else { finish(); return }
            guard error == nil,
                  let http = response as? HTTPURLResponse,
                  http.statusCode == 200 else {
                let detail = error?.localizedDescription ?? "HTTP \((response as? HTTPURLResponse)?.statusCode ?? 0)"
                self.appendLog("session auto indisponible (\(detail))")
                finish()
                // Si le réseau n’est pas encore prêt au démarrage, on retente en arrière-plan.
                if retryAttempt < 6 {
                    let delay = TimeInterval(retryAttempt < 3 ? 5 : 15)
                    let item = DispatchWorkItem { [weak self] in
                        guard let self, !self.isQuitting, self.activeConfig?.url == config.url else { return }
                        self.ensureCloudSession(for: config, retryAttempt: retryAttempt + 1)
                    }
                    DispatchQueue.main.async {
                        self.pendingSessionRetry = item
                        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: item)
                    }
                }
                return
            }

            var headers: [String: String] = [:]
            for (k, v) in http.allHeaderFields {
                if let ks = k as? String, let vs = v as? String {
                    headers[ks] = vs
                }
            }
            let cookies = HTTPCookie.cookies(withResponseHeaderFields: headers, for: config.url)
            guard !cookies.isEmpty else {
                finish()
                return
            }
            DispatchQueue.main.async {
                let store = self.webView.configuration.websiteDataStore.httpCookieStore
                let group = DispatchGroup()
                for cookie in cookies {
                    group.enter()
                    store.setCookie(cookie) { group.leave() }
                }
                group.notify(queue: .main) {
                    self.appendLog("session Melos Cloud synchronisée automatiquement.")
                    if let completion {
                        completion()
                    } else if self.screen == .web {
                        self.webView.evaluateJavaScript(
                            "window.dispatchEvent(new Event('melos:session-refreshed'));",
                            completionHandler: nil
                        )
                    }
                }
            }
        }
        task.resume()
    }

    private func updateCloudAgentStatus(active: Bool) {
        DispatchQueue.main.async { [weak self] in
            self?.cloudAgentMenu?.title = active ? "Mode Cloud · Agent actif" : "Mode Cloud · Agent inactif"
        }
    }

    private func launchCloudAgent(config: CloudConfig) {
        guard !isQuitting, !isTerminating() else { return }
        if let existing = child, existing.isRunning {
            updateCloudAgentStatus(active: true)
            return
        }
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            updateCloudAgentStatus(active: false)
            appendLog("Agent Cloud non lancé : Python embarqué introuvable.")
            return
        }
        pendingRestart?.cancel()
        pendingRestart = nil

        let proc = Process()
        proc.executableURL = pythonURL
        proc.arguments = ["-m", "melos.cloud_sync", "agent", "--interval", "15"]
        proc.currentDirectoryURL = serverURL
        proc.environment = pythonEnvironment(for: config)
        let handle = serverLogHandle()
        proc.standardOutput = handle
        proc.standardError = handle
        proc.terminationHandler = { [weak self] exited in
            DispatchQueue.main.async { self?.handleChildExit(exited) }
        }
        do {
            try proc.run()
            childStartedAt = Date()
            rememberChild(proc)
            updateCloudAgentStatus(active: true)
            appendLog("Agent Cloud lancé (pid \(proc.processIdentifier), intervalle 15s)")
        } catch {
            updateCloudAgentStatus(active: false)
            appendLog("Agent Cloud impossible à lancer : \(error.localizedDescription)")
        }
    }

    private func stopChild(_ proc: Process, grace: TimeInterval) {
        guard proc.isRunning else { return }
        appendLog("Arrêt de l’agent (pid \(proc.processIdentifier)) : SIGTERM.")
        proc.terminate()
        let deadline = Date().addingTimeInterval(grace)
        while proc.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if proc.isRunning {
            appendLog("L’agent ne s’arrête pas : SIGKILL.")
            kill(proc.processIdentifier, SIGKILL)
        }
    }

    private func rememberChild(_ proc: Process?) {
        childLock.lock()
        childMirror = proc
        childLock.unlock()
        child = proc
    }

    private func mirroredChild() -> Process? {
        childLock.lock()
        defer { childLock.unlock() }
        return childMirror
    }

    private func beginTermination() -> Bool {
        childLock.lock()
        defer { childLock.unlock() }
        if terminating { return false }
        terminating = true
        return true
    }

    private func isTerminating() -> Bool {
        childLock.lock()
        defer { childLock.unlock() }
        return terminating
    }

    private func handleChildExit(_ proc: Process) {
        guard child === proc else { return }
        let uptime = childStartedAt.map { Date().timeIntervalSince($0) } ?? 0
        childStartedAt = nil
        rememberChild(nil)
        updateCloudAgentStatus(active: false)

        guard !isQuitting, !isTerminating(), activeConfig != nil else { return }
        if uptime >= Self.healthyUptimeSeconds {
            restartAttempts = 0
        }
        guard restartAttempts < Self.restartDelays.count else {
            appendLog("Agent Cloud arrêté (code \(proc.terminationStatus)) après \(restartAttempts) relances ; arrêt des tentatives automatiques.")
            return
        }
        let delay = Self.restartDelays[restartAttempts]
        restartAttempts += 1
        appendLog("Agent Cloud arrêté (code \(proc.terminationStatus)) ; relance \(restartAttempts)/\(Self.restartDelays.count) dans \(Int(delay))s.")
        let item = DispatchWorkItem { [weak self] in
            guard let self, !self.isQuitting, !self.isTerminating(), let current = self.activeConfig else { return }
            self.launchCloudAgent(config: current)
        }
        pendingRestart = item
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: item)
    }

    @objc private func restartCloudAgent() {
        guard let config = activeConfig else {
            showSetupScreen(cancellable: false)
            return
        }
        pendingRestart?.cancel()
        pendingRestart = nil
        restartAttempts = 0
        if let existing = child, existing.isRunning {
            rememberChild(nil)
            updateCloudAgentStatus(active: false)
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self else { return }
                self.stopChild(existing, grace: 3.0)
                DispatchQueue.main.async {
                    guard !self.isQuitting, !self.isTerminating() else { return }
                    self.launchCloudAgent(config: self.activeConfig ?? config)
                }
            }
        } else {
            launchCloudAgent(config: config)
        }
    }

    @objc private func runCloudBackup() {
        guard let config = activeConfig else {
            showSetupScreen(cancellable: false)
            return
        }
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            notifyCloudPush(state: "error", message: "Moteur Python introuvable pour la sauvegarde.")
            return
        }
        notifyCloudPush(state: "start", message: "Sauvegarde de la base D1 en cours…")
        let py = pythonURL
        let cwd = serverURL
        let env = pythonEnvironment(for: config)
        let handle = serverLogHandle()
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }
            let proc = Process()
            proc.executableURL = py
            proc.arguments = ["-m", "melos.cloud_sync", "backup"]
            proc.currentDirectoryURL = cwd
            proc.environment = env
            proc.standardOutput = handle
            proc.standardError = handle
            do {
                try proc.run()
                proc.waitUntilExit()
                if proc.terminationStatus == 0 {
                    self.appendLog("sauvegarde cloud D1 terminée")
                    self.notifyCloudPush(state: "done", message: "Sauvegarde D1 enregistrée sur le Mac.")
                } else {
                    self.appendLog("sauvegarde cloud D1 échouée (code \(proc.terminationStatus))")
                    self.notifyCloudPush(state: "error", message: "Sauvegarde D1 échouée (voir le journal).")
                }
            } catch {
                self.appendLog("sauvegarde cloud D1 impossible : \(error.localizedDescription)")
                self.notifyCloudPush(state: "error", message: "Sauvegarde D1 impossible.")
            }
        }
    }

    @objc private func openUpdates() {
        open(route: "#/reglages?s=application")
    }

    @objc private func configureCloud() {
        showMainWindow()
        showSetupScreen(cancellable: activeConfig != nil)
    }

    // MARK: - Journal

    private func ensureLogHandleLocked() -> FileHandle? {
        if let logHandle { return logHandle }
        let file = logFileURL
        do {
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            if !FileManager.default.fileExists(atPath: file.path) {
                FileManager.default.createFile(atPath: file.path, contents: nil)
            }
            let handle = try FileHandle(forWritingTo: file)
            handle.seekToEndOfFile()
            logHandle = handle
            return handle
        } catch {
            return nil
        }
    }

    private func serverLogHandle() -> FileHandle? {
        logQueue.sync { ensureLogHandleLocked() }
    }

    private func appendLog(_ line: String) {
        logQueue.sync {
            guard let handle = ensureLogHandleLocked() else { return }
            let stamp = ISO8601DateFormatter().string(from: Date())
            if let data = "[\(stamp)] \(line)\n".data(using: .utf8) {
                try? handle.write(contentsOf: data)
            }
        }
    }

    @objc private func openLog() {
        let file = logFileURL
        if FileManager.default.fileExists(atPath: file.path) {
            NSWorkspace.shared.open(file)
        } else {
            try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            NSWorkspace.shared.open(file.deletingLastPathComponent())
        }
    }

    // MARK: - Actions

    @objc private func reloadPage() {
        if screen == .web { webView.reload() }
    }

    @objc private func openInBrowser() {
        guard let url = activeConfig?.url else { return }
        NSWorkspace.shared.open(url)
    }

    @objc private func showAbout() {
        let credits = NSAttributedString(
            string: "Melos Cloud sur Mac.",
            attributes: [
                .font: NSFont.systemFont(ofSize: 11),
                .foregroundColor: NSColor.secondaryLabelColor,
            ]
        )
        let options: [NSApplication.AboutPanelOptionKey: Any] = [
            .applicationName: "Melos",
            .applicationVersion: version,
            .version: version,
            .credits: credits,
        ]
        NSApp.orderFrontStandardAboutPanel(options: options)
    }

    // MARK: - Lecture (menu et raccourcis)

    private static func keyScript(code: String, key: String, meta: Bool, guardEditing: Bool) -> String {
        """
        (() => {
          const el = document.activeElement;
          const tag = el && el.tagName ? el.tagName : '';
          const editing = !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(tag));
          if (editing && \(guardEditing)) return 'editing';
          window.dispatchEvent(new KeyboardEvent('keydown', {
            code: '\(code)', key: '\(key)', metaKey: \(meta), bubbles: true, cancelable: true,
          }));
          return 'ok';
        })()
        """
    }

    private static func volumeScript(delta: Double) -> String {
        """
        (() => {
          const input = document.querySelector('.volume input[type="range"]');
          if (!input) return 'no-slider';
          const now = parseFloat(input.value);
          const next = Math.max(0, Math.min(1, (Number.isFinite(now) ? now : 0) + (\(delta))));
          input.value = String(next);
          input.dispatchEvent(new Event('input', { bubbles: true }));
          return 'ok';
        })()
        """
    }

    private static let searchScript = """
    (() => {
      const focus = () => {
        const el = document.querySelector('.searchbox input[type="search"]')
          || document.querySelector('input[type="search"]')
          || document.querySelector('.searchbox input');
        if (!el) return false;
        el.focus();
        try { el.select(); } catch (err) { /* champ vide */ }
        return true;
      };
      if (location.hash !== '#/recherche') location.hash = '#/recherche';
      if (focus()) return 'ok';
      setTimeout(focus, 150);
      return 'pending';
    })()
    """

    private func runMediaScript(_ script: String, label: String) {
        guard screen == .web else { return }
        webView.evaluateJavaScript(script) { [weak self] result, error in
            if let error {
                self?.appendLog("raccourci \(label) refusé : \(error.localizedDescription)")
            } else if let outcome = result as? String, !["ok", "pending", "editing"].contains(outcome) {
                self?.appendLog("raccourci \(label) sans effet (\(outcome))")
            }
        }
    }

    @objc private func togglePlayback() {
        runMediaScript(Self.keyScript(code: "Space", key: " ", meta: false, guardEditing: true), label: "lecture")
    }

    @objc private func previousTrack() {
        runMediaScript(Self.keyScript(code: "ArrowLeft", key: "ArrowLeft", meta: true, guardEditing: false),
                       label: "précédent")
    }

    @objc private func nextTrack() {
        runMediaScript(Self.keyScript(code: "ArrowRight", key: "ArrowRight", meta: true, guardEditing: false),
                       label: "suivant")
    }

    @objc private func volumeUp() {
        runMediaScript(Self.volumeScript(delta: 0.05), label: "volume plus")
    }

    @objc private func volumeDown() {
        runMediaScript(Self.volumeScript(delta: -0.05), label: "volume moins")
    }

    @objc private func focusSearch() {
        runMediaScript(Self.searchScript, label: "recherche")
    }

    private func handleShortcut(_ event: NSEvent) -> Bool {
        guard screen == .web, !webEditing else { return false }
        let flags = event.modifierFlags.intersection([.command, .option, .control, .shift])
        guard flags == [.command] else { return false }
        switch event.keyCode {
        case 126: volumeUp(); return true
        case 125: volumeDown(); return true
        case 123: previousTrack(); return true
        case 124: nextTrack(); return true
        default: return false
        }
    }

    private func open(route: String) {
        showMainWindow()
        guard screen == .web else { return }
        let safe = route.replacingOccurrences(of: "\"", with: "")
        webView.evaluateJavaScript("if (location.hash !== \"\(safe)\") { location.hash = \"\(safe)\"; }",
                                   completionHandler: nil)
    }

    // MARK: - Menus

    private func buildMenu() {
        let mainMenu = NSMenu()

        // Melos
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu(title: "Melos")
        appItem.submenu = appMenu

        let about = NSMenuItem(title: "À propos de Melos", action: #selector(showAbout), keyEquivalent: "")
        about.target = self
        appMenu.addItem(about)

        let checkUpdates = NSMenuItem(title: "Vérifier les mises à jour…", action: #selector(openUpdates), keyEquivalent: "")
        checkUpdates.target = self
        appMenu.addItem(checkUpdates)

        appMenu.addItem(.separator())

        let status = NSMenuItem(title: "Mode Cloud · Agent inactif", action: nil, keyEquivalent: "")
        status.isEnabled = false
        cloudAgentMenu = status
        appMenu.addItem(status)

        let restartAgent = NSMenuItem(title: "Relancer l’agent", action: #selector(restartCloudAgent), keyEquivalent: "")
        restartAgent.target = self
        appMenu.addItem(restartAgent)

        let backup = NSMenuItem(title: "Sauvegarder la base (D1)", action: #selector(runCloudBackup), keyEquivalent: "")
        backup.target = self
        appMenu.addItem(backup)

        let configItem = NSMenuItem(title: "Configurer Melos Cloud…", action: #selector(configureCloud), keyEquivalent: ",")
        configItem.target = self
        appMenu.addItem(configItem)

        appMenu.addItem(.separator())

        let logItem = NSMenuItem(title: "Ouvrir le journal", action: #selector(openLog), keyEquivalent: "")
        logItem.target = self
        appMenu.addItem(logItem)

        let browser = NSMenuItem(title: "Ouvrir dans le navigateur", action: #selector(openInBrowser), keyEquivalent: "")
        browser.target = self
        appMenu.addItem(browser)

        let login = NSMenuItem(title: "Ouvrir à la connexion", action: #selector(toggleLoginItem(_:)), keyEquivalent: "")
        login.target = self
        loginItemMenu = login
        appMenu.addItem(login)

        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Masquer Melos", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")

        let hideOthers = NSMenuItem(
            title: "Masquer les autres",
            action: #selector(NSApplication.hideOtherApplications(_:)),
            keyEquivalent: "h"
        )
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(hideOthers)

        appMenu.addItem(withTitle: "Tout afficher", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quitter Melos", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")

        // Édition
        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "Édition")
        editItem.submenu = editMenu
        editMenu.addItem(withTitle: "Annuler", action: Selector(("undo:")), keyEquivalent: "z")
        let redo = NSMenuItem(title: "Rétablir", action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        editMenu.addItem(redo)
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Couper", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copier", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Coller", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Tout sélectionner", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")

        // Lecture
        let playItem = NSMenuItem()
        mainMenu.addItem(playItem)
        let playMenu = NSMenu(title: "Lecture")
        playMenu.autoenablesItems = false
        playItem.submenu = playMenu

        let toggle = NSMenuItem(title: "Lecture ou pause", action: #selector(togglePlayback), keyEquivalent: " ")
        toggle.target = self
        toggle.keyEquivalentModifierMask = []
        playMenu.addItem(toggle)
        playPauseMenu = toggle

        let previous = NSMenuItem(title: "Précédent", action: #selector(previousTrack), keyEquivalent: Self.leftArrow)
        previous.target = self
        playMenu.addItem(previous)

        let next = NSMenuItem(title: "Suivant", action: #selector(nextTrack), keyEquivalent: Self.rightArrow)
        next.target = self
        playMenu.addItem(next)

        playMenu.addItem(.separator())

        let louder = NSMenuItem(title: "Volume plus", action: #selector(volumeUp), keyEquivalent: Self.upArrow)
        louder.target = self
        playMenu.addItem(louder)

        let quieter = NSMenuItem(title: "Volume moins", action: #selector(volumeDown), keyEquivalent: Self.downArrow)
        quieter.target = self
        playMenu.addItem(quieter)

        playMenu.addItem(.separator())

        let search = NSMenuItem(title: "Rechercher", action: #selector(focusSearch), keyEquivalent: "f")
        search.target = self
        playMenu.addItem(search)

        // Présentation
        let viewItem = NSMenuItem()
        mainMenu.addItem(viewItem)
        let viewMenu = NSMenu(title: "Présentation")
        viewItem.submenu = viewMenu
        let reload = NSMenuItem(title: "Recharger", action: #selector(reloadPage), keyEquivalent: "r")
        reload.target = self
        viewMenu.addItem(reload)
        let fullScreen = NSMenuItem(
            title: "Plein écran",
            action: #selector(NSWindow.toggleFullScreen(_:)),
            keyEquivalent: "f"
        )
        fullScreen.keyEquivalentModifierMask = [.command, .control]
        viewMenu.addItem(fullScreen)

        // Fenêtre
        let windowItem = NSMenuItem()
        mainMenu.addItem(windowItem)
        let windowMenu = NSMenu(title: "Fenêtre")
        windowItem.submenu = windowMenu
        windowMenu.addItem(withTitle: "Réduire", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Fermer", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let show = NSMenuItem(title: "Afficher Melos", action: #selector(showMainWindow), keyEquivalent: "")
        show.target = self
        windowMenu.addItem(show)

        NSApp.mainMenu = mainMenu
        NSApp.windowsMenu = windowMenu
    }
}

// MARK: - Notifications

final class Notifier: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notifier()
    var onOpen: ((String) -> Void)?

    private var center: UNUserNotificationCenter?
    private var log: ((String) -> Void)?

    func start(log: @escaping (String) -> Void) {
        self.log = log
        guard Bundle.main.bundleIdentifier != nil else {
            log("notifications : aucun identifiant de bundle, notifications ignorées")
            return
        }
        let center = UNUserNotificationCenter.current()
        self.center = center
        center.delegate = self
        center.requestAuthorization(options: [.alert]) { granted, error in
            var line = granted ? "notifications : autorisation accordée"
                               : "notifications : non autorisées, rien ne sera affiché"
            if let error { line += " (\(error.localizedDescription))" }
            log(line)
        }
    }

    func post(identifier: String, title: String, body: String, route: String?) {
        guard let center else {
            log?("notification impossible : système indisponible")
            return
        }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        if let route { content.userInfo = ["route": route] }
        let request = UNNotificationRequest(identifier: identifier, content: content, trigger: nil)
        center.add(request) { [weak self] error in
            guard let error else { return }
            self?.log?("notification refusée : \(error.localizedDescription)")
        }
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        if let route = response.notification.request.content.userInfo["route"] as? String {
            DispatchQueue.main.async { self.onOpen?(route) }
        }
        completionHandler()
    }
}
