// One colour scheme: select it, copy it, and for your own, edit or delete it.
// Shipped schemes are read-only; the way to change one is to copy it.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    required property var scheme

    property bool active: false
    property bool copying: false
    property bool editing: false

    spacing: Style.spacing.small

    ListItem {
        Layout.fillWidth: true
        icon: root.active ? Icons.check : Icons.colours
        title: root.scheme.scheme
        subtitle: root.scheme.user ? "Yours" : ""
        active: root.active
        onClicked: Appearance.set("scheme", root.scheme.scheme)

        Swatches {
            anchors.verticalCenter: parent.verticalCenter
            colors: root.scheme.colors
        }

        IconButton {
            icon: Icons.copy
            onClicked: root.copying = !root.copying
        }

        IconButton {
            visible: root.scheme.user
            icon: Icons.tune
            fill: root.editing ? 1 : 0
            onClicked: root.editing = !root.editing
        }

        IconButton {
            visible: root.scheme.user
            enabled: !root.active
            icon: Icons.forget
            onClicked: Appearance.removeScheme(root.scheme.scheme)
        }
    }

    NamePrompt {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: root.copying
        verb: "Copy"
        placeholder: "name of the copy"
        taken: Appearance.schemes.map(s => s.scheme)
        onSubmitted: name => {
            Appearance.copyScheme(root.scheme.scheme, name);
            root.copying = false;
        }
        onCancelled: root.copying = false
    }

    Loader {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        active: root.editing && root.scheme.user

        sourceComponent: SchemeEditor {
            scheme: root.scheme
        }
    }
}
