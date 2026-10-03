// A ColorAnimation on the look's motion scale, for hover and selection.

import QtQuick
import qs.services

ColorAnimation {
    duration: Look.anim.durations.small
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Look.anim.curves.standard
}
