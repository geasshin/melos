// Melos — coque AppKit/WKWebView autour du serveur Python embarqué.
// Un seul fichier, aucun paquet tiers. Compilé par desktop/build.sh avec :
//   swiftc -O -swift-version 5 -target arm64-apple-macosx13.0
//          -framework Cocoa -framework WebKit -framework UserNotifications

import AppKit
import Darwin
import UserNotifications
import WebKit
import ServiceManagement

private enum Palette {
    static let background = NSColor(srgbRed: 15.0 / 255.0, green: 16.0 / 255.0, blue: 18.0 / 255.0, alpha: 1.0)
    static let text = NSColor(srgbRed: 0.93, green: 0.93, blue: 0.94, alpha: 1.0)
    static let secondaryText = NSColor(srgbRed: 0.62, green: 0.63, blue: 0.66, alpha: 1.0)
}

// Point d’entrée du fichier unique (pas de @main : swiftc traite ce fichier
// comme le module principal). La référence forte garde le délégué en vie.
let melosApplication = NSApplication.shared
let melosDelegate = AppDelegate()
melosApplication.delegate = melosDelegate
melosApplication.setActivationPolicy(.regular)
melosApplication.run()

/// Racine de la fenêtre : peint le fond sombre, sans flash blanc.
final class BackdropView: NSView {
    override var isOpaque: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        Palette.background.setFill()
        dirtyRect.fill()
    }
}

/// Fenêtre de Melos. Les raccourcis de lecture passent par ici avant la page : WebKit garde
/// sinon ⌘↑ et ⌘↓ pour son propre défilement, et le menu ne les voit jamais.
final class MelosWindow: NSWindow {
    var shortcutHandler: ((NSEvent) -> Bool)?

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if let shortcutHandler, shortcutHandler(event) { return true }
        return super.performKeyEquivalent(with: event)
    }
}

/// C2 : la vue web accepte qu’on lui lâche un dossier ou des fichiers venus du Finder. La coque prend
/// ce glisser avant WebKit : WebKit ouvrirait le fichier (la navigation vers `file://` part vers
/// l’application par défaut), et la page ne connaît jamais le chemin d’un fichier déposé. Un glisser
/// né dans la page (un titre vers le panneau) reste à WebKit ; un glisser venu d’ailleurs sans aucun
/// fichier (un lien, du texte) est refusé sans rien faire.
final class MelosWebView: WKWebView {
    /// Reçoit les chemins déposés ; rend vrai si le dépôt a été transmis à la page.
    var onFileDrop: (([String]) -> Bool)?
    /// Vrai pendant un glisser venu d’une autre application : la coque le traite, WebKit ne le voit pas.
    private var nativeDrag = false

