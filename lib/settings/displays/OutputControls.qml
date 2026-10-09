// The selected output's settings, scrolled to fit the panel. Edits go to
// the panel's `pending`.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Flickable {
    required property var panel
    required property var arrangement

    Layout.fillWidth: true
    Layout.preferredWidth: 2
    Layout.alignment: Qt.AlignTop
    // The rest of the panel is about this tall, around the columns.
    Layout.preferredHeight: Math.min(controls.implicitHeight, Math.max(arrangement.height, panel.maxHeight - Theme.fontSize * 14))
    contentHeight: controls.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    visible: panel.sel !== null

    ColumnLayout {
        id: controls

        readonly property var c: panel.sel ?? Monitors.cfgOf({
            "name": "",
            "width": 0,
            "x": 0,
            "y": 0,
            "scale": 1,
            "transform": 0,
            "disabled": true
        })
        readonly property var info: panel.selInfo
        readonly property var mode: DisplayModes.parse(controls.c.mode, controls.info)
        readonly property string res: controls.mode.w + "x" + controls.mode.h
        readonly property var resList: DisplayModes.resolutions(controls.info)
        readonly property var rateList: DisplayModes.rates(controls.info, controls.res)
        readonly property var scaleList: DisplayModes.scales(controls.mode.w, controls.mode.h)
        readonly property bool on: !controls.c.disabled
        readonly property bool mirroring: controls.c.mirror !== ""

        function set(changes: var): void {
            panel.edit(panel.selected, changes);
        }

        function setMode(res: string, rate: real): void {
            controls.set({
                "mode": res + "@" + rate.toFixed(2)
            });
        }

        width: parent.width
        spacing: Style.spacing.small

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.normal

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: panel.selected
                    font.pixelSize: Style.fontSizes.larger
                    font.bold: true
                }

                StyledText {
                    Layout.fillWidth: true
                    text: controls.info?.description ?? ""
                    font.pixelSize: Style.fontSizes.small
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }

            Switch {
                checked: controls.on
                onToggled: on => {
                    if (!on) {
                        controls.set({
                            "disabled": true
                        });
                        return;
                    }
                    // Back on: to the right of the rest.
                    controls.set({
                        "disabled": false,
                        "x": Math.round(arrangement.live.x + arrangement.live.width),
                        "y": Math.round(arrangement.live.y)
                    });
                }
            }
        }

        Chip {
            visible: controls.on
            glyph: Icons.special
            text: panel.selected === Theme.primaryScreen?.name ? "Primary" : "Make primary"
            selected: panel.selected === Theme.primaryScreen?.name
            enabled: !selected
            onClicked: Monitors.setPrimary(panel.selected)
        }

        Stepper {
            visible: controls.on && !controls.mirroring
            label: "Resolution"
            value: controls.res.replace("x", "×")
            onStep: delta => {
                const res = panel.stepIn(controls.resList, controls.res, delta);
                const rates = DisplayModes.rates(controls.info, res);
                const closest = rates.reduce((a, b) => Math.abs(b - controls.mode.r) < Math.abs(a - controls.mode.r) ? b : a, rates[0] ?? 60);
                controls.setMode(res, closest);
            }
        }

        StyledText {
            visible: controls.on && !controls.mirroring
            text: "Refresh rate"
            color: Theme.c.on_surface_dim
        }

        Flow {
            Layout.fillWidth: true
            visible: controls.on && !controls.mirroring
            spacing: Style.spacing.small

            Repeater {
                model: controls.rateList

                Chip {
                    required property real modelData

                    text: modelData.toFixed(modelData % 1 < 0.005 || modelData % 1 > 0.995 ? 0 : 2) + " Hz"
                    selected: Math.abs(modelData - controls.mode.r) < 0.05
                    onClicked: controls.setMode(controls.res, modelData)
                }
            }
        }

        Stepper {
            visible: controls.on && !controls.mirroring
            label: "Scale"
            value: Math.round(controls.c.scale * 100) + " %"
            onStep: delta => {
                const list = controls.scaleList;
                const near = list.reduce((best, s, i) => Math.abs(s - controls.c.scale) < Math.abs(list[best] - controls.c.scale) ? i : best, 0);
                const s = list[Math.max(0, Math.min(list.length - 1, near + delta))];
                if (s !== undefined)
                    controls.set({
                        "scale": +s.toFixed(6)
                    });
            }
        }

        StyledText {
            Layout.fillWidth: true
            visible: controls.on && !controls.mirroring
            readonly property var size: panel.logical(controls.c)
            text: "Looks like " + size.w + "×" + size.h
            font.pixelSize: Style.fontSizes.small
            color: Theme.c.on_surface_dim
        }

        Stepper {
            visible: controls.on && !controls.mirroring
            label: "Rotation"
            value: (controls.c.transform % 4) * 90 + "°"
            onStep: delta => controls.set({
                    "transform": (controls.c.transform % 4 + delta + 4) % 4 + (controls.c.transform >= 4 ? 4 : 0)
                })
        }

        Toggle {
            visible: controls.on && !controls.mirroring
            label: "Flipped"
            checked: controls.c.transform >= 4
            onToggled: on => controls.set({
                    "transform": controls.c.transform % 4 + (on ? 4 : 0)
                })
        }

        Stepper {
            visible: controls.on
            readonly property var choices: [""].concat(Object.keys(panel.pending).filter(n => n !== panel.selected && !panel.pending[n].disabled))
            label: "Mirror"
            value: controls.c.mirror === "" ? "none" : controls.c.mirror
            onStep: delta => controls.set({
                    "mirror": panel.stepIn(choices, controls.c.mirror, delta)
                })
        }

        Toggle {
            visible: controls.on
            label: "Variable refresh rate"
            checked: controls.c.vrr
            onToggled: on => controls.set({
                    "vrr": on
                })
        }

        Toggle {
            visible: controls.on
            label: "10-bit colour"
            checked: controls.c.bitdepth === 10
            onToggled: on => controls.set({
                    "bitdepth": on ? 10 : 8
                })
        }

        // Live, not applied: and not on the monitor showing this,
        // which nothing but another screen could turn back on.
        Toggle {
            visible: controls.on
            enabled: panel.selected !== panel.host
            opacity: enabled ? 1 : 0.4
            label: "Screen off"
            checked: controls.info?.dpmsStatus === false
            onToggled: on => Monitors.dpms(panel.selected, !on)
        }

        StyledText {
            Layout.fillWidth: true
            visible: (controls.info?.physicalWidth ?? 0) > 0
            text: controls.info ? controls.info.physicalWidth + " × " + controls.info.physicalHeight + " mm, " + Math.round(controls.mode.w / (controls.info.physicalWidth / 25.4)) + " dpi" : ""
            font.pixelSize: Style.fontSizes.small
            color: Theme.c.on_surface_dim
        }

        Chip {
            visible: controls.on
            glyph: panel.advanced ? Icons.remove : Icons.add
            text: "Colour and custom mode"
            onClicked: panel.advanced = !panel.advanced
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: controls.on && panel.advanced
            spacing: Style.spacing.small

            StyledText {
                text: "Custom mode, as WIDTHxHEIGHT@HZ"
                color: Theme.c.on_surface_dim
            }

            Field {
                placeholder: controls.c.mode
                onAccepted: {
                    const t = text.trim();
                    if (/^\d+x\d+@\d+(\.\d+)?$/.test(t) && t !== controls.c.mode)
                        controls.set({
                            "mode": t
                        });
                    text = "";
                }
            }

            Stepper {
                label: "Colour"
                value: controls.c.cm
                onStep: delta => controls.set({
                        "cm": panel.stepIn(Monitors.colourPresets, controls.c.cm, delta)
                    })
            }

            Repeater {
                // [key, label, step, min, max]
                model: controls.c.cm.startsWith("hdr") ? [["sdrbrightness", "SDR brightness", 0.05, 0.5, 2], ["sdrsaturation", "SDR saturation", 0.05, 0.5, 2], ["sdr_min_luminance", "SDR black, nits", 0.05, 0, 1], ["sdr_max_luminance", "SDR white, nits", 10, 80, 1000]] : []

                Stepper {
                    required property var modelData

                    label: modelData[1]
                    value: (+controls.c[modelData[0]]).toFixed(modelData[2] < 1 ? 2 : 0)
                    onStep: delta => controls.set({
                            [modelData[0]]: +Math.max(modelData[3], Math.min(modelData[4], controls.c[modelData[0]] + delta * modelData[2])).toFixed(2)
                        })
                }
            }

            StyledText {
                text: "ICC profile"
                color: Theme.c.on_surface_dim
            }

            Field {
                placeholder: controls.c.icc === "" ? "/path/to/profile.icc" : controls.c.icc
                onAccepted: {
                    const t = text.trim();
                    if (t === "" || t === controls.c.icc)
                        return;
                    panel.icc = Object.assign({}, panel.icc, {
                        [panel.selected]: t
                    });
                    controls.set({
                        "icc": t
                    });
                    text = "";
                }
            }
        }
    }
}
