// The machine's state at a glance: network, Bluetooth, volume and battery,
// one icon each, together in one long pill. Hovering an icon opens its
// popout beside the bar.

import QtQuick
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

    Column {
        id: icons

        topPadding: Theme.padding.small - Theme.padding.smaller / 2
        bottomPadding: Theme.padding.small - Theme.padding.smaller / 2

        Icon {
            popout: "network"

            Glyph {
                text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
                color: Theme.c.secondary
            }
        }

        Icon {
            popout: "bluetooth"

            Glyph {
                text: !Bluetooth.enabled ? Icons.bluetoothOff : (Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : Icons.bluetooth)
                color: Theme.c.secondary
            }
        }

        Icon {
            visible: Audio.ready
            popout: "audio"

            onClicked: Audio.toggleMute()
            onScrolled: delta => Audio.addVolume(delta * 0.05)

            Glyph {
                text: Icons.volume(Audio.volume, Audio.muted)
                color: Theme.c.secondary
            }
        }

        Icon {
            visible: Battery.present
            popout: "battery"

            Glyph {
                text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
                color: Battery.low ? Theme.c.error : Theme.c.secondary
            }
        }
    }
}
