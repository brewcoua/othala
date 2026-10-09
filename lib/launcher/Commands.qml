// The launcher's `>` commands: a calculator, the settings pages and the
// session actions.
//
// `>` alone lists the commands; `>calc ` and `>settings ` list what that
// command offers, filtered by the rest of the line. Each row is a plain
// object the launcher draws and runs:
//
//   icon (the name of a glyph in the shell's icon set) or glyph (the glyph
//   itself), title, subtitle,
//   run (Enter), complete (Enter fills the field with it instead of running),
//   keep (the launcher stays open after run).
//
// Looks (themes, wallpapers, schemes) are the Settings app's, not the
// launcher's; the launcher only opens its pages.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib.services
import qs.lib.settings

Item {
    id: root

    // The launcher's field, `>` included.
    required property string text

    // Every command, defined once. `args`: it takes a line after its name,
    // so the listing completes to `>name ` rather than running it.
    // `rows()` are the rows for the line after the name; a command without
    // `args` has `run` instead, and `keep` leaves the launcher open after it.
    readonly property var registry: [
        {
            "name": "settings",
            "icon": "tune",
            "subtitle": "Open a Settings page",
            "args": true,
            "rows": root.settingsRows
        },
        {
            "name": "calc",
            "icon": "calculate",
            "subtitle": "Calculate with qalc, Enter copies the result",
            "args": true,
            "rows": root.calcRows
        },
        {
            "name": "lock",
            "icon": "lock",
            "subtitle": "Lock the screen",
            "run": () => Session.lock()
        },
        {
            "name": "sleep",
            "icon": "suspend",
            "subtitle": "Lock, then suspend",
            "run": () => Session.suspend()
        },
        {
            "name": "logout",
            "icon": "logout",
            "subtitle": "End the Hyprland session",
            "run": () => Session.logout()
        },
        {
            "name": "reboot",
            "icon": "reboot",
            "subtitle": "Restart the machine",
            "run": () => Session.reboot()
        },
        {
            "name": "shutdown",
            "icon": "power",
            "subtitle": "Power off",
            "run": () => Session.poweroff()
        }
    ]

    readonly property string body: root.text.slice(1)
    readonly property int space: root.body.indexOf(" ")
    // The command typed so far, and what follows it.
    readonly property string name: (root.space < 0 ? root.body : root.body.slice(0, root.space)).toLowerCase()
    readonly property string needle: root.space < 0 ? "" : root.body.slice(root.space + 1).trim().toLowerCase()
    readonly property var entry: root.registry.find(c => c.name === root.name) ?? null
    readonly property bool listing: root.space < 0 || root.entry === null || !root.entry.args

    readonly property var results: root.listing ? root.commandRows() : (root.entry.rows ? root.entry.rows() : [])

    function commandRows(): var {
        return root.registry.filter(c => c.name.startsWith(root.name)).map(c => ({
                    "icon": c.icon,
                    "title": ">" + c.name,
                    "subtitle": c.subtitle,
                    "complete": c.args ? ">" + c.name + " " : undefined,
                    "keep": c.keep === true,
                    "run": c.run
                }));
    }

    // A Settings page as a row; the page's icon is already a glyph.
    function settingsRow(page: var): var {
        return {
            "glyph": page.icon,
            "title": page.title,
            "subtitle": "Settings",
            "run": () => Ui.openSettings(page.id)
        };
    }

    function settingsRows(): var {
        return Pages.search(root.needle).map(root.settingsRow);
    }

    function calcRows(): var {
        if (root.expression === "")
            return [];
        if (!root.qalc)
            return [
                {
                    "icon": "warning",
                    "title": "qalc is not installed",
                    "subtitle": "It comes with libqalculate",
                    "keep": true,
                    "run": () => {}
                }
            ];
        return [
            {
                "icon": "calculate",
                "title": root.answer !== "" ? root.answer : "…",
                "subtitle": root.answer !== "" ? "Enter copies" : root.expression,
                "run": () => Quickshell.execDetached(["wl-copy", root.answer])
            }
        ];
    }

    // The calculator: one qalc at a time, rerun on exit when the expression
    // moved on meanwhile, so fast typing never stacks processes.
    readonly property string expression: !root.listing && root.name === "calc" ? root.body.slice(root.space + 1).trim() : ""
    property string asked: ""
    property string answer: ""

    onExpressionChanged: root.ask()

    function ask(): void {
        if (calc.running || !root.qalc)
            return;
        root.asked = root.expression;
        if (root.asked === "") {
            root.answer = "";
            return;
        }
        calc.exec(["qalc", "-t", root.asked]);
    }

    // A missing binary fails to start without ever reporting an exit, so
    // ask once up front rather than wait on one forever.
    property bool qalc: false

    Process {
        running: true
        command: ["sh", "-c", "command -v qalc"]
        onExited: code => root.qalc = code === 0
    }

    Process {
        id: calc

        stdout: StdioCollector {
            id: output
        }

        onExited: (code, status) => {
            root.answer = code === 0 ? output.text.trim() : "";
            if (root.expression !== root.asked)
                root.ask();
        }
    }
}
