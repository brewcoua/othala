// The machine's state at a glance: network, Bluetooth, volume and battery,
// one icon each. Hovering an icon opens its popout beside the bar.

import QtQuick
import qs.services
import qs.components

Column {
    id: root

    spacing: 0

    BarPill {
        popout: "network"

        Glyph {
            text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
            color: Theme.c.secondary
        }
    }

    BarPill {
        popout: "bluetooth"

        Glyph {
            text: !Bluetooth.enabled ? Icons.bluetoothOff : (Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : Icons.bluetooth)
            color: Theme.c.secondary
        }
    }

    BarPill {
        visible: Audio.ready
        popout: "audio"

        onClicked: Audio.toggleMute()
        onScrolled: delta => Audio.addVolume(delta * 0.05)

        Glyph {
            text: Icons.volume(Audio.volume, Audio.muted)
            color: Theme.c.secondary
        }
    }

    BarPill {
        visible: Battery.present
        popout: "battery"

        Glyph {
            text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
            color: Battery.low ? Theme.c.error : Theme.c.secondary
        }
    }
}
