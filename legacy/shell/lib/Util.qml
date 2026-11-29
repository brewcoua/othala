pragma Singleton

// Small helpers the lib's services and the shell's launcher share.

import QtQuick

QtObject {
    // Every word of the needle, anywhere in the text.
    function matches(text: string, needle: string): bool {
        const hay = text.toLowerCase();
        return needle.split(/\s+/).every(word => hay.includes(word));
    }

    // Every word of the needle starting one of the text's words, so `red`
    // finds "red leaves" and not "colored": what `othala wallpaper list` does.
    function startsWords(text: string, needle: string): bool {
        const theirs = text.toLowerCase().split(/[^a-z0-9]+/);
        return needle.split(/\s+/).every(word => theirs.some(t => t.startsWith(word)));
    }

    // A value by dotted path, as `othala theme set` names them, or undefined
    // where the path does not lead.
    function get(node: var, path: string): var {
        return path.split(".").reduce((n, p) => n?.[p], node);
    }

    // Sets a value by dotted path, in objects that hold the path already.
    function set(node: var, path: string, value: var): void {
        const parts = path.split(".");
        const last = parts.pop();
        parts.reduce((n, p) => n[p], node)[last] = value;
    }
}