    /// Les chemins locaux du presse-papiers d’un glisser, dans l’ordre, sans doublon. Une adresse
    /// distante n’en fait pas partie (`urlReadingFileURLsOnly`).
    static func fileDropPaths(from pasteboard: NSPasteboard) -> [String] {
        let objects = pasteboard.readObjects(forClasses: [NSURL.self],
                                             options: [.urlReadingFileURLsOnly: true]) ?? []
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

    /// Le chemin commun au vrai dépôt et au banc d’essai (`MELOS_DROP_TEST`).
    @discardableResult
    func acceptFileDrop(from pasteboard: NSPasteboard) -> Bool {
        let paths = Self.fileDropPaths(from: pasteboard)
        guard !paths.isEmpty, let onFileDrop else { return false }
        return onFileDrop(paths)
    }

    private func dropOperation(_ sender: NSDraggingInfo) -> NSDragOperation {
        guard onFileDrop != nil, !Self.fileDropPaths(from: sender.draggingPasteboard).isEmpty else { return [] }
        let mask = sender.draggingSourceOperationMask
        if mask.contains(.copy) { return .copy }
        if mask.contains(.generic) { return .generic }
        return []
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        // `draggingSource` ne vaut nil que pour un glisser venu d’une autre application.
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
        nativeDrag ? acceptFileDrop(from: sender.draggingPasteboard) : super.performDragOperation(sender)
    }

    override func concludeDragOperation(_ sender: NSDraggingInfo?) {
        if !nativeDrag { super.concludeDragOperation(sender) }
    }
    // Pas de `draggingEnded` : WKWebView ne l’implémente pas, l’appel à super planterait.
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private enum Screen {
        case starting
        case web
        case error
    }

    private var window: NSWindow!
    private var container: BackdropView!
    private var webView: MelosWebView!

    private var child: Process?
    private var ownedChild = false
    // Le fil principal écrit `child` ; le gestionnaire de signal le lit depuis un autre fil.
    // Ce miroir sous verrou évite un `DispatchQueue.main.sync` dans un chemin d’arrêt : le fil
    // principal n’attend jamais, même si la coque reçoit un signal pendant une alerte modale.
    private let childLock = NSLock()
    private var childMirror: Process?
    // Posé par le chemin d’arrêt par signal, lu par `handleChildExit` : sans lui, la mort de
    // l’enfant pendant les trois secondes de grâce déclencherait une relance automatique, et le
    // serveur relancé survivrait à la coque — exactement le défaut qu’on ferme.
    private var terminating = false
    private var logHandle: FileHandle?
    private var logQueue = DispatchQueue(label: "fr.aurelientrouble.melos.log")
    private var activityToken: NSObjectProtocol?
    private var watchdog: Timer?
    private var loginItemMenu: NSMenuItem?
    private var cloudAgentMenu: NSMenuItem?
    private var systemShuttingDown = false

    // SIGTERM, SIGINT et SIGHUP ne passent pas par `applicationShouldTerminate` : AppKit meurt
    // sans arrêter l’enfant, qui garde le port. Les sources de dispatch livrent le signal hors du
    // contexte async-signal-safe, sur leur propre file, une seule fois.
    private var signalSources: [DispatchSourceSignal] = []
    private let signalQueue = DispatchQueue(label: "fr.aurelientrouble.melos.signals")

    // É1 : menu Lecture. L’entrée de lecture est désactivée pendant la saisie, sinon la barre
    // d’espace serait avalée par le menu au lieu d’écrire dans le champ.
    private var playPauseMenu: NSMenuItem?
    private var downloadTimer: Timer?
    private var updateTimer: Timer?
    private var trackedDownloads: Set<Int> = []
    private var webEditing = false

    private var screen: Screen = .starting
    private var startupInFlight = false
    private var didRestart = false
    private var hasLoadedUI = false
    private var isQuitting = false
    private var dropTestStarted = false
    // Le banc d’essai y lit la réponse de la page ; un vrai dépôt ne la lit que dans le journal.
    private var dropAnswerObserver: ((String) -> Void)?

    // MARK: - Bundle et environnement

    // Touches fléchées pour les entrées de menu (cordes de fonction AppKit).
    private static let leftArrow = String(UnicodeScalar(UInt32(NSLeftArrowFunctionKey))!)
    private static let rightArrow = String(UnicodeScalar(UInt32(NSRightArrowFunctionKey))!)
    private static let upArrow = String(UnicodeScalar(UInt32(NSUpArrowFunctionKey))!)
    private static let downArrow = String(UnicodeScalar(UInt32(NSDownArrowFunctionKey))!)

    private var version: String {
        (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? "1.0.0"
    }

    private var port: Int {
        if let raw = ProcessInfo.processInfo.environment["MELOS_PORT"],
           let value = Int(raw), value > 0, value < 65536 {
            return value
        }
        return 8642
    }

    private var cloudURL: URL? {
        if let raw = ProcessInfo.processInfo.environment["MELOS_CLOUD_URL"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !raw.isEmpty, let url = URL(string: raw), url.scheme == "https" || url.scheme == "http" {
            return url
        }
        if let raw = UserDefaults.standard.string(forKey: "cloudURL")?.trimmingCharacters(in: .whitespacesAndNewlines),
           !raw.isEmpty, let url = URL(string: raw), url.scheme == "https" || url.scheme == "http" {
            return url
        }
        return nil
    }

    private var hasCloudConfig: Bool {
        if let tok = ProcessInfo.processInfo.environment["MELOS_SYNC_TOKEN"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !tok.isEmpty {
            return true
        }
        let cfg = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".config/melos/cloud.json")
        return FileManager.default.fileExists(atPath: cfg.path)
    }

    private func updateCloudAgentStatus(active: Bool) {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.cloudURL != nil else { return }
            self.cloudAgentMenu?.title = active ? "Mode Cloud · Agent actif" : "Mode Cloud · Agent inactif"
        }
    }

    private var baseURL: URL {
        cloudURL ?? URL(string: "http://127.0.0.1:\(port)")!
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
            reason: "Melos sert la musique"
        )
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.willPowerOffNotification, object: nil, queue: .main
        ) { [weak self] _ in
            // Extinction, redémarrage ou fin de session : ne pas bloquer avec une confirmation.
            self?.systemShuttingDown = true
        }
        refreshLoginItemMenu()
        Notifier.shared.onOpen = { [weak self] route in self?.open(route: route) }
        Notifier.shared.start { [weak self] line in self?.appendLog(line) }
        NSApp.activate(ignoringOtherApps: true)
        installSignalHandlers()
        startServerFlow(restarting: false)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag {
            showMainWindow()
        }
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard let proc = child, proc.isRunning else {
            isQuitting = true
            return .terminateNow
        }
        // En mode Cloud, l’iPhone reste en ligne sur Cloudflare : quitter coupe seulement l’agent Mac, sans alerte.
        if cloudURL == nil && !systemShuttingDown && !updateInProgress() && !UserDefaults.standard.bool(forKey: "quietQuit") {
            let alert = NSAlert()
            alert.messageText = "Quitter Melos coupe l’accès depuis l’iPhone"
            alert.informativeText = "Le Mac sert la musique : sans Melos ouvert, l’application de l’iPhone ne répond plus. "
                + "Fermer la fenêtre suffit pour continuer à écouter, et Melos peut se relancer tout seul à la connexion."
            alert.addButton(withTitle: "Fermer la fenêtre")
            alert.addButton(withTitle: "Quitter quand même")
            alert.showsSuppressionButton = true
            alert.suppressionButton?.title = "Ne plus demander"
            let response = alert.runModal()
            if alert.suppressionButton?.state == .on {
                UserDefaults.standard.set(true, forKey: "quietQuit")
            }
            if response == .alertFirstButtonReturn {
                window?.close()
                return .terminateCancel
            }
        }
        // Posé avant tout : empêche un lancement d’enfant en cours de démarrage.
        isQuitting = true
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }
            self.stopChild(proc, grace: 3.0)
            self.logQueue.sync {
                try? self.logHandle?.close()
                self.logHandle = nil
            }
            DispatchQueue.main.async {
                NSApp.reply(toApplicationShouldTerminate: true)
            }
        }
        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        watchdog?.invalidate()
        watchdog = nil
        downloadTimer?.invalidate()
        downloadTimer = nil
        updateTimer?.invalidate()
        updateTimer = nil
        if let token = activityToken {
            ProcessInfo.processInfo.endActivity(token)
            activityToken = nil
        }
    }

    // MARK: - Signaux

    /// Un `kill`, un Ctrl-C ou une fermeture de session n’appellent pas `applicationShouldTerminate` :
    /// AppKit s’arrête sur place et l’enfant garde le port 8642. Ces trois signaux passent donc par
    /// une source de dispatch, qui les livre hors du contexte async-signal-safe (on n’y fait aucun
    /// appel non réentrant) et sur une file à elle : le fil principal n’est jamais bloqué.
    /// L’enfant lancé par le LaunchAgent n’est pas à nous (`child` vaut nil) : le serveur permanent
    /// survit à la fermeture de la coque, comme avant.
    private func installSignalHandlers() {
        for sig in [SIGTERM, SIGINT, SIGHUP] {
            // La source ne se déclenche que si le signal est ignoré par défaut : sinon il tue.
            signal(sig, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: sig, queue: signalQueue)
            source.setEventHandler { [weak self] in self?.terminateFromSignal(sig) }
            source.resume()
            signalSources.append(source)
        }
    }

    /// Exécuté sur `signalQueue`, sérialisé : un second signal ne relance pas un arrêt en cours.
    private func terminateFromSignal(_ sig: Int32) {
        guard beginTermination() else { return }
        appendLog("Signal \(sig) reçu : arrêt du serveur puis fermeture.")
        // Le fil principal l’apprend aussi : `launchChild` refuse alors tout démarrage en attente.
        DispatchQueue.main.async { [weak self] in self?.isQuitting = true }
        let proc = mirroredChild()
        // Hors du fil principal : les trois secondes de grâce n’ont rien à y faire.
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else {
                exit(0)
            }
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
        if window.isMiniaturized {
            window.deminiaturize(nil)
        }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    // MARK: - WKWebView et pont JavaScript

    private func buildWebView() {
        let controller = WKUserContentController()
        let script = Self.bridgeScript(version: version)
        controller.addUserScript(WKUserScript(source: script, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        controller.add(self, name: "melos")

        let config = WKWebViewConfiguration()
        config.userContentController = controller
        config.mediaTypesRequiringUserActionForPlayback = []
        config.defaultWebpagePreferences.allowsContentJavaScript = true

        webView = MelosWebView(frame: container.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.navigationDelegate = self
        webView.onFileDrop = { [weak self] paths in self?.deliverDrop(paths) ?? false }
        // Pas de fond blanc avant le premier rendu de la page.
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
          pickFolder() { return new Promise((resolve) => { const id = ++this._n; this._cb[id] = resolve; window.webkit.messageHandlers.melos.postMessage({ type: 'pickFolder', id }); }); },
          loginItem() { return new Promise((resolve) => { const id = ++this._n; this._cb[id] = resolve; window.webkit.messageHandlers.melos.postMessage({ type: 'loginItem', id }); }); },
          setLoginItem(on) { return new Promise((resolve) => { const id = ++this._n; this._cb[id] = resolve; window.webkit.messageHandlers.melos.postMessage({ type: 'setLoginItem', id, value: !!on }); }); },
          _resolve(id, value) { const cb = this._cb[id]; delete this._cb[id]; if (cb) cb(value); },
          onDrop: null,
          _onCloudPush: null,
          _drop(paths) { return typeof this.onDrop === 'function' ? this.onDrop(paths) : 'unready'; },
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

    /// Vrai quand le serveur est en train de se remplacer (mise à jour depuis les réglages).
    /// Requête locale bornée : une fermeture ne doit jamais attendre plus d’une seconde et demie.
    private func updateInProgress() -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/update") else { return false }
        let semaphore = DispatchSemaphore(value: 0)
        var status: String?
        var request = URLRequest(url: url)
        request.timeoutInterval = 1.5
        let task = URLSession.shared.dataTask(with: request) { data, _, _ in
            defer { semaphore.signal() }
            guard let data,
                  let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let job = object["job"] as? [String: Any] else { return }
            status = job["status"] as? String
        }
        task.resume()
        _ = semaphore.wait(timeout: .now() + 1.6)
        guard let status else { return false }
        return ["downloading", "verifying", "unpacking", "installing", "done"].contains(status)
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

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "melos",
              let body = message.body as? [String: Any],
              let type = body["type"] as? String else { return }

        switch type {
        case "pickFolder":
            let id = (body["id"] as? NSNumber)?.intValue ?? 0
            presentFolderPanel(id: id)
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
        case "openExternal":
            if let raw = body["url"] as? String, let url = URL(string: raw) {
                NSWorkspace.shared.open(url)
            }
        case "editing":
            webEditing = (body["value"] as? Bool) ?? false
            // Désactivée, l’entrée ne prend pas la barre d’espace : elle va au champ de saisie.
            playPauseMenu?.isEnabled = !webEditing
        default:
            break
        }
    }

    private func presentFolderPanel(id: Int) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.prompt = "Choisir"
        panel.message = "Choisissez un dossier pour Melos."
        panel.title = "Choisir un dossier"

        if window.isVisible {
            panel.beginSheetModal(for: window) { [weak self] response in
                self?.finishFolderPanel(id: id, url: response == .OK ? panel.url : nil)
            }
        } else {
            let response = panel.runModal()
            finishFolderPanel(id: id, url: response == .OK ? panel.url : nil)
        }
    }

    private func finishFolderPanel(id: Int, url: URL?) {
        let value: String
        if let url {
            value = Self.jsonString(url.path) ?? "null"
        } else {
            value = "null"
        }
        webView.evaluateJavaScript("window.melosNative._resolve(\(id), \(value))", completionHandler: nil)
    }

    /// Rend une valeur simple (booléen, chaîne) à la page, par le pont `melosNative`.
    private func resolve(id: Int, value: Bool) {
        webView.evaluateJavaScript("window.melosNative._resolve(\(id), \(value ? "true" : "false"))",
                                   completionHandler: nil)
    }

    // MARK: - Dépôt de fichiers (C2)

    /// Les chemins lâchés sur la fenêtre passent à la page (`melosNative._drop`), qui mène à la
    /// bibliothèque et lance l’import. `callAsyncJavaScript` attend sa réponse : `started`, `refused`,
    /// ou `unready` si la page n’a pas encore posé son `onDrop`.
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

    private func deliverDrop(_ paths: [String]) -> Bool {
        guard screen == .web else {
            appendLog("dépôt ignoré : la page n’est pas affichée")
            return false
        }
        if let remote = cloudURL {
            guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
                notifyCloudPush(state: "error", message: "Moteur Python introuvable pour l’envoi cloud.")
                return false
            }
            guard hasCloudConfig else {
                notifyCloudPush(state: "error", message: "Configuration cloud absente (~/.config/melos/cloud.json).")
                return false
            }
            notifyCloudPush(state: "start", message: "Envoi vers le cloud (\(paths.count) élément(s))…")
            let py = pythonURL
            let cwd = serverURL
            let sp = sitePackagesURL
            let handle = serverLogHandle()
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self else { return }
                let proc = Process()
                proc.executableURL = py
                proc.arguments = ["-m", "melos.cloud_sync", "push"] + paths
                proc.currentDirectoryURL = cwd
                var env = ProcessInfo.processInfo.environment
                env["PYTHONPATH"] = cwd.path + ":" + sp.path
                env["PYTHONNOUSERSITE"] = "1"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                env["PYTHONUNBUFFERED"] = "1"
                env["MELOS_CLOUD_URL"] = remote.absoluteString
                env.removeValue(forKey: "PYTHONHOME")
                let home = FileManager.default.homeDirectoryForCurrentUser.path
                let extra = "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin"
                env["PATH"] = (env["PATH"].map { !$0.isEmpty ? extra + ":" + $0 : extra + ":/usr/bin:/bin:/usr/sbin:/sbin" }) ?? extra + ":/usr/bin:/bin:/usr/sbin:/sbin"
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
        webView.callAsyncJavaScript("return await window.melosNative._drop(paths);",
                                    arguments: ["paths": paths], in: nil, in: .page) { [weak self] result in
            let answer: String
            switch result {
            case .success(let value):
                answer = (value as? String) ?? String(describing: value)
            case .failure(let error):
                answer = "erreur : \(error.localizedDescription)"
            }
            self?.appendLog("dépôt de \(paths.count) élément(s) : \(answer)")
            self?.dropAnswerObserver?(answer)
        }
        return true
    }

    /// Banc d’essai du dépôt, sans souris : `MELOS_DROP_TEST="<chemin>|<chemin>|https://…"` écrit ces
    /// adresses dans un presse-papiers privé et appelle ce que `performDragOperation` appelle avec le
    /// presse-papiers du glisser. Lu seulement sur un port d’essai avec un dossier de données jetable
    /// (`MELOS_PORT` autre que 8642, `MELOS_DATA` posé) : le vrai Melos ne l’exécute jamais.
    private func runDropTestIfAsked() {
        let env = ProcessInfo.processInfo.environment
        guard !dropTestStarted, let raw = env["MELOS_DROP_TEST"], !raw.isEmpty else { return }
        dropTestStarted = true
        guard env["MELOS_PORT"] != nil, port != 8642, !(env["MELOS_DATA"] ?? "").isEmpty else {
            reportDropTest("refusé : banc réservé à un port d’essai avec MELOS_DATA")
            return
        }
        let urls: [NSURL] = raw.split(separator: "|").compactMap { part in
            let item = part.trimmingCharacters(in: .whitespaces)
            if item.isEmpty { return nil }
            if item.hasPrefix("http://") || item.hasPrefix("https://") { return NSURL(string: item) }
            return NSURL(fileURLWithPath: item)
        }
        let pasteboard = NSPasteboard(name: NSPasteboard.Name("fr.aurelientrouble.melos.drop-test"))
        pasteboard.clearContents()
        pasteboard.writeObjects(urls)
        attemptDropTest(pasteboard, attempt: 1)
    }

    private func attemptDropTest(_ pasteboard: NSPasteboard, attempt: Int) {
        reportDropTest("tentative \(attempt), chemins lus : \(MelosWebView.fileDropPaths(from: pasteboard))")
        dropAnswerObserver = { [weak self] answer in
            guard let self else { return }
            self.dropAnswerObserver = nil
            self.reportDropTest("réponse de la page : \(answer)")
            if answer == "unready" && attempt < 20 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                    self.attemptDropTest(pasteboard, attempt: attempt + 1)
                }
            } else {
                pasteboard.releaseGlobally()
            }
        }
        // Le même appel que `performDragOperation`, avec ce presse-papiers à la place de celui du glisser.
        if !webView.acceptFileDrop(from: pasteboard) {
            dropAnswerObserver = nil
            reportDropTest("dépôt refusé : aucun fichier local")
            pasteboard.releaseGlobally()
        }
    }

    private func reportDropTest(_ line: String) {
        appendLog("banc de dépôt : \(line)")
        FileHandle.standardError.write(Data("MELOS_DROP_TEST \(line)\n".utf8))
    }

    private static func jsonString(_ value: String) -> String? {
        guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed]) else {
            return nil
        }
        return String(data: data, encoding: .utf8)
    }

    // MARK: - Navigation

    func webView(_ webView: WKWebView,
                 decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else {
            decisionHandler(.allow)
            return
        }
        if navigationAction.targetFrame == nil {
            if isExternalURL(url) {
                NSWorkspace.shared.open(url)
            }
            decisionHandler(.cancel)
            return
        }
        if isExternalURL(url) {
            NSWorkspace.shared.open(url)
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
        runDropTestIfAsked()
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        if screen == .web {
            webView.reload()
        }
    }

    private func isAllowedHost(_ host: String) -> Bool {
        if host == "127.0.0.1" || host == "localhost" || host == "::1" { return true }
        if let cloudHost = cloudURL?.host?.lowercased(), host == cloudHost { return true }
        return false
    }

    private func isExternalURL(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased() else { return false }
        switch scheme {
        case "about", "blob", "data":
            return false
        case "http", "https":
            let host = (url.host ?? "").lowercased()
            return !isAllowedHost(host)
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

    private func showLoading(_ message: String) {
        let view = BackdropView(frame: container.bounds)
        view.autoresizingMask = [.width, .height]

        let spinner = NSProgressIndicator()
        spinner.style = .spinning
        spinner.isIndeterminate = true
        spinner.controlSize = .regular
        spinner.startAnimation(nil)
        spinner.translatesAutoresizingMaskIntoConstraints = false

        let title = NSTextField(labelWithString: message)
        title.font = NSFont.systemFont(ofSize: 18, weight: .semibold)
        title.textColor = Palette.text
        title.alignment = .center

        let subtitle = NSTextField(labelWithString: "Préparation de la bibliothèque et du serveur local.")
        subtitle.font = NSFont.systemFont(ofSize: 13)
        subtitle.textColor = Palette.secondaryText
        subtitle.alignment = .center

        let stack = NSStackView(views: [spinner, title, subtitle])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 12
        stack.setCustomSpacing(20, after: spinner)
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 560),
        ])

        show(view)
    }

    private func showError(_ message: String) {
        screen = .error
        let view = BackdropView(frame: container.bounds)
        view.autoresizingMask = [.width, .height]

        let icon = NSImageView()
        icon.image = NSImage(systemSymbolName: "exclamationmark.triangle.fill", accessibilityDescription: nil)
        icon.contentTintColor = NSColor.systemOrange
        icon.symbolConfiguration = NSImage.SymbolConfiguration(pointSize: 32, weight: .regular)
        icon.translatesAutoresizingMaskIntoConstraints = false
        icon.widthAnchor.constraint(equalToConstant: 42).isActive = true
        icon.heightAnchor.constraint(equalToConstant: 38).isActive = true

        let title = NSTextField(labelWithString: "Melos n’a pas pu démarrer")
        title.font = NSFont.systemFont(ofSize: 20, weight: .semibold)
        title.textColor = Palette.text
        title.alignment = .center

        let body = NSTextField(wrappingLabelWithString: message)
        body.font = NSFont.systemFont(ofSize: 13)
        body.textColor = Palette.secondaryText
        body.alignment = .center
        body.maximumNumberOfLines = 0
        body.preferredMaxLayoutWidth = 460

        let logButton = NSButton(title: "Ouvrir le journal", target: self, action: #selector(openLog))
        logButton.bezelStyle = .rounded
        logButton.keyEquivalent = ""
        let retryButton = NSButton(title: "Réessayer", target: self, action: #selector(retryStartup))
        retryButton.bezelStyle = .rounded
        retryButton.keyEquivalent = "\r"

        let buttons = NSStackView(views: [logButton, retryButton])
        buttons.orientation = .horizontal
        buttons.spacing = 10
        buttons.alignment = .centerY

        let stack = NSStackView(views: [icon, title, body, buttons])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 14
        stack.setCustomSpacing(20, after: body)
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 540),
        ])

        show(view)
        window.makeFirstResponder(retryButton)
    }

    private func showWebView() {
        screen = .web
        container.subviews.forEach { $0.removeFromSuperview() }
        webView.frame = container.bounds
        webView.autoresizingMask = [.width, .height]
        container.addSubview(webView)
        if hasLoadedUI {
            webView.reload()
        } else {
            hasLoadedUI = true
            webView.load(URLRequest(url: baseURL))
        }
        window.makeFirstResponder(webView)
    }

    // MARK: - Serveur

    private func launchCloudAgent(remote: URL) {
        guard !isQuitting else { return }
        if let existing = child, existing.isRunning {
            updateCloudAgentStatus(active: true)
            return
        }
        guard hasCloudConfig, FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
            updateCloudAgentStatus(active: false)
            appendLog("Mode cloud : agent non lancé (config ou Python absent).")
            return
        }
        let proc = Process()
        proc.executableURL = pythonURL
        proc.arguments = ["-m", "melos.cloud_sync", "agent", "--interval", "30"]
        proc.currentDirectoryURL = serverURL
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = serverURL.path + ":" + sitePackagesURL.path
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["MELOS_CLOUD_URL"] = remote.absoluteString
        env["MELOS_PARENT_PID"] = String(ProcessInfo.processInfo.processIdentifier)
        env.removeValue(forKey: "PYTHONHOME")
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let extra = "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin"
        if let current = env["PATH"], !current.isEmpty {
            env["PATH"] = extra + ":" + current
        } else {
            env["PATH"] = extra + ":/usr/bin:/bin:/usr/sbin:/sbin"
        }
        proc.environment = env
        let handle = serverLogHandle()
        proc.standardOutput = handle
        proc.standardError = handle
        proc.terminationHandler = { [weak self] exited in
            DispatchQueue.main.async { self?.handleChildExit(exited) }
        }
        do {
            try proc.run()
            rememberChild(proc)
            ownedChild = true
            updateCloudAgentStatus(active: true)
            startWatchdog()
            appendLog("Agent Cloud lancé (pid \(proc.processIdentifier), intervalle 30s)")
        } catch {
            updateCloudAgentStatus(active: false)
            appendLog("Agent Cloud impossible à lancer : \(error.localizedDescription)")
        }
    }

    private func startServerFlow(restarting: Bool) {
        if let remote = cloudURL {
            startupInFlight = false
            appendLog("Mode cloud actif : \(remote.absoluteString)")
            showWebView()
            launchCloudAgent(remote: remote)
            return
        }
        guard !startupInFlight else { return }
        startupInFlight = true
        screen = .starting
        showLoading(restarting ? "Melos redémarre…" : "Melos démarre…")

        let port = self.port
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }

            // Un enfant à nous tourne déjà : le garder s’il est sain, sinon l’arrêter.
            if let existing = self.snapshotChild(), existing.isRunning {
                if Self.probe(port: port, timeout: 1.0).melos {
                    self.completeStartup()
                    return
                }
                self.stopChild(existing, grace: 2.0)
                DispatchQueue.main.sync {
                    if self.child === existing {
                        self.rememberChild(nil)
                        self.ownedChild = false
                    }
                }
            }

            let first = Self.probe(port: port, timeout: 1.0)
            if first.melos {
                self.completeStartup()
                return
            }
            if first.answered || Self.portIsOpen(port: port) {
                self.failStartup("Le port \(port) est déjà utilisé par une autre application.")
                return
            }

            guard let proc = self.launchChild(port: port) else { return }

            let deadline = Date().addingTimeInterval(25.0)
            while Date() < deadline {
                if !proc.isRunning {
                    Thread.sleep(forTimeInterval: 0.25)
                    let late = Self.probe(port: port, timeout: 1.0)
                    if late.melos {
                        self.completeStartup()
                        return
                    }
                    if late.answered || Self.portIsOpen(port: port) {
                        self.failStartup("Le port \(port) est déjà utilisé par une autre application.")
                    } else {
                        self.failStartup("Le serveur Melos s’est arrêté au démarrage (code \(proc.terminationStatus)).\n\nLe journal donne le détail.")
                    }
                    return
                }
                if Self.probe(port: port, timeout: 0.8).melos {
                    self.completeStartup()
                    return
                }
                Thread.sleep(forTimeInterval: 0.35)
            }
            self.failStartup("Le serveur Melos n’a pas répondu dans les 25 secondes.\n\nLe journal donne le détail.")
        }
    }

    private func completeStartup() {
        DispatchQueue.main.async {
            self.startupInFlight = false
            if self.child?.isRunning != true {
                self.rememberChild(nil)
                self.ownedChild = false
            }
            self.showWebView()
            self.startWatchdog()
            self.startWatchers()
        }
    }

    private func failStartup(_ message: String) {
        DispatchQueue.main.async {
            self.startupInFlight = false
            self.showError(message)
        }
    }

    private func snapshotChild() -> Process? {
        DispatchQueue.main.sync { self.child }
    }

    /// Toute écriture de `child` passe par ici : le miroir sous verrou suit, et le gestionnaire de
    /// signal lit l’enfant depuis sa file sans jamais interroger le fil principal.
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

    /// Un seul chemin d’arrêt par signal : le second appel (autre signal) repart aussitôt.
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

    @discardableResult
    private func launchChild(port: Int) -> Process? {
        var launched: Process?
        DispatchQueue.main.sync {
            guard !self.isQuitting else { return }
            guard FileManager.default.isExecutableFile(atPath: self.pythonURL.path) else {
                self.failStartup("Le moteur Python embarqué est introuvable.\n\nRéinstallez Melos.")
                return
            }

            let proc = Process()
            proc.executableURL = self.pythonURL
            var arguments = ["-m", "melos", "--host", "0.0.0.0", "--port", String(port)]
            // Bancs d’essai seulement : un dossier de données et de musique jetables, pour qu’un essai
            // n’écrive jamais dans la vraie bibliothèque. Sans ces variables, rien ne change.
            let benchEnv = ProcessInfo.processInfo.environment
            if let data = benchEnv["MELOS_DATA"], !data.isEmpty { arguments += ["--data-dir", data] }
            if let music = benchEnv["MELOS_MUSIC"], !music.isEmpty { arguments += ["--music-dir", music] }
            proc.arguments = arguments
            proc.currentDirectoryURL = self.serverURL

            var env = ProcessInfo.processInfo.environment
            env["PYTHONPATH"] = self.serverURL.path + ":" + self.sitePackagesURL.path
            env["PYTHONNOUSERSITE"] = "1"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env["PYTHONUNBUFFERED"] = "1"
            // Le serveur s’en sert pour accepter de se remplacer lui-même (mise à jour).
            env["MELOS_BUNDLE"] = "1"
            // … et pour se surveiller : si la coque meurt sans avoir pu l’arrêter (SIGKILL,
            // panique), il voit ce pid disparaître et sort seul au lieu de garder le port 8642.
            env["MELOS_PARENT_PID"] = String(ProcessInfo.processInfo.processIdentifier)
            env["MELOS_APP_PATH"] = Bundle.main.bundlePath
            env.removeValue(forKey: "PYTHONHOME")
            let home = FileManager.default.homeDirectoryForCurrentUser.path
            let extra = "/opt/homebrew/bin:/usr/local/bin:\(home)/.local/bin"
            if let current = env["PATH"], !current.isEmpty {
                env["PATH"] = extra + ":" + current
            } else {
                env["PATH"] = extra + ":/usr/bin:/bin:/usr/sbin:/sbin"
            }
            proc.environment = env

            let handle = self.serverLogHandle()
            proc.standardOutput = handle
            proc.standardError = handle
            proc.terminationHandler = { [weak self] exited in
                DispatchQueue.main.async { self?.handleChildExit(exited) }
            }

            do {
                try proc.run()
                self.rememberChild(proc)
                self.ownedChild = true
                self.appendLog("Lancement de \(self.pythonURL.path) -m melos --host 0.0.0.0 --port \(port) (pid \(proc.processIdentifier))")
                launched = proc
            } catch {
                self.failStartup("Le serveur Melos n’a pas pu être lancé.\n\n\(error.localizedDescription)")
            }
        }
        return launched
    }

    private func stopChild(_ proc: Process, grace: TimeInterval) {
        guard proc.isRunning else { return }
        self.appendLog("Arrêt du serveur (pid \(proc.processIdentifier)) : SIGTERM.")
        proc.terminate()
        let deadline = Date().addingTimeInterval(grace)
        while proc.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if proc.isRunning {
            self.appendLog("Le serveur ne s’arrête pas : SIGKILL.")
            kill(proc.processIdentifier, SIGKILL)
        }
    }

    private func startWatchdog() {
        guard watchdog == nil else { return }
        let timer = Timer(timeInterval: 2.0, repeats: true) { [weak self] _ in
            guard let self else { return }
            if let proc = self.child, !proc.isRunning {
                self.handleChildExit(proc)
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        watchdog = timer
    }

    private func handleChildExit(_ proc: Process) {
        guard child === proc else { return }
        rememberChild(nil)
        updateCloudAgentStatus(active: false)
        guard !isQuitting, !isTerminating(), ownedChild else { return }
        if let remote = cloudURL {
            if didRestart {
                appendLog("Agent Cloud arrêté de nouveau ; plus de relance automatique.")
            } else {
                didRestart = true
                appendLog("Agent Cloud arrêté (code \(proc.terminationStatus)) ; relance automatique.")
                launchCloudAgent(remote: remote)
            }
            return
        }
        switch screen {
        case .starting, .error:
            return
        case .web:
            if didRestart {
                appendLog("Le serveur s’est arrêté de nouveau ; plus de relance automatique.")
                showError("Le serveur Melos s’est arrêté de façon inattendue (code \(proc.terminationStatus)).")
            } else {
                didRestart = true
                appendLog("Le serveur s’est arrêté (code \(proc.terminationStatus)) ; relance automatique.")
                startServerFlow(restarting: true)
            }
        }
    }

    // MARK: - Journal

    private func serverLogHandle() -> FileHandle? {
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

    private func appendLog(_ line: String) {
        logQueue.sync {
            guard let handle = logHandle else { return }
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

    // MARK: - Santé du serveur

    private struct Health {
        let melos: Bool
        let answered: Bool
    }

    private static func probe(port: Int, timeout: TimeInterval) -> Health {
        guard let url = URL(string: "http://127.0.0.1:\(port)/api/health") else {
            return Health(melos: false, answered: false)
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = timeout
        request.cachePolicy = .reloadIgnoringLocalCacheData

        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = timeout
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        let session = URLSession(configuration: config)

        var result = Health(melos: false, answered: false)
        let semaphore = DispatchSemaphore(value: 0)
        let task = session.dataTask(with: request) { data, response, _ in
            if let http = response as? HTTPURLResponse, http.statusCode == 200, let data,
               let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               (object["app"] as? String) == "Melos" {
                result = Health(melos: true, answered: true)
            } else if response != nil {
                result = Health(melos: false, answered: true)
            }
            semaphore.signal()
        }
        task.resume()
        _ = semaphore.wait(timeout: .now() + timeout + 0.5)
        session.invalidateAndCancel()
        return result
    }

    private static func portIsOpen(port: Int) -> Bool {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        defer { close(fd) }

        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_port = in_port_t(UInt16(port).bigEndian)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")

        let result = withUnsafePointer(to: &address) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { socketAddress in
                connect(fd, socketAddress, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        return result == 0
    }

    // MARK: - Actions

    @objc private func retryStartup() {
        didRestart = false
        startServerFlow(restarting: screen == .web)
    }

    @objc private func reloadPage() {
        if screen == .web {
            webView.reload()
        } else {
            retryStartup()
        }
    }

    @objc private func openInBrowser() {
        NSWorkspace.shared.open(baseURL)
    }

    @objc private func showAbout() {
        let credits = NSAttributedString(
            string: "La musique d’Aurélien, servie par son Mac.",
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

    // La page porte déjà les gestes du Mac (static/js/player.js écoute la barre d’espace et
    // ⌘←/⌘→) : la coque renvoie donc les mêmes événements clavier plutôt que d’inventer un
    // second chemin. Le volume et la recherche passent par les commandes que la page utilise
    // elle-même (le curseur de volume, le champ de recherche).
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
        guard screen == .web else {
            appendLog("raccourci \(label) : la page n’est pas encore affichée")
            return
        }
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

    /// Les flèches de lecture, lues avant la page : WebKit garde ⌘↑ et ⌘↓ pour son propre
    /// défilement, et le menu ne les voit alors jamais. La barre d’espace n’est pas traitée ici :
    /// elle passe par l’entrée de menu, que le système laisse au champ de saisie quand la page
    /// écrit (entrée désactivée pendant une saisie, vérifié à la main).
    private func handleShortcut(_ event: NSEvent) -> Bool {
        // Dans un champ de saisie, ⌘← et ⌘→ déplacent le curseur : la page garde ses raccourcis.
        guard screen == .web, !webEditing else { return false }
        let flags = event.modifierFlags.intersection([.command, .option, .control, .shift])
        guard flags == [.command] else { return false }
        switch event.keyCode {
        case 126:
            volumeUp()
            return true
        case 125:
            volumeDown()
            return true
        case 123:
            previousTrack()
            return true
        case 124:
            nextTrack()
            return true
        default:
            return false
        }
    }

    // MARK: - Signaux du serveur (téléchargements, version)

    private func startWatchers() {
        if downloadTimer == nil {
            let timer = Timer(timeInterval: 10.0, repeats: true) { [weak self] _ in self?.pollDownloads() }
            RunLoop.main.add(timer, forMode: .common)
            downloadTimer = timer
            pollDownloads()
        }
        if updateTimer == nil {
            checkUpdate()
            let timer = Timer(timeInterval: 6 * 3600, repeats: true) { [weak self] _ in self?.checkUpdate() }
            RunLoop.main.add(timer, forMode: .common)
            updateTimer = timer
        }
    }

    private func getJSON(_ path: String, _ done: @escaping ([String: Any]?) -> Void) {
        guard let url = URL(string: "http://127.0.0.1:\(port)\(path)") else { done(nil); return }
        var request = URLRequest(url: url)
        request.timeoutInterval = 5
        request.cachePolicy = .reloadIgnoringLocalCacheData
        let task = URLSession.shared.dataTask(with: request) { data, _, _ in
            var object: [String: Any]?
            if let data { object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] }
            DispatchQueue.main.async { done(object) }
        }
        task.resume()
    }

    private func postJSON(_ path: String, _ done: @escaping ([String: Any]?) -> Void) {
        guard let url = URL(string: "http://127.0.0.1:\(port)\(path)") else { done(nil); return }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 20
        // Même corps que le client : `api.post` envoie toujours un objet JSON.
        request.httpBody = Data("{}".utf8)
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.cachePolicy = .reloadIgnoringLocalCacheData
        let task = URLSession.shared.dataTask(with: request) { data, _, _ in
            var object: [String: Any]?
            if let data { object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] }
            DispatchQueue.main.async { done(object) }
        }
        task.resume()
    }

    /// La file de téléchargements n’a pas de flux poussé : la coque interroge les mêmes routes que
    /// l’interface (`/api/downloads?scope=active`), retient ce qui était en cours et annonce ce qui
    /// vient d’arriver. Sans serveur qui réponde, rien ne s’affiche et rien ne casse.
    private func pollDownloads() {
        guard screen == .web else { return }
        getJSON("/api/downloads?scope=active") { [weak self] object in
            guard let self, let object else { return }
            let items = (object["items"] as? [[String: Any]]) ?? []
            let inFlight = items
                .filter { ($0["status"] as? String) != "choice" }
                .compactMap { ($0["id"] as? NSNumber)?.intValue }
            let before = self.trackedDownloads
            self.trackedDownloads = Set(inFlight)
            if !before.isEmpty && self.trackedDownloads.isEmpty {
                self.announceFinishedDownloads(before)
            }
            // Une file qui travaille se surveille de plus près ; une file au repos, toutes les dix secondes.
            self.downloadTimer?.fireDate = Date().addingTimeInterval(self.trackedDownloads.isEmpty ? 10 : 2.5)
        }
    }

    private func announceFinishedDownloads(_ ids: Set<Int>) {
        getJSON("/api/downloads?scope=recent") { [weak self] object in
            guard let self, let object else { return }
            let items = (object["items"] as? [[String: Any]]) ?? []
            let done = items.filter { item in
                guard let id = (item["id"] as? NSNumber)?.intValue, ids.contains(id) else { return false }
                return (item["status"] as? String) == "done"
            }
            guard !done.isEmpty else { return }
            let (title, body) = Self.summary(for: done)
            Notifier.shared.post(identifier: "melos-download-\(Int(Date().timeIntervalSince1970))",
                                 title: title, body: body, route: "#/bibliotheque")
            self.appendLog("notification : \(title) · \(body)")
        }
    }

    private static func summary(for items: [[String: Any]]) -> (String, String) {
        if items.count == 1, let only = items.first {
            let name = (only["title"] as? String) ?? "Un titre"
            let detail = [(only["artist"] as? String) ?? "", (only["album"] as? String) ?? ""]
                .filter { !$0.isEmpty }
                .joined(separator: " · ")
            return ("« \(name) » est prêt", detail.isEmpty ? "Dans ta bibliothèque." : detail)
        }
        var seen: Set<String> = []
        var albums: [String] = []
        for item in items {
            guard let album = item["album"] as? String, !album.isEmpty, !seen.contains(album) else { continue }
            seen.insert(album)
            albums.append(album)
        }
        let body = albums.isEmpty ? "Dans ta bibliothèque." : albums.prefix(3).joined(separator: " · ")
        return ("\(items.count) titres sont prêts", body)
    }

    /// C-25 : le serveur sait déjà qu’une version plus récente existe (`GET /api/update`, sans
    /// réseau). La coque le dit une fois, et n’installe rien : le remplacement reste un clic dans
    /// Réglages › Version.
    private func checkUpdate() {
        guard screen == .web else { return }
        getJSON("/api/update") { [weak self] state in
            guard let self, let state, (state["bundled"] as? Bool) == true else { return }
            if Self.updateCheckIsStale(state["checked_at"] as? String) {
                self.postJSON("/api/update/check") { [weak self] fresh in self?.announceUpdate(fresh) }
            } else {
                self.announceUpdate(state)
            }
        }
    }

    private static func updateCheckIsStale(_ stamp: String?) -> Bool {
        guard let stamp, let date = ISO8601DateFormatter().date(from: stamp) else { return true }
        return Date().timeIntervalSince(date) > 6 * 3600
    }

    private func announceUpdate(_ state: [String: Any]?) {
        guard let state, (state["available"] as? Bool) == true,
              let latest = state["latest"] as? String, !latest.isEmpty else { return }
        let key = "notifiedUpdate"
        guard UserDefaults.standard.string(forKey: key) != latest else { return }
        UserDefaults.standard.set(latest, forKey: key)
        Notifier.shared.post(identifier: "melos-update-\(latest)",
                             title: "Melos \(latest) est disponible",
                             body: "Réglages › Version l’installe quand tu veux. Rien ne se remplace sans ton clic.",
                             route: "#/reglages")
        appendLog("notification : Melos \(latest) est disponible")
    }

    /// Ouvre l’application sur une page, depuis une notification.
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

        if cloudURL != nil {
            let status = NSMenuItem(title: "Mode Cloud · Agent inactif", action: nil, keyEquivalent: "")
            status.isEnabled = false
            cloudAgentMenu = status
            appMenu.addItem(status)
            appMenu.addItem(.separator())
        }

        let browser = NSMenuItem(title: "Ouvrir dans le navigateur", action: #selector(openInBrowser), keyEquivalent: "")
        browser.target = self
        appMenu.addItem(browser)

        let login = NSMenuItem(title: "Ouvrir à la connexion", action: #selector(toggleLoginItem(_:)), keyEquivalent: "")
        login.target = self
        loginItemMenu = login
        appMenu.addItem(login)

        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Masquer Melos", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")

        let hideOthers = NSMenuItem(title: "Masquer les autres",
                                    action: #selector(NSApplication.hideOtherApplications(_:)),
                                    keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(hideOthers)

        appMenu.addItem(withTitle: "Tout afficher",
                        action: #selector(NSApplication.unhideAllApplications(_:)),
                        keyEquivalent: "")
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
        // Les entrées sont tenues à la main : celle de lecture se désactive pendant une saisie.
        playMenu.autoenablesItems = false
        playItem.submenu = playMenu

        let toggle = NSMenuItem(title: "Lecture ou pause", action: #selector(togglePlayback), keyEquivalent: " ")
        toggle.target = self
        toggle.keyEquivalentModifierMask = []
        playMenu.addItem(toggle)
        playPauseMenu = toggle

        let previous = NSMenuItem(title: "Précédent", action: #selector(previousTrack),
                                  keyEquivalent: Self.leftArrow)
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
        let fullScreen = NSMenuItem(title: "Plein écran",
                                    action: #selector(NSWindow.toggleFullScreen(_:)),
                                    keyEquivalent: "f")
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

/// Notifications système, discrètes et jamais bloquantes : l’autorisation est demandée une fois,
/// un refus n’empêche rien et s’écrit dans le journal, et une notification ne s’installe jamais
/// toute seule (elle ouvre la page qui demande le clic).
final class Notifier: NSObject, UNUserNotificationCenterDelegate {
    static let shared = Notifier()

    /// Page à ouvrir quand on clique une notification : `("#/reglages")`, `("#/bibliotheque")`.
    var onOpen: ((String) -> Void)?

    private var center: UNUserNotificationCenter?
    private var log: ((String) -> Void)?

    func start(log: @escaping (String) -> Void) {
        self.log = log
        // Hors d’un bundle, UNUserNotificationCenter lève une exception : on ne l’appelle pas.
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
            self?.log?("notification refusée par le système : \(error.localizedDescription)")
        }
    }

    /// L’application au premier plan montre la bannière au lieu de l’avaler.
    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let route = response.notification.request.content.userInfo["route"] as? String
        DispatchQueue.main.async { [weak self] in self?.onOpen?(route ?? "#/") }
        completionHandler()
    }
}
