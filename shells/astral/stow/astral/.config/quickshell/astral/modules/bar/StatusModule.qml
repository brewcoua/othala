// The machine's state at a glance: notifications, network, Bluetooth,
// volume and battery, one icon each, together in one long pill. The bell
// opens the notification centre; every other icon opens just its own page
// of the control centre beside the bar.

import QtQuick
import Quickshell.Services.Notifications
import qs.services
import qs.components

Rectangle {
    id: root

    implicitWidth: icons.implicitWidth
    implicitHeight: icons.implicitHeight
    radius: root.width / 2
    color: Theme.layer(2)

    // Icons in a group sit closer than separate pills would, and the
    // group's ends keep the same margin as its sides.
    component Icon: BarPill {
        implicitHeight: Theme.iconSize + Theme.padding.smaller
    }

    component Page: Icon {
        readonly property color tint: highlight ? Theme.c.on_primary : Theme.c.secondary
    }

    Column {
        id: icons

        topPadding: Theme.padding.small - Theme.padding.smaller / 2
        bottomPadding: Theme.padding.small - Theme.padding.smaller / 2

        // Lit by the most urgent notification the centre has not shown yet.
        Icon {
            highlight: Ui.centre

            onClicked: Ui.toggle("centre")

            Glyph {
                text: Notifs.dnd ? Icons.bellOff : (Notifs.unreadUrgency >= 0 ? Icons.bellUnread : Icons.bell)
                fill: Notifs.unreadUrgency >= 0 ? 1 : 0
                color: Ui.centre ? Theme.c.on_primary : Notifs.unreadUrgency === NotificationUrgency.Critical ? Theme.c.error : Notifs.unreadUrgency === NotificationUrgency.Normal ? Theme.c.primary : Theme.c.on_surface_dim
            }
        }

        Page {
            id: network

            popout: "network"

            Glyph {
                text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
                color: network.tint
            }
        }

        Page {
            id: bluetooth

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

            visible: Audio.ready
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

            visible: Battery.present
            popout: "battery"

            Glyph {
                text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
                color: Battery.low && !battery.highlight ? Theme.c.error : battery.tint
            }
        }
    }
}
