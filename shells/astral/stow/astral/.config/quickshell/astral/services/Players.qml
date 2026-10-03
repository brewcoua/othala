pragma Singleton

// Whatever is playing.
//
// MPRIS exposes every player at once; a bar wants one. `active` is the first
// player that is actually playing, falling back to the first that exists, so
// a paused player still shows its track instead of the module vanishing.
//
// It is a plain binding rather than a signal handler: QML records every
// property read while evaluating one, so reading isPlaying on each player
// subscribes to all of them, and a player starting re-runs this.

import QtQuick
import Quickshell
import Quickshell.Services.Mpris

Singleton {
    id: root

    readonly property var players: Mpris.players

    readonly property var active: {
        let fallback = null;
        for (const player of root.players.values) {
            if (player.isPlaying)
                return player;
            if (fallback === null)
                fallback = player;
        }
        return fallback;
    }

    readonly property bool has: root.active !== null
    readonly property bool playing: root.has && root.active.isPlaying
    readonly property string title: root.has ? root.active.trackTitle : ""
    readonly property string artist: root.has ? root.active.trackArtists : ""
    readonly property string art: root.has ? root.active.trackArtUrl : ""
    readonly property real length: root.has && root.active.lengthSupported ? root.active.length : 0
    readonly property real position: root.has && root.active.positionSupported ? root.active.position : 0

    // MPRIS does not signal the position as it advances; whatever shows it
    // calls this on a timer while it is visible.
    function tick(): void {
        if (root.playing)
            root.active.positionChanged();
    }

    function label(): string {
        if (!root.has)
            return "";
        if (root.artist.length > 0 && root.title.length > 0)
            return root.artist + " — " + root.title;
        return root.title.length > 0 ? root.title : root.active.identity;
    }

    function playPause(): void {
        if (root.has && root.active.canTogglePlaying)
            root.active.togglePlaying();
    }

    function next(): void {
        if (root.has && root.active.canGoNext)
            root.active.next();
    }

    function previous(): void {
        if (root.has && root.active.canGoPrevious)
            root.active.previous();
    }
}
