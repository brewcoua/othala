pragma Singleton

// The weather where this machine is: ip-api.com places its public address,
// Open-Meteo forecasts for that place. Both are free and need no key, and
// both see the address. Fetched at start and then hourly, which is how often
// Open-Meteo's models update.
//
// Weather codes are WMO 4677, as Open-Meteo returns them; `describe` names
// them and lib/components/Icons.qml draws them.

import QtQuick
import Quickshell

Singleton {
    id: root

    property bool ready: false
    property string error: ""
    property string city: ""
    // { temp, feels, humidity, wind, code, day }
    property var current: null
    // The next 24 hours: { time, temp, code, rain }
    property var hourly: []
    // The next 7 days: { date, max, min, code, rain, sunrise, sunset }
    property var daily: []

    function describe(code: int): string {
        if (code === 0)
            return "Clear";
        if (code === 1)
            return "Mainly clear";
        if (code <= 2)
            return "Partly cloudy";
        if (code === 3)
            return "Overcast";
        if (code <= 48)
            return "Fog";
        if (code <= 57)
            return "Drizzle";
        if (code <= 67)
            return "Rain";
        if (code <= 77)
            return "Snow";
        if (code <= 82)
            return "Showers";
        if (code <= 86)
            return "Snow showers";
        return "Thunderstorm";
    }

    function get(url: string, done: var): void {
        const request = new XMLHttpRequest();
        request.onreadystatechange = () => {
            if (request.readyState !== XMLHttpRequest.DONE)
                return;
            if (request.status !== 200) {
                root.error = "Weather unavailable (" + (request.status || "offline") + ")";
                return;
            }
            done(JSON.parse(request.responseText));
        };
        request.open("GET", url);
        request.send();
    }

    function refresh(): void {
        root.get("http://ip-api.com/json/?fields=status,city,lat,lon", place => {
            if (place.status !== "success") {
                root.error = "Location unavailable";
                return;
            }
            root.city = place.city;
            root.get("https://api.open-meteo.com/v1/forecast?latitude=" + place.lat + "&longitude=" + place.lon + "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day" + "&hourly=temperature_2m,weather_code,precipitation_probability" + "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset" + "&timezone=auto&forecast_days=7", forecast => root.read(forecast));
        });
    }

    function read(f: var): void {
        const c = f.current;
        root.current = {
            "temp": c.temperature_2m,
            "feels": c.apparent_temperature,
            "humidity": c.relative_humidity_2m,
            "wind": c.wind_speed_10m,
            "code": c.weather_code,
            "day": c.is_day === 1
        };
        // Times are local to the place, without an offset, so they parse as
        // local time here: right as long as the two agree.
        const now = Date.now();
        const h = f.hourly;
        const hours = [];
        for (let i = 0; i < h.time.length && hours.length < 24; i++) {
            const time = new Date(h.time[i]);
            if (time.getTime() + 3600000 > now)
                hours.push({
                    "time": time,
                    "temp": h.temperature_2m[i],
                    "code": h.weather_code[i],
                    "rain": h.precipitation_probability[i] ?? 0
                });
        }
        root.hourly = hours;
        const d = f.daily;
        root.daily = d.time.map((t, i) => ({
                    "date": new Date(t + "T12:00"),
                    "max": d.temperature_2m_max[i],
                    "min": d.temperature_2m_min[i],
                    "code": d.weather_code[i],
                    "rain": d.precipitation_probability_max[i] ?? 0,
                    "sunrise": new Date(d.sunrise[i]),
                    "sunset": new Date(d.sunset[i])
                }));
        root.error = "";
        root.ready = true;
    }

    Timer {
        interval: 3600000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }
}
