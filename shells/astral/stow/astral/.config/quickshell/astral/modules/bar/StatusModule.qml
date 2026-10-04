// The machine's state at a glance — network, Bluetooth, volume, battery —
// as icons in one pill that opens the control centre.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.utilities

    readonly property color tint: Ui.utilities ? Theme.c.on_primary : Theme.c.on_surface

    onClicked: Ui.toggle("utilities")
    onScrolled: delta => Audio.addVolume(delta * 0.05)

    Glyph {
        text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
        color: root.tint
    }

    Glyph {
        visible: Bluetooth.enabled
        text: Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : Icons.bluetooth
        color: root.tint
    }

    Glyph {
        visible: Audio.ready
        text: Icons.volume(Audio.volume, Audio.muted)
        color: root.tint
    }

    Glyph {
        visible: Battery.present
        text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
        color: root.tint
    }
}
