import QtQuick
import qs.lib.services
import qs.services
import qs.lib.components

StyledText {
    required property var launcher

    anchors.centerIn: parent
    visible: launcher.results.length === 0
    text: launcher.command ? "Nothing to show" : "Nothing matches"
    color: Theme.c.on_surface_dim
}
