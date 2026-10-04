// A NumberAnimation on the theme's motion scale. `curve` names one of
// Theme.anim.curves. The default overshoots slightly, which is most of what
// makes panels feel springy; the spatial curves get their matching durations.

import QtQuick
import qs.services

NumberAnimation {
    property string curve: "expressiveDefaultSpatial"

    duration: {
        switch (curve) {
        case "expressiveFastSpatial":
            return Theme.anim.durations.expressiveFast;
        case "expressiveDefaultSpatial":
            return Theme.anim.durations.expressiveDefault;
        case "expressiveSlowSpatial":
            return Theme.anim.durations.expressiveSlow;
        default:
            return Theme.anim.durations.normal;
        }
    }
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Theme.anim.curves[curve]
}
