// A NumberAnimation on the look's motion scale. `curve` names one of
// Look.anim.curves; the default suits anything that moves or resizes.

import QtQuick
import qs.services

NumberAnimation {
    property string curve: "standard"

    duration: Look.anim.durations.normal
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Look.anim.curves[curve]
}
