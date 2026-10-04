pragma Singleton

// Lyrics for what is playing, from lrclib.net: free, keyless, and told the
// artist, title, album and length of each track looked up.
//
// Synced lyrics come as LRC, a timestamp per line; `current` is the line at
// the player's position. A track with only plain lyrics gets them as lines
// without times, and `current` stays -1. Looked up only while something sets
// `active`, once per track.

import QtQuick
import Quickshell

Singleton {
    id: root

    property bool active: false
    // { time (seconds, or -1), text, translation }
    property var lines: []
    property bool synced: false
    property bool loading: false

    readonly property string track: Players.has ? Players.artist + "\u0000" + Players.title : ""
    property string fetched: ""

    readonly property int current: root.synced ? root.lineAt(Players.position) : -1

    // The line sung at `time` seconds, or -1 before the first.
    function lineAt(time: real): int {
        let found = -1;
        for (let i = 0; i < root.lines.length && root.lines[i].time <= time; i++)
            found = i;
        return found;
    }

    // A player's metadata changes one property at a time, so switching
    // players briefly pairs one track's title with another's length, and
    // lrclib finds nothing for that. Look up once it has settled.
    onTrackChanged: settle.restart()
    onActiveChanged: root.fetch()

    Timer {
        id: settle

        interval: 300
        onTriggered: root.fetch()
    }

    function fetch(): void {
        if (!root.active || root.track === root.fetched)
            return;
        root.fetched = root.track;
        root.lines = [];
        root.synced = false;
        if (Players.title === "")
            return;
        const p = Players.active;
        const query = "artist_name=" + encodeURIComponent(Players.artist) + "&track_name=" + encodeURIComponent(Players.title) + (p.trackAlbum ? "&album_name=" + encodeURIComponent(p.trackAlbum) : "") + (Players.length > 0 ? "&duration=" + Math.round(Players.length) : "");
        const asked = root.track;
        root.loading = true;
        const request = new XMLHttpRequest();
        request.onreadystatechange = () => {
            if (request.readyState !== XMLHttpRequest.DONE || asked !== root.track)
                return;
            root.loading = false;
            if (request.status === 200)
                root.read(JSON.parse(request.responseText));
        };
        request.open("GET", "https://lrclib.net/api/get?" + query);
        request.send();
    }

    // Some uploads carry a translation on the same line, after a caret:
    // "ないしらせは 良いしらせ^No news is good news".
    function line(time: real, raw: string): var {
        const at = raw.indexOf("^");
        return {
            "time": time,
            "text": at < 0 ? raw : raw.slice(0, at).trim(),
            "translation": at < 0 ? "" : raw.slice(at + 1).trim()
        };
    }

    function read(entry: var): void {
        if (entry.syncedLyrics) {
            const out = [];
            for (const raw of entry.syncedLyrics.split("\n")) {
                const m = raw.match(/^\[(\d+):(\d+(?:\.\d+)?)\]\s?(.*)$/);
                if (m)
                    out.push(root.line(Number(m[1]) * 60 + Number(m[2]), m[3]));
            }
            root.lines = out;
            root.synced = true;
        } else if (entry.plainLyrics) {
            root.lines = entry.plainLyrics.split("\n").map(raw => root.line(-1, raw));
        }
    }
}
