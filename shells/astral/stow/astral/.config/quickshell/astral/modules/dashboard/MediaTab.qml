// What is playing, in full: the cover turning inside a ring of the spectrum
// (Cava), the track, a seek bar and the controls; beside it every player,
// and the lyrics (Lyrics) following along, or bongocat when there are none.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell
import Quickshell.Services.Mpris
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.components

RowLayout {
    id: root

    readonly property var player: Players.active
    // Every control in the row stands this tall; play is the wide one.
    readonly property real control: Math.round(Style.iconSize * 2.6)

    spacing: Style.spacing.normal

    function clock(seconds: real): string {
        const s = Math.max(0, Math.floor(seconds));
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
    }

    // caelestia's seek bar: the played part and the rest, split by a tall
    // handle. A drag moves only the handle; the player seeks once, on release,
    // since every seek makes some players (Spotify) buffer again. The handle
    // then holds the target a moment, until the player reports it.
    component SeekBar: Item {
        id: seek

        property real held: -1
        readonly property real value: seek.held >= 0 ? seek.held : Math.min(1, Players.position / Math.max(1, Players.length))
        readonly property real track: Math.round(seek.height / 3)
        readonly property real gap: Math.round(seek.height / 6)
        readonly property real inner: Math.round(seek.height / 15)

        implicitHeight: Style.padding.normal * 3
        opacity: seek.enabled ? 1 : 0.4

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(0, handle.x - seek.gap)
            height: seek.track
            radius: height / 2
            topRightRadius: seek.inner
            bottomRightRadius: seek.inner
            color: Theme.c.primary
        }

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            x: handle.x + handle.width + seek.gap
            width: Math.max(0, seek.width - x)
            height: seek.track
            radius: height / 2
            topLeftRadius: seek.inner
            bottomLeftRadius: seek.inner
            color: Theme.layer(3)
        }

        Rectangle {
            id: handle

            x: seek.value * (seek.width - width)
            width: Math.round(seek.height / 4.5)
            height: seek.height
            radius: width / 2
            color: Theme.c.primary

            Behavior on x {
                enabled: !area.pressed

                Anim {
                    duration: Style.anim.durations.small
                }
            }
        }

        MouseArea {
            id: area

            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor

            function hold(event: var): void {
                seek.held = Math.max(0, Math.min(1, event.x / width));
            }

            onPressed: event => {
                settle.stop();
                area.hold(event);
            }
            onPositionChanged: event => area.hold(event)
            onReleased: {
                Players.seek(seek.held * Players.length);
                settle.restart();
            }
            onCanceled: seek.held = -1
        }

        Timer {
            id: settle

            interval: 1000
            onTriggered: seek.held = -1
        }
    }

    // From caelestia's assets. Its native pace is a 300 BPM track.
    component Bongocat: AnimatedImage {
        height: Math.round(width * 126 / 200)
        source: Qt.resolvedUrl("../../assets/bongocat.gif")
        playing: Players.playing
        speed: Cava.bpm / 300
        fillMode: Image.PreserveAspectFit
        asynchronous: true
    }

    // One player: its application's icon, whether it plays, and buttons to
    // bring up its window or quit it. Choosing it makes it the one shown.
    component PlayerRow: Rectangle {
        id: row

        required property var modelData

        readonly property string icon: {
            const entry = DesktopEntries.heuristicLookup(row.modelData.desktopEntry || row.modelData.identity);
            return entry ? Quickshell.iconPath(entry.icon, true) : "";
        }
        // The player's window. Players advertise Raise but may ignore it
        // (Spotify does on Wayland), so Hyprland focuses the window instead.
        readonly property var window: {
            const id = (row.modelData.desktopEntry || row.modelData.identity).toLowerCase();
            return Hypr.toplevels.values.find(t => Hypr.appId(t).toLowerCase() === id) ?? null;
        }
        readonly property string status: row.modelData.isPlaying ? "Playing" : (row.modelData.playbackState === MprisPlaybackState.Paused ? "Paused" : "Stopped")

        Layout.fillWidth: true
        implicitHeight: line.implicitHeight + 2 * Style.padding.small
        radius: Style.rounding.normal
        color: row.modelData === Players.active ? Theme.layer(3) : "transparent"

        Behavior on color {
            CAnim {}
        }

        // Under the buttons, so they keep their own clicks.
        StateLayer {
            onClicked: Players.choose(row.modelData)
        }

        RowLayout {
            id: line

            anchors.fill: parent
            anchors.margins: Style.padding.small
            anchors.leftMargin: Style.padding.normal
            spacing: Style.spacing.small

            Item {
                implicitWidth: Style.iconSizes.larger
                implicitHeight: implicitWidth

                IconImage {
                    anchors.fill: parent
                    visible: row.icon !== ""
                    source: row.icon
                    asynchronous: true
                }

                Glyph {
                    anchors.centerIn: parent
                    visible: row.icon === ""
                    text: Icons.music
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: row.modelData.identity
                    font.bold: true
                    elide: Text.ElideRight
                }

                StyledText {
                    Layout.fillWidth: true
                    text: row.status
                    font.pixelSize: Style.fontSizes.small
                    color: row.modelData.isPlaying ? Theme.c.primary : Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }

            IconButton {
                icon: Icons.raise
                enabled: row.window !== null || row.modelData.canRaise
                onClicked: {
                    if (row.window)
                        Hypr.focusWindow(row.window.address);
                    else
                        row.modelData.raise();
                    Ui.closeAll();
                }
            }

            IconButton {
                icon: Icons.close
                enabled: row.modelData.canQuit
                onClicked: row.modelData.quit()
            }
        }
    }

    // Where the song starts, above the lyrics, and where it ends, below:
    // an icon in the middle, with a faint line from the edge it faces.
    component Marker: Item {
        id: marker

        property string icon: ""
        property bool end: false

        implicitHeight: mark.implicitHeight + 2 * Style.spacing.small

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            x: marker.end ? mark.x + mark.width + Style.spacing.small : 0
            width: marker.end ? marker.width - x : mark.x - Style.spacing.small
            height: Math.max(1, Theme.border)
            radius: height / 2
            color: Theme.fade(Theme.c.on_surface_dim, 0.4)
        }

        Glyph {
            id: mark

            anchors.centerIn: parent
            text: marker.icon
            fill: 1
            font.pixelSize: Style.iconSizes.small
            color: Theme.c.on_surface_dim
        }
    }

    Card {
        Layout.fillHeight: true
        // Never narrower than the controls, which grow with the icons under
        // a roomier density.
        implicitWidth: Math.max(Math.round(Theme.fontSize * 26), controls.implicitWidth + 2 * Style.padding.large)
        implicitHeight: main.implicitHeight + 2 * Style.padding.large

        // In the corner beside the cover, out of the way of the lyrics.
        Bongocat {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: Style.padding.normal
            visible: Lyrics.lines.length > 0
            width: Math.round(Theme.fontSize * 4)
        }

        ColumnLayout {
            id: main

            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.normal

            // The cover, turning while it plays, in a ring of bars.
            Item {
                id: disc

                readonly property real cover: Math.round(Theme.fontSize * 13)
                readonly property real reach: Math.round(Theme.fontSize * 2.6)

                Layout.alignment: Qt.AlignHCenter
                implicitWidth: disc.cover + 2 * disc.reach
                implicitHeight: implicitWidth

                // Mirrored left and right, lows at the bottom.
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: Theme.c.primary
                        strokeWidth: Math.max(2, Math.round(Theme.fontSize * 0.25))
                        capStyle: ShapePath.RoundCap
                        fillColor: "transparent"

                        PathMultiline {
                            paths: {
                                const v = Cava.values;
                                const n = v.length;
                                const c = disc.width / 2;
                                const r = disc.cover / 2 + Style.padding.normal;
                                const out = [];
                                for (let i = 0; i < n; i++) {
                                    const length = Math.max(1, v[i] * (disc.reach - Style.padding.normal - 4));
                                    for (const side of [1, -1]) {
                                        const a = Math.PI / 2 + side * (i + 0.5) / n * Math.PI;
                                        out.push([Qt.point(c + r * Math.cos(a), c + r * Math.sin(a)), Qt.point(c + (r + length) * Math.cos(a), c + (r + length) * Math.sin(a))]);
                                    }
                                }
                                return out;
                            }
                        }
                    }
                }

                ClippingRectangle {
                    anchors.centerIn: parent
                    width: disc.cover
                    height: disc.cover
                    radius: width / 2
                    color: Theme.layer(3)

                    RotationAnimation on rotation {
                        from: 0
                        to: 360
                        duration: 30000
                        loops: Animation.Infinite
                        running: true
                        paused: !Players.playing
                    }

                    Image {
                        anchors.fill: parent
                        source: Players.art
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        visible: Players.art !== ""
                    }

                    Glyph {
                        anchors.centerIn: parent
                        visible: Players.art === ""
                        text: Icons.music
                        font.pixelSize: Style.iconSizes.extraLarge
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Style.spacing.small / 2

                StyledText {
                    Layout.fillWidth: true
                    text: Players.has ? (Players.title || root.player.identity) : "Nothing playing"
                    font.pixelSize: Style.fontSizes.larger
                    font.bold: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    color: Theme.c.primary
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.artist !== ""
                    text: Players.artist
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.album !== ""
                    text: Players.album
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: Players.length > 0
                spacing: 0

                SeekBar {
                    id: seekBar

                    Layout.fillWidth: true
                    enabled: root.player?.canSeek ?? false
                }

                RowLayout {
                    StyledText {
                        Layout.fillWidth: true
                        text: root.clock(seekBar.value * Players.length)
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    StyledText {
                        text: root.clock(Players.length)
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            RowLayout {
                id: controls

                Layout.alignment: Qt.AlignHCenter
                spacing: Style.spacing.small
                enabled: Players.has

                IconButton {
                    visible: root.player?.shuffleSupported ?? false
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    icon: Icons.shuffle
                    filled: root.player?.shuffle ?? false
                    onClicked: root.player.shuffle = !root.player.shuffle
                }

                IconButton {
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    fill: 1
                    icon: Icons.previous
                    onClicked: Players.previous()
                }

                // Round while paused, squarer while playing, as caelestia's.
                Rectangle {
                    implicitWidth: Math.round(root.control * 1.6)
                    implicitHeight: root.control
                    radius: Players.playing ? Style.rounding.normal : height / 2
                    color: Players.playing ? Theme.c.primary : Theme.fade(Theme.c.primary, 0.2)

                    Behavior on radius {
                        Anim {}
                    }

                    Behavior on color {
                        CAnim {}
                    }

                    Glyph {
                        anchors.centerIn: parent
                        text: Players.playing ? Icons.pause : Icons.play
                        fill: 1
                        color: Players.playing ? Theme.c.on_primary : Theme.c.primary
                        font.pixelSize: Style.iconSizes.larger
                    }

                    StateLayer {
                        colour: Players.playing ? Theme.c.on_primary : Theme.c.primary
                        onClicked: Players.playPause()
                    }
                }

                IconButton {
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    fill: 1
                    icon: Icons.next
                    onClicked: Players.next()
                }

                // None, then the playlist, then the track.
                IconButton {
                    visible: root.player?.loopSupported ?? false
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    icon: root.player?.loopState === MprisLoopState.Track ? Icons.repeatOne : Icons.repeat
                    filled: (root.player?.loopState ?? MprisLoopState.None) !== MprisLoopState.None
                    onClicked: {
                        const state = root.player.loopState;
                        root.player.loopState = state === MprisLoopState.None ? MprisLoopState.Playlist : (state === MprisLoopState.Playlist ? MprisLoopState.Track : MprisLoopState.None);
                    }
                }
            }
        }
    }

    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 24)

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.normal

            ColumnLayout {
                Layout.fillWidth: true
                visible: Players.list.length > 0
                spacing: Style.spacing.small / 2

                Repeater {
                    model: Players.list

                    PlayerRow {}
                }
            }

            // The lyrics, the current line held in the middle. Without any,
            // bongocat takes the space; with them, it sits by the cover.
            Item {
                id: stage

                readonly property bool sung: Lyrics.lines.length > 0

                Layout.fillWidth: true
                Layout.fillHeight: true

                // Synced lyrics can be dragged or scrolled: the line in the
                // middle lights up as it passes, and the player seeks to it
                // once, when the list comes to rest. The list then holds that
                // line a moment, until the player reports the new position.
                // Half a list of room at each end lets every line, and the
                // markers, reach the middle; the start marker there is 0:00.
                // Landing there is instant: the list is already in place, and
                // the highlight sliding over from the old line would drag the
                // view back with it.
                ListView {
                    id: lyrics

                    property int held: -1
                    property bool landing: false
                    readonly property int middle: {
                        const y = lyrics.contentY + lyrics.height / 2;
                        const at = lyrics.indexAt(lyrics.width / 2, y);
                        return at >= 0 ? at : lyrics.indexAt(lyrics.width / 2, y + lyrics.spacing);
                    }
                    readonly property int shown: !Lyrics.synced ? -1 : (lyrics.moving ? lyrics.middle : (lyrics.held >= 0 ? lyrics.held : Lyrics.current))

                    anchors.fill: parent
                    anchors.rightMargin: progress.visible ? progress.width + Style.spacing.normal : 0
                    clip: true
                    spacing: Style.spacing.small
                    model: Lyrics.lines
                    currentIndex: lyrics.held >= 0 ? lyrics.held : Lyrics.current
                    topMargin: lyrics.height / 2 - Theme.fontSize
                    bottomMargin: lyrics.height / 2 - Theme.fontSize
                    highlightRangeMode: ListView.ApplyRange
                    preferredHighlightBegin: height / 2 - Theme.fontSize
                    preferredHighlightEnd: height / 2 + Theme.fontSize
                    highlightMoveDuration: lyrics.landing ? 0 : Style.anim.durations.normal

                    // Before the first line, nothing is lit and the list
                    // waits at the top. New lyrics, or a list that has just
                    // opened or resized, go straight to the current line:
                    // the highlight only slides from line to line.
                    function follow(): void {
                        if (lyrics.moving || lyrics.held >= 0)
                            return;
                        if (lyrics.currentIndex < 0)
                            lyrics.positionViewAtBeginning();
                        else
                            lyrics.positionViewAtIndex(lyrics.currentIndex, ListView.Center);
                    }

                    onCurrentIndexChanged: {
                        if (lyrics.currentIndex < 0)
                            lyrics.follow();
                    }
                    onCountChanged: lyrics.follow()
                    onHeightChanged: lyrics.follow()
                    header: Marker {
                        width: lyrics.width
                        visible: lyrics.count > 0
                        icon: Icons.play
                    }
                    footer: Marker {
                        width: lyrics.width
                        visible: lyrics.count > 0
                        icon: Icons.stop
                        end: true
                    }

                    onMovementStarted: settle.stop()
                    onMovementEnded: {
                        if (!Lyrics.synced)
                            return;
                        if (lyrics.middle < 0) {
                            const y = lyrics.contentY + lyrics.height / 2;
                            if (lyrics.headerItem !== null && y < lyrics.headerItem.y + lyrics.headerItem.height)
                                Players.seek(0);
                            return;
                        }
                        lyrics.landing = true;
                        lyrics.held = lyrics.middle;
                        Qt.callLater(() => lyrics.landing = false);
                        Players.seek(Lyrics.lines[lyrics.held].time);
                        settle.restart();
                    }

                    Timer {
                        id: settle

                        interval: 1000
                        onTriggered: {
                            lyrics.held = -1;
                            progress.held = -1;
                        }
                    }

                    delegate: Column {
                        id: entry

                        required property var modelData
                        required property int index

                        readonly property bool current: index === lyrics.shown
                        readonly property bool sung: entry.index < Lyrics.current
                        // While the list is away from the playing line, the
                        // lines between are what a seek would skip, ahead,
                        // or play again, behind, and are tinted to say so.
                        readonly property bool ahead: lyrics.shown > Lyrics.current
                        readonly property bool between: entry.index > Math.min(Lyrics.current, lyrics.shown) && entry.index < Math.max(Lyrics.current, lyrics.shown)

                        width: lyrics.width
                        opacity: !Lyrics.synced || entry.current ? 1 : (entry.between ? 0.9 : (entry.sung ? 0.4 : 0.7))

                        Behavior on opacity {
                            Anim {
                                duration: Style.anim.durations.small
                            }
                        }

                        StyledText {
                            width: parent.width
                            text: entry.modelData.text || "♪"
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                            font.bold: entry.current
                            font.pixelSize: entry.current ? Style.fontSizes.larger : Style.fontSizes.normal
                            color: entry.current ? Theme.c.primary : (entry.between ? (entry.ahead ? Theme.c.tertiary : Theme.c.secondary) : Theme.c.on_surface_dim)

                            Behavior on font.pixelSize {
                                Anim {}
                            }

                            Behavior on color {
                                CAnim {}
                            }
                        }

                        StyledText {
                            width: parent.width
                            visible: text !== ""
                            text: entry.modelData.translation
                            wrapMode: Text.Wrap
                            horizontalAlignment: Text.AlignHCenter
                            font.pixelSize: Style.fontSizes.small
                            color: entry.current ? Theme.c.secondary : Theme.c.on_surface_dim
                        }
                    }
                }

                // The song down the side of the lyrics: filled as far as it
                // has played, with a mark at the line in view while the list
                // is away from it. Pressing or dragging along it brings that
                // part of the lyrics into view, and seeks once, on release.
                Item {
                    id: progress

                    property real held: -1
                    readonly property real value: progress.held >= 0 ? progress.held : Math.min(1, Players.position / Math.max(1, Players.length))

                    anchors.right: parent.right
                    anchors.top: lyrics.top
                    anchors.bottom: lyrics.bottom
                    width: Math.round(Style.padding.small * 1.5)
                    visible: Lyrics.synced && lyrics.count > 0 && Players.length > 0

                    Rectangle {
                        anchors.fill: parent
                        radius: width / 2
                        color: Theme.layer(3)
                    }

                    Rectangle {
                        width: parent.width
                        height: Math.max(width, progress.value * parent.height)
                        radius: width / 2
                        color: Theme.c.primary

                        Behavior on height {
                            enabled: !bar.pressed

                            Anim {
                                duration: Style.anim.durations.small
                            }
                        }
                    }

                    Rectangle {
                        readonly property int line: lyrics.shown

                        anchors.horizontalCenter: parent.horizontalCenter
                        y: Math.max(0, Math.min(parent.height - height, Lyrics.lines[line]?.time / Math.max(1, Players.length) * parent.height - height / 2))
                        width: parent.width * 3
                        height: parent.width
                        radius: height / 2
                        visible: line >= 0 && line !== Lyrics.current
                        color: line > Lyrics.current ? Theme.c.tertiary : Theme.c.secondary
                    }

                    MouseArea {
                        id: bar

                        anchors.fill: parent
                        anchors.leftMargin: -Style.spacing.normal
                        anchors.rightMargin: -Style.spacing.small
                        cursorShape: Qt.PointingHandCursor

                        function hold(event: var): void {
                            progress.held = Math.max(0, Math.min(1, event.y / height));
                            lyrics.held = Math.max(0, Lyrics.lineAt(progress.held * Players.length));
                        }

                        onPressed: event => {
                            settle.stop();
                            bar.hold(event);
                        }
                        onPositionChanged: event => bar.hold(event)
                        onReleased: {
                            Players.seek(progress.held * Players.length);
                            settle.restart();
                        }
                        onCanceled: {
                            progress.held = -1;
                            lyrics.held = -1;
                        }
                    }
                }

                Bongocat {
                    id: cat

                    visible: !stage.sung
                    width: Math.min(stage.width, Math.round(Theme.fontSize * 16))
                    x: (stage.width - width) / 2
                    y: (stage.height - height - note.height - Style.spacing.small) / 2
                }

                StyledText {
                    id: note

                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: cat.bottom
                    anchors.topMargin: Style.spacing.small
                    visible: !stage.sung
                    text: Lyrics.loading ? "Looking for lyrics" : "No lyrics"
                    color: Theme.c.on_surface_dim
                }
            }
        }
    }
}
