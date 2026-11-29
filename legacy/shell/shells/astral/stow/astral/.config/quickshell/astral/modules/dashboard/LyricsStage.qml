// The lyrics, the current line held in the middle. Without any,
// bongocat takes the space; with them, it sits by the cover.

import QtQuick
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: stage

    readonly property bool sung: Lyrics.lines.length > 0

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
