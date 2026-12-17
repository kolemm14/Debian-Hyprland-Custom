import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "./services" as Services

ShellRoot {
PanelWindow {
    id: root
    anchors { top: true }
    implicitWidth: expanded ? panelWidth : (peek ? previewWidth : compactWidth)
    implicitHeight: expanded ? panelHeight : (peek ? previewHeight : compactHeight)
    Behavior on implicitWidth {
        NumberAnimation { duration: 300; easing.type: Easing.OutCubic }
    }
    Behavior on implicitHeight {
        NumberAnimation { duration: 340; easing.type: Easing.OutCubic }
    }
    Behavior on margins.left {
        NumberAnimation { duration: 300; easing.type: Easing.OutCubic }
    }
    margins { left: Math.max(0, (screen.width - implicitWidth) / 2); top: root.topMargin }
    color: "transparent"
    focusable: expanded
    aboveWindows: true

    property bool peek: false
    property bool expanded: false
    property int page: 0
    property string clockText: "--:--"
    property string track: "Aucun média"
    property string artist: "Lance une lecture compatible MPRIS"
    property string playback: "⏵"
    property string timerText: "25:00"
    property int timerSeconds: 1500
    property bool timerRunning: false
    property string systemText: "CPU · RAM"
    property var tasks: []
    property bool storageInitializationStarted: false
    property string storageError: ""
    property int compactWidth: 327
    property int compactHeight: 36
    property int previewWidth: 447
    property int previewHeight: 207
    property int panelWidth: 526
    property int panelHeight: 417
    property int hoverDelay: 180
    property int detailDelay: 550
    property int topMargin: 0
    property bool hoverPreviewEnabled: true
    property string shape: "notch"
    property int previousPage: 0
    readonly property string configDirectory: (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/hyprscape"
    readonly property var pages: ["Média", "Focus", "Système", "Tâches"]

    function run(command) {
        if (commandProc.running)
            return
        commandProc.command = command
        commandProc.running = true
    }
    function refreshMedia() { run(["sh", "-c", "playerctl metadata --format '{{title}}|{{artist}}' 2>/dev/null; playerctl status 2>/dev/null"]); }
    function controlMedia(action) { run(["playerctl", action]); }
    function launchApp(command) {
        dockProc.command = ["sh", "-lc", command + " >/dev/null 2>&1 &"]
        dockProc.running = true
    }
    function initializeStorage() {
        if (storageInitializationStarted)
            return
        storageInitializationStarted = true
        Services.StorageService.request("tasks.import_legacy", {})
    }
    function reloadTasks() { Services.StorageService.request("tasks.list", {}); }
    function addTask(text) {
        const value = text.trim()
        if (!value)
            return
        Services.StorageService.request("tasks.create", { text: value.slice(0, 240) })
    }
    function toggleTask(task) {
        Services.StorageService.request("tasks.set_completed", { id: String(task.id), done: !Boolean(task.done) })
    }
    function deleteTask(id) {
        Services.StorageService.request("tasks.delete", { id: String(id) })
    }
    function selectPage(index) {
        if (index === page)
            return
        previousPage = page
        page = index
    }
    function formatTimer() {
        const m = Math.floor(timerSeconds / 60).toString().padStart(2, "0")
        const s = (timerSeconds % 60).toString().padStart(2, "0")
        timerText = m + ":" + s
    }
    function clamp(value, minimum, maximum, fallback) {
        const number = Number(value)
        return Number.isFinite(number) ? Math.max(minimum, Math.min(maximum, Math.round(number))) : fallback
    }
    function loadConfig() {
        try {
            const value = JSON.parse(configFile.text())
            compactWidth = clamp(value.width, 260, 480, 327)
            compactHeight = clamp(value.height, 28, 64, 36)
            previewWidth = clamp(value.hover_width, 360, 700, 447)
            previewHeight = clamp(value.hover_height, 140, 360, 207)
            panelWidth = clamp(value.panel_width, 420, 900, 526)
            panelHeight = clamp(value.panel_max_height, 300, 900, 417)
            hoverDelay = clamp(value.hover_delay_ms, 0, 1500, 180)
            detailDelay = clamp(value.hover_detail_delay_ms, 0, 3000, 550)
            topMargin = clamp(value.top_margin, 0, 300, 0)
            hoverPreviewEnabled = value.hover_peek !== false
            shape = value.shape === "pill" ? "pill" : "notch"
            peekDelay.interval = hoverDelay
            closeDelay.interval = detailDelay
        } catch (error) {
            console.warn("Configuration HyprScape invalide; valeurs par défaut utilisées:", error)
        }
    }

    FileView {
        id: configFile
        path: ""
        blockLoading: true
        onLoaded: root.loadConfig()
        onLoadFailed: configFile.setText(JSON.stringify({
            width: 327, height: 36, hover_width: 447, hover_height: 207,
            hover_delay_ms: 180, hover_detail_delay_ms: 550,
            panel_width: 526, panel_max_height: 417
        }, null, 2) + "\n")
    }
    FileView {
        id: tasksFile
        path: ""
        blockLoading: true
        onLoaded: root.initializeStorage()
        onSaved: root.initializeStorage()
        onLoadFailed: tasksFile.setText(JSON.stringify([
            { id: 1, text: "Bienvenue sur HyprScape", done: true },
            { id: 2, text: "Tester le lecteur audio", done: false },
            { id: 3, text: "Lancer une session Focus", done: false }
        ], null, 2) + "\n")
    }
    Process {
        id: configDirectoryProc
        command: ["mkdir", "-p", root.configDirectory]
        running: true
        onExited: (code, status) => {
            if (code !== 0) {
                console.warn("Impossible de préparer le dossier de configuration HyprScape")
                return
            }
            configFile.path = root.configDirectory + "/config.json"
            tasksFile.path = root.configDirectory + "/tasks.json"
        }
    }
    Connections {
        target: Services.StorageService
        function onResponseReceived(requestId, method, ok, result, error) {
            if (!ok) {
                root.storageError = error ? error.message : "Erreur de stockage inconnue"
                console.warn("Échec du stockage HyprScape:", method, root.storageError)
                return
            }
            root.storageError = ""
            if (method === "tasks.list")
                root.tasks = result
            else if (method === "tasks.import_legacy" || method === "tasks.create" ||
                     method === "tasks.set_completed" || method === "tasks.delete")
                root.reloadTasks()
        }
    }

    Process {
        id: commandProc
        stdout: StdioCollector { id: commandOutput }
        onExited: (code, status) => {
            const lines = commandOutput.text.trim().split("\n")
            if (lines.length >= 2) {
                const parts = lines[0].split("|")
                root.track = parts[0] || "Lecture en cours"
                root.artist = parts.slice(1).join("|") || "Artiste inconnu"
                root.playback = lines[1].trim() === "Playing" ? "⏸" : "⏵"
            } else if (lines.length === 1 && lines[0].includes("|")) {
                const parts = lines[0].split("|")
                root.track = parts[0] || "Lecture en cours"
                root.artist = parts.slice(1).join("|") || "Artiste inconnu"
            } else {
                root.track = "Aucun média"
                root.artist = "Lance une lecture compatible MPRIS"
                root.playback = "⏵"
            }
        }
    }
    Process { id: dockProc }

    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.clockText = Qt.formatTime(new Date(), "hh:mm") }
    Timer { interval: 2500; running: true; repeat: true; onTriggered: root.refreshMedia() }
    Timer {
        interval: 1000; running: root.timerRunning; repeat: true
        onTriggered: {
            if (root.timerSeconds > 0) root.timerSeconds--
            else root.timerRunning = false
            root.formatTimer()
        }
    }
    Timer { id: peekDelay; interval: root.hoverDelay; onTriggered: root.peek = true }
    Timer { id: closeDelay; interval: root.detailDelay; onTriggered: { if (!root.expanded) root.peek = false } }

    Rectangle {
        anchors.fill: parent
        radius: root.expanded ? 24 : (root.shape === "pill" ? 18 : (root.peek ? 22 : 18))
        gradient: Gradient {
            GradientStop { position: 0.0; color: root.expanded ? "#f2191b20" : "#f20b0c0f" }
            GradientStop { position: 1.0; color: root.expanded ? "#f20f1014" : "#ed090a0d" }
        }
        border.color: root.expanded ? "#35ffffff" : "#24ffffff"
        border.width: 1
        clip: true
        Behavior on radius { NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }
        Behavior on border.color { ColorAnimation { duration: 220 } }

        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            onEntered: { closeDelay.stop(); if (root.hoverPreviewEnabled) peekDelay.start() }
            onClicked: { root.expanded = !root.expanded; root.peek = false }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: root.expanded ? 18 : 8
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 20
                spacing: 8
                Text { text: "◉"; color: "#f4f4f5"; font.pixelSize: 15 }
                Text {
                    Layout.fillWidth: true
                    text: root.peek || root.expanded ? root.track : "HyprScape"
                    color: "#f4f4f5"; font.pixelSize: 13; font.bold: true; elide: Text.ElideRight
                }
                Row {
                    visible: !root.peek && !root.expanded && root.playback === "⏸"
                    spacing: 2
                    Repeater {
                        model: 13
                        delegate: Rectangle {
                            id: waveBar
                            required property int index
                            property real baseHeight: 4 + ((index * 7 + 3) % 10)
                            width: 2
                            height: baseHeight
                            radius: 1
                            color: "#dedfe5"
                            anchors.verticalCenter: parent.verticalCenter
                            SequentialAnimation {
                                running: root.playback === "⏸"
                                loops: Animation.Infinite
                                NumberAnimation { target: waveBar; property: "height"; to: Math.max(3, waveBar.baseHeight * 0.38); duration: 240 + (waveBar.index % 4) * 55; easing.type: Easing.InOutSine }
                                NumberAnimation { target: waveBar; property: "height"; to: waveBar.baseHeight; duration: 260 + (waveBar.index % 3) * 70; easing.type: Easing.InOutSine }
                            }
                        }
                    }
                }
                Text { text: root.peek || root.expanded ? root.clockText : ""; color: "#c7c8ce"; font.pixelSize: 12; font.family: "monospace" }
                ToolButton {
                    visible: root.expanded
                    text: "⌄"
                    onClicked: { root.expanded = false; root.peek = false }
                    background: Rectangle { radius: 12; color: parent.hovered ? "#20ffffff" : "transparent"; Behavior on color { ColorAnimation { duration: 140 } } }
                }
            }

            RowLayout {
                visible: root.peek && !root.expanded
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 12
                Rectangle {
                    Layout.preferredWidth: 58; Layout.preferredHeight: 58; radius: 14
                    gradient: Gradient {
                        GradientStop { position: 0; color: "#383a42" }
                        GradientStop { position: 1; color: "#202127" }
                    }
                    Text { anchors.centerIn: parent; text: "♫"; color: "#e4e4e7"; font.pixelSize: 24 }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { Layout.fillWidth: true; text: root.track; color: "#fafafa"; font.pixelSize: 14; font.bold: true; elide: Text.ElideRight }
                    Text { Layout.fillWidth: true; text: root.artist; color: "#a1a1aa"; font.pixelSize: 11; elide: Text.ElideRight }
                    RowLayout {
                        Layout.fillWidth: true
                        Item { Layout.fillWidth: true }
                        ToolButton { text: "|◀"; onClicked: root.controlMedia("previous") }
                        ToolButton { text: root.playback; onClicked: root.controlMedia("play-pause") }
                        ToolButton { text: "▶|"; onClicked: root.controlMedia("next") }
                        Item { Layout.fillWidth: true }
                    }
                }
            }

            ColumnLayout {
                visible: root.expanded
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Repeater {
                        model: root.pages
                        delegate: Button {
                            required property int index
                            required property string modelData
                            text: modelData
                            highlighted: root.page === index
                            onClicked: root.selectPage(index)
                            background: Rectangle {
                                radius: 12
                                color: root.page === index ? "#36ffffff" : (parent.hovered ? "#18ffffff" : "#111215")
                                border.color: root.page === index ? "#1fffffff" : "#10ffffff"
                                Behavior on color { ColorAnimation { duration: 160 } }
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 18; color: "#17181d"
                    border.color: "#14ffffff"
                    border.width: 1
                    Behavior on color { ColorAnimation { duration: 180 } }
                    StackLayout {
                        id: pageStack
                        anchors.fill: parent; anchors.margins: 18; currentIndex: root.page
                        onCurrentIndexChanged: pageTransition.restart()
                        SequentialAnimation {
                            id: pageTransition
                            NumberAnimation { target: pageStack; property: "opacity"; to: 0.18; duration: 90; easing.type: Easing.OutCubic }
                            NumberAnimation { target: pageStack; property: "opacity"; to: 1; duration: 180; easing.type: Easing.OutCubic }
                        }
                        ColumnLayout {
                            spacing: 10
                            Text { text: root.track; color: "#fafafa"; font.pixelSize: 18; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true }
                            Text { text: root.artist; color: "#a1a1aa"; font.pixelSize: 12 }
                            Item { Layout.fillHeight: true }
                            RowLayout {
                                Layout.alignment: Qt.AlignHCenter
                                ToolButton { text: "|◀"; onClicked: root.controlMedia("previous") }
                                ToolButton { text: root.playback; onClicked: root.controlMedia("play-pause") }
                                ToolButton { text: "▶|"; onClicked: root.controlMedia("next") }
                            }
                        }
                        ColumnLayout {
                            Text { text: "Concentration"; color: "#a1a1aa"; font.pixelSize: 12 }
                            Text { text: root.timerText; color: "#fafafa"; font.pixelSize: 42; font.family: "monospace"; Layout.alignment: Qt.AlignHCenter }
                            RowLayout {
                                Layout.alignment: Qt.AlignHCenter
                                Button { text: root.timerRunning ? "Pause" : "Démarrer"; onClicked: root.timerRunning = !root.timerRunning }
                                Button { text: "Réinitialiser"; onClicked: { root.timerRunning = false; root.timerSeconds = 1500; root.formatTimer() } }
                            }
                        }
                        ColumnLayout {
                            Text { text: "État du système"; color: "#a1a1aa"; font.pixelSize: 12 }
                            Text { text: root.clockText; color: "#fafafa"; font.pixelSize: 40; font.family: "monospace" }
                            Text { text: "Hyprland · Quickshell"; color: "#a1a1aa"; font.pixelSize: 13 }
                        }
                        ColumnLayout {
                            spacing: 10
                            Text { text: "Tâches"; color: "#fafafa"; font.pixelSize: 18; font.bold: true }
                            RowLayout {
                                Layout.fillWidth: true
                                TextField {
                                    id: taskInput
                                    Layout.fillWidth: true
                                    placeholderText: "Ajouter une tâche…"
                                    onAccepted: { root.addTask(text); clear() }
                                }
                                Button { text: "Ajouter"; onClicked: { root.addTask(taskInput.text); taskInput.clear() } }
                            }
                            ListView {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                spacing: 4
                                model: root.tasks
                                delegate: Rectangle {
                                    required property var modelData
                                    width: ListView.view.width
                                    height: 42
                                    radius: 10
                                    color: "#22242a"
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 8
                                        anchors.rightMargin: 4
                                        CheckBox {
                                            checked: modelData.done
                                            onClicked: root.toggleTask(modelData)
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.text
                                            color: modelData.done ? "#858792" : "#f4f4f5"
                                            font.strikeout: modelData.done
                                            elide: Text.ElideRight
                                        }
                                        ToolButton { text: "×"; onClicked: root.deleteTask(modelData.id) }
                                    }
                                }
                                Text {
                                    anchors.centerIn: parent
                                    visible: root.tasks.length === 0
                                    text: root.storageError || "Aucune tâche pour le moment"
                                    color: "#858792"
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

PanelWindow {
    id: dock
    anchors { bottom: true }
    implicitWidth: 486
    implicitHeight: 78
    margins { bottom: 14; left: Math.max(0, (screen.width - implicitWidth) / 2) }
    color: "transparent"
    aboveWindows: true

    Rectangle {
        anchors.fill: parent
        anchors.margins: 4
        radius: 24
        color: "#d916171b"
        border.color: "#36ffffff"
        border.width: 1

        Row {
            anchors.centerIn: parent
            spacing: 8

            Repeater {
                model: [
                    { icon: "▦", name: "Applications", command: "wofi --show drun || rofi -show drun" },
                    { icon: "📁", name: "Fichiers", command: "thunar || nautilus || dolphin" },
                    { icon: "🌐", name: "Navigateur", command: "xdg-open https://" },
                    { icon: "⌨", name: "Terminal", command: "kitty || foot || alacritty || xterm" },
                    { icon: "◉", name: "HyprScape", command: "" }
                ]
                delegate: Item {
                    required property var modelData
                    width: 56
                    height: 62
                    Column {
                        anchors.centerIn: parent
                        spacing: 2
                        Rectangle {
                            width: 46
                            height: 46
                            radius: 14
                            color: mouse.containsMouse ? "#35363d" : "#25262b"
                            border.color: "#22ffffff"
                            Text {
                                anchors.centerIn: parent
                                text: modelData.icon
                                color: "#f4f4f5"
                                font.pixelSize: 25
                            }
                            Behavior on scale { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
                            scale: mouse.containsMouse ? 1.13 : 1
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 4
                            height: 4
                            radius: 2
                            color: "#e4e4e7"
                            visible: modelData.name === "HyprScape"
                        }
                    }
                    MouseArea {
                        id: mouse
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: {
                            if (modelData.name === "HyprScape") root.expanded = !root.expanded
                            else root.launchApp(modelData.command)
                        }
                        ToolTip.visible: containsMouse
                        ToolTip.text: modelData.name
                        ToolTip.delay: 450
                    }
                }
            }
        }
    }
}
}
