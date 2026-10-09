// The machine's state at a glance: notifications, any setting left on,
// network, Bluetooth, volume and battery, one icon each, together in one
// long pill (a row on a horizontal bar). The bell opens the notification centre; every other icon opens
// just its own page of the control centre beside the bar, or the control
// centre itself for a setting that has no page.

import QtQuick
import Quickshell.Services.Notifications
import Quickshell.Services.UPower
import qs.lib
import qs.lib.services
import qs.services
import qs.components
import qs.lib.components

Rectangle {
    id: root

    // From what the icons want, not from whether they are visible: hiding
    // the pill hides them too, and it would never come back.
    visible: icons.children.some(icon => icon.wanted)
    implicitWidth: root.visible ? icons.implicitWidth : 0
    implicitHeight: root.visible ? icons.implicitHeight : 0
    radius: Math.min(root.width, root.height) / 2
    color: Theme.layer(2)

    // Icons in a group sit closer than separate pills would, and the
    // group's ends keep the same margin as its sides.
    component Icon: BarPill {
        id: icon

        // The BarItems id the context menu names; the icon hides with it.
        property string itemId: ""
        property bool shown: true
        readonly property bool wanted: icon.shown && !Settings.isHidden(icon.itemId)

        visible: icon.wanted

        onRightClicked: root.openMenu(icon, icon.itemId)
        implicitWidth: Style.vertical ? thickness : Style.iconSize + Style.padding.smaller
        implicitHeight: Style.vertical ? Style.iconSize + Style.padding.smaller : thickness
    }

    component Page: Icon {
        readonly property color tint: highlight ? Theme.c.on_primary : Theme.c.secondary
    }

    function openMenu(pill: Item, id: string): void {
        Ui.showPopout("context", pill, {
            "id": id,
            "extras": []
        }, false);
    }

    Grid {
        id: icons

        readonly property real end: Style.padding.small - Style.padding.smaller / 2

        columns: Style.vertical ? 1 : 1000
        topPadding: Style.vertical ? icons.end : 0
        bottomPadding: Style.vertical ? icons.end : 0
        leftPadding: Style.vertical ? 0 : icons.end
        rightPadding: Style.vertical ? 0 : icons.end

        // Lit by the most urgent notification the centre has not shown yet.
        Icon {
            itemId: "status.notifications"
            highlight: Ui.centre

            onClicked: Ui.toggle("centre")

            Glyph {
                text: Notifs.dnd ? Icons.bellOff : (Notifs.unreadUrgency >= 0 ? Icons.bellUnread : Icons.bell)
                fill: Notifs.unreadUrgency >= 0 ? 1 : 0
                color: Ui.centre ? Theme.c.on_primary : Notifs.unreadUrgency === NotificationUrgency.Critical ? Theme.c.error : Notifs.unreadUrgency === NotificationUrgency.Normal ? Theme.c.primary : Theme.c.on_surface_dim
            }
        }

        // A recording, and how long it has run; a click stops it.
        BarPill {
            id: recording

            property int seconds: 0
            readonly property bool wanted: Capture.recording && !Settings.isHidden("status.recording")

            visible: recording.wanted
            hpad: Style.padding.smaller

            onRightClicked: root.openMenu(recording, "status.recording")

            onClicked: Capture.stop()

            Timer {
                running: Capture.recording
                repeat: true
                triggeredOnStart: true
                interval: 1000
                onTriggered: recording.seconds = Math.round((Date.now() - Capture.startedAt.getTime()) / 1000)
            }

            Glyph {
                text: Icons.record
                fill: 1
                color: Theme.c.error
            }

            StyledText {
                text: Math.floor(recording.seconds / 60) + ":" + String(recording.seconds % 60).padStart(2, "0")
                font.pixelSize: Style.fontSizes.small
                color: Theme.c.error
            }
        }

        // Settings that change how the machine behaves until turned off,
        // shown only while they are on. A click opens where they are turned
        // off rather than turning them off: the pill is too small a target
        // for a switch.
        Page {
            id: awake

            itemId: "status.keepAwake"
            shown: Power.inhibitIdle

            onClicked: Ui.togglePopout("control", awake, "", false)

            Glyph {
                text: Icons.caffeine
                color: awake.tint
            }
        }

        Page {
            id: profile

            itemId: "status.powerProfile"
            shown: Power.profile !== PowerProfile.Balanced
            popout: "battery"

            Glyph {
                text: Power.profile === PowerProfile.PowerSaver ? Icons.powerSaver : Icons.performance
                color: profile.tint
            }
        }

        Page {
            id: nightLight

            itemId: "status.nightLight"
            shown: NightLight.enabled

            onClicked: Ui.togglePopout("control", nightLight, "", false)

            Glyph {
                text: Icons.nightLight
                color: nightLight.tint
            }
        }

        Page {
            id: airplane

            itemId: "status.airplane"
            shown: Airplane.enabled

            onClicked: Ui.togglePopout("control", airplane, "", false)

            Glyph {
                text: Icons.airplane
                color: airplane.tint
            }
        }

        Page {
            id: gameMode

            itemId: "status.gameMode"
            shown: GameMode.enabled

            onClicked: Ui.togglePopout("control", gameMode, "", false)

            Glyph {
                text: Icons.gameMode
                color: gameMode.tint
            }
        }

        Page {
            id: vpn

            itemId: "status.vpn"
            shown: Network.vpnActive
            popout: "network"

            Glyph {
                text: Icons.vpn
                color: vpn.tint
            }
        }

        Page {
            id: mic

            itemId: "status.micMuted"
            shown: Audio.sourceReady && Audio.sourceMuted
            popout: "audio"

            Glyph {
                text: Icons.micOff
                color: mic.highlight ? Theme.c.on_primary : Theme.c.error
            }
        }

        Page {
            id: network

            itemId: "status.network"
            popout: "network"

            Glyph {
                text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
                color: network.tint
            }
        }

        Page {
            id: bluetooth

            itemId: "status.bluetooth"
            popout: "bluetooth"

            Glyph {
                text: !Bluetooth.enabled ? Icons.bluetoothOff : (Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : Icons.bluetooth)
                color: bluetooth.tint
            }
        }

        // Middle-click mutes and scrolling steps the volume, in the media
        // keys' 5% (conf.d/40-binds.lua).
        Page {
            id: audio

            itemId: "status.audio"
            shown: Audio.ready
            popout: "audio"

            onMiddleClicked: Audio.toggleMute()
            onScrolled: delta => Audio.addVolume(delta * 0.05)

            Glyph {
                text: Icons.volume(Audio.volume, Audio.muted)
                color: audio.tint
            }
        }

        Page {
            id: battery

            itemId: "status.battery"
            shown: Battery.present
            popout: "battery"

            Glyph {
                text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
                color: Battery.low && !battery.highlight ? Theme.c.error : battery.tint
            }
        }
    }
}
