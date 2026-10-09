pragma Singleton

// Pure helpers over Hyprland's mode strings ("1920x1080@60.00"), which the
// displays panel and its output controls pick resolutions, rates and scales
// from.

import QtQuick

QtObject {
    // "1920x1080@60.00" -> { w, h, r }; "preferred" is the first listed.
    function parse(mode: string, info: var): var {
        const m = /^(\d+)x(\d+)@([\d.]+)/.exec(mode === "preferred" ? (info?.availableModes?.[0] ?? "") : mode);
        return m ? {
            "w": +m[1],
            "h": +m[2],
            "r": +m[3]
        } : {
            "w": 1920,
            "h": 1080,
            "r": 60
        };
    }

    function modesOf(info: var): var {
        return (info?.availableModes ?? []).map(s => parse(s, info));
    }

    // Unique resolutions, largest first.
    function resolutions(info: var): var {
        const seen = [];
        for (const m of modesOf(info).sort((a, b) => b.w * b.h - a.w * a.h || b.w - a.w)) {
            const key = m.w + "x" + m.h;
            if (!seen.includes(key))
                seen.push(key);
        }
        return seen;
    }

    // Rates at one resolution, highest first; within 0.1 Hz is one rate,
    // as the list repeats modes that differ only in timings.
    function rates(info: var, res: string): var {
        const out = [];
        for (const m of modesOf(info).filter(m => m.w + "x" + m.h === res).sort((a, b) => b.r - a.r)) {
            if (!out.some(r => Math.abs(r - m.r) < 0.1))
                out.push(m.r);
        }
        return out;
    }

    // Scales giving a whole-pixel layout size, in Wayland's 1/120 steps:
    // Hyprland nudges any other to the nearest such one.
    function scales(w: int, h: int): var {
        const out = [];
        for (let k = 60; k <= 360; k++) {
            if ((w * 120) % k === 0 && (h * 120) % k === 0)
                out.push(k / 120);
        }
        return out;
    }
}
