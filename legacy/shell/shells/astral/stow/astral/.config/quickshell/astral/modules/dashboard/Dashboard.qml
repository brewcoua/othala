// The dashboard: tabs for an overview, media, performance, workspaces and
// the weather. Hangs from the frame's top edge (Drawers.qml); the clock, or
// hovering that edge, opens it. Toggles and settings live in the control
// centre (modules/utilities), not here.
//
// The panel is as wide as the tab bar, or the tab shown when that is wider,
// and the tab fills it; the height follows the tab and animates between them. A
// tab is loaded only while it is shown, and what it polls (SysStats, Cava,
// Lyrics) runs only then. The wheel over the tabs, or Tab and Shift+Tab,
// change tab.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: root

    property bool shown: false
    property int tab: 0

    readonly property var tabs: [
        {
            "name": "Dashboard",
            "icon": Icons.dashboard
        },
        {
            "name": "Media",
            "icon": Icons.media
        },
        {
            "name": "Performance",
            "icon": Icons.monitoring
        },
        {
            "name": "Workspaces",
            "icon": Icons.workspaces
        },
        {
            "name": "Weather",
            "icon": Icons.weather(Weather.current?.code ?? 2, Weather.current?.day ?? true)
        }
    ]

    function step(by: int): void {
        root.tab = (root.tab + by + root.tabs.length) % root.tabs.length;
    }

    implicitWidth: Math.max(tabBar.implicitWidth, page.implicitWidth) + 2 * Style.padding.large
    implicitHeight: tabBar.implicitHeight + Style.spacing.normal + page.implicitHeight + 2 * Style.padding.large

    Behavior on implicitWidth {
        Anim {}
    }

    Behavior on implicitHeight {
        Anim {}
    }

    Keys.onEscapePressed: Ui.closeAll()
    Keys.onTabPressed: root.step(1)
    Keys.onBacktabPressed: root.step(-1)

    Binding {
        target: SysStats
        property: "active"
        value: root.shown && (root.tab === 0 || root.tab === 2)
    }

    Binding {
        target: Cava
        property: "active"
        // The overview's cat keeps time with the music too.
        value: root.shown && root.tab <= 1 && Players.playing
    }

    Binding {
        target: Lyrics
        property: "active"
        value: root.shown && root.tab === 1
    }

    Timer {
        interval: 500
        running: root.shown && Players.playing && root.tab <= 1
        repeat: true
        onTriggered: Players.tick()
    }

    Item {
        id: tabBar

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Style.padding.large
        implicitWidth: tabRow.implicitWidth
        implicitHeight: tabRow.implicitHeight + indicator.height

        WheelHandler {
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: event => root.step(event.angleDelta.y > 0 ? -1 : 1)
        }

        RowLayout {
            id: tabRow

            anchors.left: parent.left
            anchors.right: parent.right
            spacing: 0

            Repeater {
                id: tabItems

                model: root.tabs

                Item {
                    id: tabItem

                    required property var modelData
                    required property int index

                    readonly property bool current: root.tab === tabItem.index

                    Layout.fillWidth: true
                    // One width for all, wide enough for the longest name.
                    implicitWidth: Math.round(Theme.fontSize * 11)
                    implicitHeight: tabLabel.implicitHeight + 2 * Style.padding.normal

                    StateLayer {
                        radius: Style.rounding.small
                        onClicked: root.tab = tabItem.index
                    }

                    RowLayout {
                        id: tabLabel

                        anchors.centerIn: parent
                        spacing: Style.spacing.small

                        Glyph {
                            text: tabItem.modelData.icon
                            fill: tabItem.current ? 1 : 0
                            color: tabItem.current ? Theme.c.primary : Theme.c.on_surface_dim
                        }

                        StyledText {
                            text: tabItem.modelData.name
                            color: tabItem.current ? Theme.c.primary : Theme.c.on_surface_dim
                        }
                    }
                }
            }
        }

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.c.border
        }

        Rectangle {
            id: indicator

            readonly property Item target: tabItems.itemAt(root.tab)

            anchors.bottom: parent.bottom
            x: indicator.target ? indicator.target.x + indicator.target.width / 4 : 0
            width: indicator.target ? indicator.target.width / 2 : 0
            height: 3
            radius: height / 2
            color: Theme.c.primary

            Behavior on x {
                Anim {}
            }

            Behavior on width {
                Anim {}
            }
        }
    }

    Loader {
        id: page

        anchors.top: tabBar.bottom
        anchors.topMargin: Style.spacing.normal
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: Style.padding.large
        anchors.rightMargin: Style.padding.large
        // Kept while the panel slides shut, so it does not empty first.
        active: root.shown || root.visible

        sourceComponent: [dash, media, performance, workspaces, weather][root.tab]

        onLoaded: {
            page.item.opacity = 0;
            fade.restart();
        }

        NumberAnimation {
            id: fade

            target: page.item
            property: "opacity"
            to: 1
            duration: Style.anim.durations.normal
        }
    }

    Component {
        id: dash

        DashTab {
            shown: root.shown
        }
    }

    Component {
        id: media

        MediaTab {}
    }

    Component {
        id: performance

        PerformanceTab {}
    }

    Component {
        id: workspaces

        WorkspacesTab {
            shown: root.shown
        }
    }

    Component {
        id: weather

        WeatherTab {}
    }
}
