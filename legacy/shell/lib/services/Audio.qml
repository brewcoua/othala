pragma Singleton

// Default sink and source, through PipeWire directly rather than through
// wpctl: the bar needs a live volume, not a number sampled on a timer.
//
// PwObjectTracker is what keeps the node's audio data bound. Without it the
// volume and mute properties stay at their defaults, because Quickshell only
// subscribes to objects something is holding.

import QtQuick
import Quickshell
import Quickshell.Services.Pipewire

Singleton {
    id: root

    readonly property var sink: Pipewire.defaultAudioSink
    readonly property var source: Pipewire.defaultAudioSource

    readonly property bool ready: root.sink !== null && root.sink.audio !== null
    readonly property real volume: root.ready ? root.sink.audio.volume : 0
    readonly property bool muted: root.ready ? root.sink.audio.muted : true

    readonly property bool sourceReady: root.source !== null && root.source.audio !== null
    readonly property bool sourceMuted: root.sourceReady ? root.source.audio.muted : true

    readonly property real sourceVolume: root.sourceReady ? root.source.audio.volume : 0

    readonly property string sinkName: root.sink ? root.label(root.sink) : ""

    // Hardware endpoints, not application streams.
    readonly property var sinks: Pipewire.nodes.values.filter(n => n.audio && n.isSink && !n.isStream)
    readonly property var sources: Pipewire.nodes.values.filter(n => n.audio && !n.isSink && !n.isStream)

    // Applications playing to or recording from the endpoints above.
    readonly property var streams: Pipewire.nodes.values.filter(n => n.audio && n.properties["media.class"] === "Stream/Output/Audio")
    readonly property var recordings: Pipewire.nodes.values.filter(n => n.audio && n.properties["media.class"] === "Stream/Input/Audio")

    function label(node: var): string {
        return node.description || node.nickname || node.name;
    }

    function streamName(node: var): string {
        return node.properties["application.name"] || node.properties["application.process.binary"] || root.label(node);
    }

    function setNodeVolume(node: var, value: real): void {
        node.audio.muted = false;
        node.audio.volume = Math.max(0, Math.min(1, value));
    }

    function setSink(node: var): void {
        Pipewire.preferredDefaultAudioSink = node;
    }

    function setSource(node: var): void {
        Pipewire.preferredDefaultAudioSource = node;
    }

    function setSourceVolume(value: real): void {
        if (!root.sourceReady)
            return;
        root.source.audio.muted = false;
        root.source.audio.volume = Math.max(0, Math.min(1, value));
    }

    signal changed

    function setVolume(value: real): void {
        if (!root.ready)
            return;
        root.sink.audio.muted = false;
        root.sink.audio.volume = Math.max(0, Math.min(1, value));
        root.changed();
    }

    function addVolume(delta: real): void {
        root.setVolume(root.volume + delta);
    }

    function toggleMute(): void {
        if (!root.ready)
            return;
        root.sink.audio.muted = !root.sink.audio.muted;
        root.changed();
    }

    function toggleSourceMute(): void {
        if (!root.sourceReady)
            return;
        root.source.audio.muted = !root.source.audio.muted;
        root.changed();
    }

    PwObjectTracker {
        objects: [root.sink, root.source].filter(node => node !== null)
    }
}
