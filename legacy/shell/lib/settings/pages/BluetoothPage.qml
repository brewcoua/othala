// Bluetooth: the adapter, the devices it knows and the ones discovery finds.
// Scans only while the page is open: scanning costs power.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
// Qualified: unqualified, its Bluetooth singleton hides the service.
import Quickshell.Bluetooth as Bluez
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.bluetooth
import qs.services

SettingsPage {
    id: root

    title: "Bluetooth"

    // Each connected audio device's PipeWire card, by Bluetooth address:
    // {card, active, headset, codecs: [[profile, codec]]}, codecs best first.
    // Quickshell's PipeWire binding has no cards, hence pactl; WirePlumber
    // changes the profile by itself when something records, which
    // `pactl subscribe` reports.
    property var cards: ({})

    function codecOf(description: string): string {
        return description.match(/codec ([^)]+)\)/)?.[1] ?? description;
    }

    Process {
        id: cardList

        command: ["pactl", "-f", "json", "list", "cards"]
        running: true

        stdout: StdioCollector {
            onStreamFinished: {
                const cards = {};
                for (const card of JSON.parse(text || "[]")) {
                    const address = card.properties["api.bluez5.address"];
                    if (address === undefined)
                        continue;
                    const profiles = Object.entries(card.profiles).filter(([, p]) => p.available && p.sinks > 0);
                    const playback = profiles.filter(([, p]) => p.sources === 0).sort(([, a], [, b]) => b.priority - a.priority);
                    const active = card.profiles[card.active_profile];
                    cards[address] = {
                        "card": card.name,
                        "active": card.active_profile,
                        "headset": active !== undefined && active.sources > 0,
                        "headsetCodec": active !== undefined ? root.codecOf(active.description) : "",
                        "codecs": playback.map(([name, p]) => [name, root.codecOf(p.description)])
                    };
                }
                root.cards = cards;
            }
        }
    }

    Process {
        command: ["pactl", "subscribe"]
        running: true

        stdout: SplitParser {
            onRead: line => {
                if (line.includes(" on card "))
                    cardList.running = true;
            }
        }
    }

    Component.onCompleted: Bluetooth.setScanning(true)
    Component.onDestruction: Bluetooth.setScanning(false)

    // And from the moment it is switched on, if that happens here.
    Connections {
        target: Bluetooth

        function onEnabledChanged(): void {
            Bluetooth.setScanning(Bluetooth.enabled);
        }
    }

    // BlueZ's icon name (freedesktop) as a symbol.
    function glyph(device: var): string {
        const icon = device.icon ?? "";
        if (icon.startsWith("audio-headset") || icon.startsWith("audio-headphones"))
            return Icons.headphones;
        if (icon.startsWith("audio"))
            return Icons.speaker;
        if (icon === "input-keyboard")
            return Icons.keyboard;
        if (icon === "input-mouse" || icon === "input-tablet")
            return Icons.mouse;
        if (icon === "input-gaming")
            return Icons.gameMode;
        if (icon === "phone")
            return Icons.phone;
        if (icon === "computer")
            return Icons.computer;
        return device.connected ? Icons.bluetoothConnected : Icons.bluetooth;
    }

    // What a device is doing, or failing that what it is.
    function describe(device: var): string {
        const parts = [];
        if (device.pairing)
            parts.push("Pairing…");
        else if (device.state === Bluez.BluetoothDeviceState.Connecting)
            parts.push("Connecting…");
        else if (device.state === Bluez.BluetoothDeviceState.Disconnecting)
            parts.push("Disconnecting…");
        else
            parts.push(device.connected ? "Connected" : (device.paired ? "Paired" : "Click to pair"));
        if (device.connected && device.batteryAvailable)
            parts.push(Math.round(device.battery * 100) + "%");
        if (device.paired && device.trusted)
            parts.push("Trusted");
        if (device.blocked)
            parts.push("Blocked");
        return parts.join(" · ");
    }

    function busy(device: var): bool {
        return device.pairing || device.state === Bluez.BluetoothDeviceState.Connecting || device.state === Bluez.BluetoothDeviceState.Disconnecting;
    }

    PairingPrompt {}

    Rectangle {
        Layout.fillWidth: true
        visible: Bluetooth.error !== ""
        implicitHeight: failure.implicitHeight + 2 * Style.padding.normal
        radius: Style.rounding.small
        color: Theme.fade(Theme.c.error, 0.16)

        RowLayout {
            id: failure

            anchors.fill: parent
            anchors.margins: Style.padding.normal
            spacing: Style.spacing.normal

            Glyph {
                text: Icons.warning
                color: Theme.c.error
            }

            StyledText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: Bluetooth.error
            }

            IconButton {
                icon: Icons.close
                onClicked: Bluetooth.error = ""
            }
        }
    }

    SectionHeader {
        text: "Adapter"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff
        title: "Bluetooth"
        subtitle: Bluetooth.available ? (Bluetooth.enabled ? "On" : "Off") : "No adapter"
        enabled: Bluetooth.available
        onClicked: Bluetooth.setEnabled(!Bluetooth.enabled)

        Switch {
            checked: Bluetooth.enabled
            onToggled: on => Bluetooth.setEnabled(on)
        }
    }

    ListItem {
        Layout.fillWidth: true
        visible: Bluetooth.enabled
        icon: Icons.visibility
        title: "Discoverable"
        subtitle: "Let other devices find this computer"
        onClicked: Bluetooth.setDiscoverable(!Bluetooth.adapter.discoverable)

        Switch {
            checked: Bluetooth.adapter?.discoverable ?? false
            onToggled: on => Bluetooth.setDiscoverable(on)
        }
    }

    ListItem {
        Layout.fillWidth: true
        visible: Bluetooth.available
        title: "Name"
        subtitle: Bluetooth.adapter?.name ?? ""
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: Bluetooth.available && !Bluetooth.enabled
        text: "Bluetooth is off"
        color: Theme.c.on_surface_dim
    }

    SectionHeader {
        visible: Bluetooth.enabled
        text: "My devices"
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: Bluetooth.enabled && Bluetooth.known.length === 0
        text: "No paired devices"
        color: Theme.c.on_surface_dim
    }

    Repeater {
        model: Bluetooth.enabled ? Bluetooth.known : []

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            icon: root.glyph(modelData)
            title: modelData.name
            subtitle: root.describe(modelData)
            active: modelData.connected
            onClicked: Bluetooth.toggle(modelData)

            Spinner {
                visible: root.busy(modelData)
            }

            IconButton {
                visible: !root.busy(modelData)
                icon: Icons.forget
                onClicked: Bluetooth.forget(modelData)
            }
        }
    }

    // Picking a codec only matters for playback: while the microphone is in
    // use and unmuted, WirePlumber holds the headset profile, and goes back to
    // the codec picked here when it stops or is muted (config's wireplumber
    // package).
    Repeater {
        model: Bluetooth.enabled ? Bluetooth.connected.filter(d => (root.cards[d.address]?.codecs.length ?? 0) > 1) : []

        ColumnLayout {
            id: codecs

            required property var modelData

            readonly property var card: root.cards[modelData.address]

            Layout.fillWidth: true
            spacing: Style.spacing.small

            SectionHeader {
                text: "Codec: " + codecs.modelData.name
            }

            StyledText {
                Layout.fillWidth: true
                Layout.leftMargin: Style.padding.normal
                wrapMode: Text.Wrap
                color: Theme.c.on_surface_dim
                text: codecs.card.headset ? "The microphone is in use, so it is on " + codecs.card.headsetCodec + ". Mute it or stop recording to go back to playback quality." : "Used while the microphone is muted or unused."
            }

            Flow {
                Layout.fillWidth: true
                Layout.leftMargin: Style.padding.normal
                spacing: Style.spacing.small

                Repeater {
                    model: codecs.card.codecs

                    Chip {
                        required property var modelData

                        text: modelData[1]
                        selected: modelData[0] === codecs.card.active
                        enabled: !codecs.card.headset
                        onClicked: Quickshell.execDetached(["pactl", "set-card-profile", codecs.card.card, modelData[0]])
                    }
                }
            }
        }
    }

    SectionHeader {
        visible: Bluetooth.enabled
        text: "Nearby devices"

        Spinner {
            visible: Bluetooth.scanning
        }

        IconButton {
            visible: !Bluetooth.scanning
            icon: Icons.refresh
            onClicked: Bluetooth.setScanning(true)
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: Bluetooth.enabled && Bluetooth.found.length === 0
        text: Bluetooth.scanning ? "Searching…" : "Nothing found"
        color: Theme.c.on_surface_dim
    }

    Repeater {
        model: Bluetooth.enabled ? Bluetooth.found : []

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            icon: root.glyph(modelData)
            title: modelData.name
            subtitle: root.describe(modelData)
            onClicked: Bluetooth.toggle(modelData)

            Spinner {
                visible: root.busy(modelData)
            }

            Chip {
                visible: !root.busy(modelData)
                text: "Pair"
                onClicked: Bluetooth.toggle(modelData)
            }
        }
    }
}
