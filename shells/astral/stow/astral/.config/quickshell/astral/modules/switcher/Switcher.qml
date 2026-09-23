// The look switcher: the feature the rest of othala exists to serve.
//
// Four tabs over one catalogue — looks, wallpapers, schemes and the machine's
// own tweaks. Hovering previews by assigning a resolved entry to
// Look.preview, which repaints every surface in this process and writes
// nothing; clicking spawns the CLI, which writes look.json, renders the
// fragments and fires the reload hooks, so Hyprland, foot, tmux and Neovim
// follow within the same breath. Esc drops the preview and closes.
//
// The shell resolves nothing itself (SPECS.md §4.3): services/Looks.qml reads
// what `othala look index` already worked out. The layershell namespace
// `astral-switcher` is what the blur rule in generated/hypr-shell.lua matches.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    readonly property var tabs: ["Looks", "Wallpapers", "Schemes", "Tweaks"]
    property int tab: 0

    visible: Ui.switcher

    WlrLayershell.namespace: "astral-switcher"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: root.visible ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    onVisibleChanged: {
        if (root.visible)
            keys.forceActiveFocus();
        else
            Look.preview = null;
    }

    function move(delta: int): void {
        root.tab = (root.tab + delta + root.tabs.length) % root.tabs.length;
    }

    MouseArea {
        anchors.fill: parent
        onClicked: Ui.closeAll()
    }

    Rectangle {
        anchors.fill: parent
        color: Look.fade(Look.c.base, 0.45)
    }

    Item {
        id: keys

        anchors.fill: parent
        focus: true

        Keys.onEscapePressed: Ui.closeAll()
        Keys.onLeftPressed: root.move(-1)
        Keys.onRightPressed: root.move(1)
        Keys.onTabPressed: root.move(1)
        Keys.onBacktabPressed: root.move(-1)

        // 1-4 jump straight to a tab, which is faster than arrowing to it
        // and is the only shortcut worth learning here.
        Keys.onPressed: event => {
            const index = event.key - Qt.Key_1;
            if (index >= 0 && index < root.tabs.length) {
                root.tab = index;
                event.accepted = true;
            }
        }
    }

    Rectangle {
        id: card

        anchors.centerIn: parent

        width: Math.min(Math.round(parent.width * 0.82), 1180)
        height: Math.min(Math.round(parent.height * 0.82), 820)

        color: Look.fade(Look.c.surface, Look.alpha)
        radius: Look.radius
        border.width: Look.border
        border.color: Look.c.border

        // Swallow clicks so the dismissing MouseArea below does not see them.
        MouseArea {
            anchors.fill: parent
        }

        Item {
            id: header

            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Look.pad
            height: Math.round(Look.fontSize * 2.6)

            Glyph {
                id: mark

                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: Icons.palette
                color: Look.c.primary
            }

            StyledText {
                id: title

                anchors.left: mark.right
                anchors.leftMargin: Look.pad
                anchors.verticalCenter: parent.verticalCenter
                text: Look.lookName
                color: Look.c.on_surface
                font.pixelSize: Math.round(Look.fontSize * 1.3)
            }

            // Says out loud that what is on screen is not what is applied.
            StyledText {
                anchors.left: title.right
                anchors.leftMargin: Look.pad
                anchors.right: actions.left
                anchors.rightMargin: Look.pad
                anchors.verticalCenter: parent.verticalCenter
                visible: Look.preview !== null
                text: "preview"
                color: Look.c.accent
            }

            Row {
                id: actions

                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Math.round(Look.pad / 2)

                Chip {
                    anchors.verticalCenter: parent.verticalCenter
                    glyph: Icons.refresh
                    enabled: !Looks.busy
                    onClicked: Looks.refresh()
                }

                Chip {
                    anchors.verticalCenter: parent.verticalCenter
                    glyph: Icons.close
                    onClicked: Ui.closeAll()
                }
            }
        }

        Row {
            id: tabs

            anchors.top: header.bottom
            anchors.topMargin: Look.pad
            anchors.left: parent.left
            anchors.leftMargin: Look.pad
            spacing: Math.round(Look.pad / 2)

            Repeater {
                model: root.tabs

                delegate: Chip {
                    id: pick

                    required property int index
                    required property string modelData

                    text: pick.modelData
                    selected: root.tab === pick.index

                    onClicked: root.tab = pick.index
                }
            }
        }

        Item {
            id: content

            anchors.top: tabs.bottom
            anchors.topMargin: Look.pad
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer.top
            anchors.leftMargin: Look.pad
            anchors.rightMargin: Look.pad
            anchors.bottomMargin: Look.pad

            // All four are instantiated: they cost a scroll position apiece
            // and buy an instant tab change over a catalogue that is already
            // in memory.
            LooksPane {
                anchors.fill: parent
                visible: root.tab === 0
            }

            WallpapersPane {
                anchors.fill: parent
                visible: root.tab === 1
            }

            SchemesPane {
                anchors.fill: parent
                visible: root.tab === 2
            }

            TweaksPane {
                anchors.fill: parent
                visible: root.tab === 3
            }
        }

        Item {
            id: footer

            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Look.pad
            height: Math.round(Look.fontSize * 1.8)

            StyledText {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter

                text: {
                    if (Looks.error !== "")
                        return Looks.error;
                    if (Looks.busy)
                        return "applying…";
                    return Look.ready ? Look.variant + " · " + Look.d.scheme : "no look applied";
                }

                color: Looks.error !== "" ? Look.c.error : Look.c.on_surface_dim
            }
        }
    }
}
