// Asks for a name: a preset's or a scheme's. The CLI takes
// `^[a-z0-9][a-z0-9_-]{0,63}$` and nothing else, so anything else is refused
// here with the reason instead of by a failed run. A name in `taken` is
// replaced (a preset) or refused (a scheme), per `replaces`.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    property string verb: "Save"
    property string placeholder: "name"
    property var taken: []
    property bool replaces: false

    signal submitted(string name)
    signal cancelled

    readonly property string name: field.text.trim()
    readonly property bool valid: /^[a-z0-9][a-z0-9_-]{0,63}$/.test(root.name)
    readonly property bool clash: root.taken.includes(root.name)
    readonly property bool ok: root.valid && (root.replaces || !root.clash)

    function submit(): void {
        if (root.ok)
            root.submitted(root.name);
    }

    spacing: Style.spacing.small

    Component.onCompleted: field.forceActiveFocus()

    RowLayout {
        Layout.fillWidth: true
        spacing: Style.spacing.small

        TextField {
            id: field

            Layout.fillWidth: true
            monospace: true
            placeholder: root.placeholder
            onAccepted: root.submit()
        }

        Chip {
            text: root.clash && root.replaces ? "Replace" : root.verb
            selected: root.ok
            enabled: root.ok
            onClicked: root.submit()
        }

        IconButton {
            icon: Icons.close
            onClicked: root.cancelled()
        }
    }

    StyledText {
        Layout.leftMargin: Style.padding.normal
        visible: root.name !== "" && !root.ok
        text: root.valid ? "Already exists" : "Lowercase letters, digits, - and _ only"
        font.pixelSize: Style.fontSizes.small
        color: Theme.c.warning
    }
}
