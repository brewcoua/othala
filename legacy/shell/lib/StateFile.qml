// A file of the shell's own state in Othala.stateDir, `name`.json, holding
// the JsonAdapter declared inside it. Written back on every change.

import Quickshell.Io

FileView {
    required property string name

    path: Othala.stateDir + "/" + name + ".json"
    printErrors: false
    // A missing file is the first run: write the defaults.
    onLoadFailed: error => {
        if (error === FileViewError.FileNotFound)
            this.writeAdapter();
    }
    onAdapterUpdated: this.writeAdapter()
}
