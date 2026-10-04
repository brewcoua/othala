// A NumberAnimation on the theme's motion scale. `curve` names one of
// Theme.anim.curves; the default suits anything that moves or resizes.

import QtQuick
import qs.services

NumberAnimation {
    property string curve: "standard"

    duration: Theme.anim.durations.normal
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Theme.anim.curves[curve]
}
