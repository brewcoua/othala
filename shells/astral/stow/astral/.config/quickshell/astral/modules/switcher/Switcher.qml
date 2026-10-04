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
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    readonly property var tabs: [
        {
            "label": "Looks",
            "icon": Icons.palette
        },
        {
            "label": "Wallpapers",
            "icon": Icons.wallpaper
        },
        {
            "label": "Schemes",
            "icon": Icons.colours
        },
        {
            "label": "Tweaks",
            "icon": Icons.tune
        }
    ]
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
        if (root.visible) {
            const asked = root.tabs.findIndex(t => t.label.toLowerCase() === Ui.page);
            if (asked >= 0)
                root.tab = asked;
            keys.forceActiveFocus();
        } else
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
        color: Look.fade(Look.c.base, 0.35)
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
        radius: Look.rounding.large

        // Swallow clicks so the dismissing MouseArea below does not see them.
        MouseArea {
            anchors.fill: parent
        }

        RowLayout {
            id: header

            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Look.padding.large
            spacing: Look.spacing.normal

            StyledText {
                text: Look.lookName
                font.pixelSize: Look.fontSizes.large
                font.weight: Font.Medium
            }

            // Says out loud that what is on screen is not what is applied.
            Rectangle {
                visible: Look.preview !== null
                implicitWidth: previewLabel.implicitWidth + 2 * Look.padding.normal
                implicitHeight: previewLabel.implicitHeight + Look.padding.small
                radius: Look.rounding.full
                color: Look.fade(Look.c.accent, 0.2)

                StyledText {
                    id: previewLabel

                    anchors.centerIn: parent
                    text: "preview"
                    color: Look.c.accent
                    font.pixelSize: Look.fontSizes.small
                }
            }

            Item {
                Layout.fillWidth: true
            }

            IconButton {
                icon: Icons.refresh
                enabled: !Looks.busy
                onClicked: Looks.refresh()
            }

            IconButton {
                icon: Icons.close
                onClicked: Ui.closeAll()
            }
        }

        Item {
            id: tabs

            anchors.top: header.bottom
            anchors.topMargin: Look.spacing.small
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: Look.padding.large
            anchors.rightMargin: Look.padding.large
            height: Look.iconSize + 2 * Look.padding.normal + indicator.height

            Row {
                id: tabRow

                anchors.horizontalCenter: parent.horizontalCenter
                spacing: Look.spacing.small

                Repeater {
                    id: tabItems

                    model: root.tabs

                    delegate: Item {
                        id: tab

                        required property int index
                        required property var modelData

                        readonly property bool current: root.tab === tab.index
                        readonly property color tint: tab.current ? Look.c.primary : Look.c.on_surface_dim

                        width: tabContent.implicitWidth + 2 * Look.padding.larger
                        height: Look.iconSize + 2 * Look.padding.normal

                        Row {
                            id: tabContent

                            anchors.centerIn: parent
                            spacing: Look.spacing.small

                            Glyph {
                                anchors.verticalCenter: parent.verticalCenter
                                text: tab.modelData.icon
                                fill: tab.current ? 1 : 0
                                color: tab.tint
                            }

                            StyledText {
                                anchors.verticalCenter: parent.verticalCenter
                                text: tab.modelData.label
                                color: tab.tint
                            }
                        }

                        StateLayer {
                            radius: Look.rounding.normal
                            onClicked: root.tab = tab.index
                        }
                    }
                }
            }

            Rectangle {
                id: indicator

                readonly property Item current: tabItems.itemAt(root.tab)

                y: tabRow.height
                x: tabRow.x + (indicator.current ? indicator.current.x + Look.padding.larger : 0)
                width: indicator.current ? indicator.current.width - 2 * Look.padding.larger : 0
                height: Math.max(2, Math.round(Look.padding.small * 0.6))
                radius: Look.rounding.full
                color: Look.c.primary

                Behavior on x {
                    Anim {
                        curve: "emphasized"
                    }
                }

                Behavior on width {
                    Anim {
                        curve: "emphasized"
                    }
                }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: indicator.bottom
                height: 1
                color: Look.layer(3)
            }
        }

        Item {
            id: content

            anchors.top: tabs.bottom
            anchors.topMargin: Look.spacing.normal
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer.top
            anchors.leftMargin: Look.padding.large
            anchors.rightMargin: Look.padding.large
            anchors.bottomMargin: Look.spacing.small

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

        RowLayout {
            id: footer

            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Look.padding.large
            spacing: Look.spacing.small

            Glyph {
                visible: Looks.error !== "" || Looks.busy
                text: Looks.error !== "" ? Icons.warning : Icons.refresh
                color: Looks.error !== "" ? Look.c.error : Look.c.on_surface_dim
                font.pixelSize: Look.fontSizes.larger
            }

            StyledText {
                Layout.fillWidth: true

                text: {
                    if (Looks.error !== "")
                        return Looks.error;
                    if (Looks.busy)
                        return "applying…";
                    return Look.ready ? Look.variant + " · " + Look.d.scheme : "no look applied";
                }

                color: Looks.error !== "" ? Look.c.error : Look.c.on_surface_dim
                font.pixelSize: Look.fontSizes.small
            }
        }
    }
}
