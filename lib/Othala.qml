pragma Singleton

// The shell's side of the contract with the othala binary: where it keeps
// state, where the binary is, and the one queue every CLI run goes through.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/othala"
    readonly property string configDir: (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/othala"

    // OTHALA_BIN is set by the profile's start step. The fallback is by
    // path, not by name: a session started by greetd and uwsm never reads
    // .zshenv, so ~/.local/bin is not on the PATH qs inherits, and a bare
    // "othala" would fail to start without a word.
    readonly property string bin: Quickshell.env("OTHALA_BIN") || (Quickshell.env("HOME") + "/.local/bin/othala")

    // One request at a time. A click that lands mid-apply replaces whatever
    // was queued instead of interrupting the run: an apply is half a dozen
    // emitters and a reload hook each, and killing it halfway leaves the
    // fragments disagreeing with theme.json. A request is a list of
    // commands; `rest` is what remains of the running one, dropped when a
    // command fails. `queued` is { steps, done }.
    property var queued: null
    property var rest: []
    property var done: null
    readonly property bool busy: proc.running || root.queued !== null

    // The last failure, cleared by the next success.
    property string error: ""

    function request(args: var, done: var): void {
        root.run([args], done);
    }

    // `done(error)` is called when the request ends, with "" on success.
    // A request replaced while queued never calls it.
    function run(steps: var, done: var): void {
        if (proc.running) {
            root.queued = {
                "steps": steps,
                "done": done
            };
            return;
        }
        root.queued = null;
        root.start(steps, done);
    }

    function start(steps: var, done: var): void {
        root.rest = steps.slice(1);
        root.done = done ?? null;
        proc.exec([root.bin].concat(steps[0]));
    }

    // The CLI logs to stderr with info:/warn:/error: prefixes; the last
    // error: line is the one that stopped it.
    function reason(text: string): string {
        const lines = text.trim().split("\n");
        for (let i = lines.length - 1; i >= 0; i--) {
            if (lines[i].startsWith("error: "))
                return lines[i].slice(7);
        }
        return "";
    }

    Process {
        id: proc

        stderr: StdioCollector {
            id: errors
        }

        // Process ends both streams before it reports the exit, so this text
        // is complete by the time onExited runs.
        onExited: (code, status) => {
            if (code === 0) {
                root.error = "";
            } else {
                root.error = root.reason(errors.text) || ("othala exited " + code);
                console.warn("othala: " + proc.command.join(" ") + ": " + root.error);
            }

            if (code === 0 && root.rest.length > 0) {
                root.start(root.rest, root.done);
                return;
            }
            const done = root.done;
            root.done = null;
            if (done !== null)
                done(root.error);
            const next = root.queued;
            root.queued = null;
            if (next !== null)
                root.start(next.steps, next.done);
        }
    }
}
