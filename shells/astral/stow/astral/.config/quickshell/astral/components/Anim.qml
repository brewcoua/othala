// A NumberAnimation on the theme's motion scale. `curve` names one of
// Style.anim.curves. The default overshoots slightly, which is most of what
// makes panels feel springy; the spatial curves get their matching durations.

import QtQuick
import qs.services

NumberAnimation {
    property string curve: "expressiveDefaultSpatial"

    duration: {
        switch (curve) {
        case "expressiveFastSpatial":
            return Style.anim.durations.expressiveFast;
        case "expressiveDefaultSpatial":
            return Style.anim.durations.expressiveDefault;
        case "expressiveSlowSpatial":
            return Style.anim.durations.expressiveSlow;
        default:
            return Style.anim.durations.normal;
        }
    }
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Style.anim.curves[curve]
}
