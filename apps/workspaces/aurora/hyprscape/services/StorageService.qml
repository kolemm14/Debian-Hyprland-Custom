pragma Singleton

import Quickshell
import Quickshell.Io
import QtQuick

Singleton {
    id: root

    property int nextRequestId: 1
    property bool connected: false
    property var pending: ({})
    property var outgoing: []

    signal responseReceived(int requestId, string method, bool ok, var result, var error)

    function request(method, params) {
        const requestId = nextRequestId++
        const nextPending = Object.assign({}, pending)
        nextPending[requestId] = method
        pending = nextPending
        outgoing = outgoing.concat([({ id: requestId, method: method, params: params || ({}) })])
        flushOutgoing()
        return requestId
    }

    function flushOutgoing() {
        if (!databaseProcess.running || databaseProcess.processId === null)
            return
        const queued = outgoing
        outgoing = []
        for (const request of queued)
            databaseProcess.write(JSON.stringify(request) + "\n")
    }

    function receiveLine(line) {
        let response
        try {
            response = JSON.parse(line)
        } catch (error) {
            console.error("HyprScape storage returned invalid JSON")
            return
        }
        if (!response || !Number.isInteger(response.id)) {
            console.error("HyprScape storage returned a response without a request id")
            return
        }
        const requestId = response.id
        const method = pending[requestId]
        if (method === undefined)
            return
        const nextPending = Object.assign({}, pending)
        delete nextPending[requestId]
        pending = nextPending
        responseReceived(requestId, method, Boolean(response.ok), response.result,
                         response.ok ? null : response.error)
    }

    function processExited(exitCode) {
        connected = false
        const waiting = pending
        pending = ({})
        outgoing = []
        for (const requestId of Object.keys(waiting))
            responseReceived(Number(requestId), waiting[requestId], false, null,
                             ({ type: "ServiceUnavailable", message: `Storage service exited (${exitCode})` }))
    }

    Process {
        id: databaseProcess
        command: ["python3", Quickshell.shellDir + "/database/storage_service.py"]
        stdinEnabled: true
        running: true
        stdout: SplitParser {
            onRead: data => root.receiveLine(data)
        }
        stderr: SplitParser {
            onRead: data => console.error("HyprScape storage:", data.trim())
        }
        onStarted: {
            root.connected = true
            root.flushOutgoing()
        }
        onExited: (exitCode, exitStatus) => root.processExited(exitCode)
    }
}
