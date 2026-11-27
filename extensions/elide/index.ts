import type { ExtensionAPI } from "@earendil-works/pi-coding-agent"
import { elide } from "./elide.ts"

export default function (pi: ExtensionAPI) {
  pi.on("context", (event) => {
    const messages = elide(event.messages)
    return messages && { messages }
  })
}
