// A ColorAnimation on the theme's motion scale, for hover and selection.

import QtQuick
import qs.services

ColorAnimation {
    duration: Theme.anim.durations.small
    easing.type: Easing.BezierSpline
    easing.bezierCurve: Theme.anim.curves.standard
}
