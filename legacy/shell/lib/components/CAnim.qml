// A ColorAnimation on the theme's motion scale, for hover and selection.

import QtQuick
import qs.services

ColorAnimation {
    duration: Style.anim.durations.small
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Style.anim.curves.standard
}
