// The image viewer's properties panel: the file, the picture, and what the
// camera wrote into it, as Viewer.info read it. The named sections hold the
// tags worth reading at a glance; every EXIF tag is listed at the end.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: root

    readonly property var info: Viewer.info
    readonly property var exif: root.info.exif ?? {}

    // [title, [[label, value], ...]], sections with nothing to show left out.
    readonly property var sections: [
        ["File", [["Name", Viewer.name], ["Folder", Viewer.folder], ["Size", root.bytes(root.info.bytes)], ["Modified", root.date(root.info.modified)]]],
        ["Picture", [["Format", root.info.format], ["Dimensions", root.info.width ? root.info.width + " × " + root.info.height + " (" + (root.info.width * root.info.height / 1e6).toFixed(1) + " MP)" : ""], ["Colour space", root.info.colorspace], ["Bit depth", root.info.depth ? root.info.depth + " bits" : ""]]],
        ["Camera", [["Camera", [root.exif.Make, root.exif.Model].filter(s => s).join(" ")], ["Lens", root.exif.LensModel], ["Exposure", root.exposure(root.exif.ExposureTime)], ["Aperture", root.exif.FNumber ? "f/" + root.round(root.ratio(root.exif.FNumber)) : ""], ["ISO", root.exif.PhotographicSensitivity ?? root.exif.ISOSpeedRatings], ["Focal length", root.exif.FocalLength ? root.round(root.ratio(root.exif.FocalLength)) + " mm" : ""], ["Taken", root.exifDate(root.exif.DateTimeOriginal ?? root.exif.DateTime)]]],
        ["Location", [["Coordinates", root.place()]]],
        ["Credit", [["Artist", root.exif.Artist], ["Copyright", root.exif.Copyright], ["Software", root.exif.Software]]]
    ].map(([title, rows]) => [title, rows.filter(([, value]) => value !== undefined && value !== "")]).filter(([, rows]) => rows.length > 0)

    readonly property var tags: Object.keys(root.exif).sort().map(k => [k, root.exif[k]])
    readonly property real copyWidth: Style.iconSizes.small

    // Copies a row's value; shown while the pointer is on the row, and a
    // tick for a moment after.
    component CopyButton: IconButton {
        id: copy

        required property string value
        property bool hovered: false

        glyphSize: Style.iconSizes.small
        // No taller than a line of text, so the rows keep their spacing.
        size: Style.iconSizes.small
        icon: copied.running ? Icons.check : Icons.copy
        opacity: copy.hovered || copied.running ? 1 : 0
        onClicked: {
            Clipboard.copyText(copy.value);
            copied.restart();
        }

        Timer {
            id: copied

            interval: 1500
        }
    }

    // "28/10" as 2.8.
    function ratio(s: string): real {
        const [n, d] = String(s).split("/").map(Number);
        return d ? n / d : n;
    }

    function round(n: real): string {
        return String(Math.round(n * 10) / 10);
    }

    function exposure(s: var): string {
        if (!s)
            return "";
        const t = root.ratio(s);
        return (t < 1 ? "1/" + Math.round(1 / t) : root.round(t)) + " s";
    }

    function bytes(n: var): string {
        if (!n)
            return "";
        const units = ["B", "KB", "MB", "GB"];
        const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
        return (i === 0 ? n : (n / Math.pow(1024, i)).toFixed(1)) + " " + units[i];
    }

    function date(s: var): string {
        return s ? Qt.formatDateTime(new Date(s), "yyyy-MM-dd HH:mm") : "";
    }

    // EXIF writes "2024:10:06 22:29:53".
    function exifDate(s: var): string {
        return s ? s.replace(/^(\d+):(\d+):(\d+) (\d+:\d+).*/, "$1-$2-$3 $4") : "";
    }

    // Degrees, minutes and seconds as rationals, to signed decimal degrees.
    function place(): string {
        const e = root.exif;
        if (!e.GPSLatitude || !e.GPSLongitude)
            return "";
        const degrees = (dms, ref) => {
            const [d, m, s] = dms.split(",").map(root.ratio);
            const v = d + (m ?? 0) / 60 + (s ?? 0) / 3600;
            return (ref === "S" || ref === "W" ? -v : v).toFixed(5);
        };
        return degrees(e.GPSLatitude, e.GPSLatitudeRef) + ", " + degrees(e.GPSLongitude, e.GPSLongitudeRef);
    }

    implicitWidth: Math.round(Theme.fontSize * 24)
    color: Theme.c.surface

    Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: Math.max(1, Theme.border)
        color: Theme.c.border
    }

    Flickable {
        anchors.fill: parent
        anchors.margins: Style.padding.large
        contentHeight: column.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        clip: true

        ColumnLayout {
            id: column

            width: parent.width
            spacing: Style.spacing.small

            Repeater {
                model: root.sections

                ColumnLayout {
                    id: section

                    required property var modelData

                    Layout.fillWidth: true
                    spacing: Style.padding.small

                    SectionHeader {
                        text: section.modelData[0]
                    }

                    Repeater {
                        model: section.modelData[1]

                        Row {
                            required property var modelData

                            Layout.fillWidth: true
                            Layout.leftMargin: Style.padding.normal
                            spacing: Style.spacing.small

                            StyledText {
                                width: Math.round(Theme.fontSize * 7)
                                text: parent.modelData[0]
                                color: Theme.c.on_surface_dim
                                font.pixelSize: Style.fontSizes.small
                            }

                            HoverHandler {
                                id: row
                            }

                            // Selectable, so part of a value can be copied out.
                            TextEdit {
                                width: column.width - Math.round(Theme.fontSize * 7) - 2 * Style.spacing.small - Style.padding.normal - root.copyWidth
                                text: parent.modelData[1]
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                color: Theme.c.on_surface
                                selectionColor: Theme.c.primary
                                selectedTextColor: Theme.c.on_primary
                                font.family: Theme.fontMono
                                font.pixelSize: Style.fontSizes.small
                            }

                            CopyButton {
                                value: parent.modelData[1]
                                hovered: row.hovered
                            }
                        }
                    }
                }
            }

            SectionHeader {
                visible: root.tags.length > 0
                text: "All EXIF tags"
            }

            Repeater {
                model: root.tags

                Row {
                    id: tag

                    required property var modelData

                    Layout.fillWidth: true
                    Layout.leftMargin: Style.padding.normal
                    spacing: Style.spacing.small

                    HoverHandler {
                        id: tagHover
                    }

                    TextEdit {
                        width: column.width - Style.spacing.small - Style.padding.normal - root.copyWidth
                        text: tag.modelData[0] + "  " + tag.modelData[1]
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        color: Theme.c.on_surface_dim
                        selectionColor: Theme.c.primary
                        selectedTextColor: Theme.c.on_primary
                        font.family: Theme.fontMono
                        font.pixelSize: Style.fontSizes.small
                    }

                    CopyButton {
                        value: tag.modelData[1]
                        hovered: tagHover.hovered
                    }
                }
            }
        }
    }
}
