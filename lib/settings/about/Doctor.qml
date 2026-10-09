// The findings of `othala doctor --json`, grouped by section, one line each.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    // The parsed report: { sections: [{ name, findings: [{ level, message }] }] }.
    property var report: ({
            "sections": []
        })

    spacing: Style.spacing.small

    Repeater {
        model: root.report.sections

        ColumnLayout {
            id: section

            required property var modelData

            Layout.fillWidth: true
            spacing: 0

            StyledText {
                Layout.leftMargin: Style.padding.normal
                text: section.modelData.name
                font.bold: true
            }

            Repeater {
                model: section.modelData.findings

                RowLayout {
                    id: finding

                    required property var modelData

                    readonly property bool ok: modelData.level === "ok"

                    Layout.fillWidth: true
                    Layout.leftMargin: Style.padding.normal
                    spacing: Style.spacing.small

                    Glyph {
                        text: finding.ok ? Icons.check : Icons.warning
                        color: finding.ok ? Theme.c.on_surface_dim : (finding.modelData.level === "warn" ? Theme.c.on_surface : Theme.c.error)
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: finding.modelData.message
                        wrapMode: Text.Wrap
                        color: finding.ok ? Theme.c.on_surface_dim : Theme.c.on_surface
                    }
                }
            }
        }
    }
}
