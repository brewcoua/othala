-- No headset profile for a muted microphone. Works with WirePlumber's
-- device/autoswitch-bluetooth-profile.lua rather than replacing it: that
-- script decides when something records from a headset's loopback source and
-- pushes an "autoswitch-bluez-headset-profile" event; this hook runs first and,
-- if that source is muted, turns the event into a restore of the playback
-- profile instead.
--
-- The mute is read through the mixer API, as wpctl does: muting the loopback
-- source lands on the device's input route or the headset's own source node,
-- not on the loopback node's Props.

log = Log.open_topic ("s-device")

local mixer = Plugin.find ("mixer-api")

-- The mute each loopback source last had, by node id, so that a volume change
-- does not set off a re-evaluation.
local last_mute = {}

local function loopbackSources (node_om)
  return node_om:iterate {
    Constraint { "media.class", "matches", "Audio/Source" },
    Constraint { "device.id", "+" },
    Constraint { "bluez5.loopback", "=", "true", type = "pw" },
  }
end

local function isMuted (node)
  local volume = mixer:call ("get-volume", node ["bound-id"])
  return volume ~= nil and volume.mute == true
end

SimpleEventHook {
  name = "bluetooth-mute-veto@othala",
  before = "switch-profile@autoswitch-bluetooth-profile",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "autoswitch-bluez-headset-profile" },
    },
  },
  execute = function (event)
    local source = event:get_source ()
    local dev_id = event:get_data ("device-id")
    for node in loopbackSources (source:call ("get-object-manager", "node")) do
      if node.properties ["device.id"] == tostring (dev_id) and isMuted (node) then
        log:info (node, "microphone muted, keeping the playback profile")
        event:stop_processing ()
        local restore = source:call ("create-event", "autoswitch-bluez-a2dp-profile", nil, nil)
        restore:set_data ("device-id", dev_id)
        EventDispatcher.push_event (restore)
        return
      end
    end
  end
}:register ()

-- Where a mute can land: the headset's input route, or a Bluetooth node.
SimpleEventHook {
  name = "bluetooth-mute-changed@othala",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "device-params-changed" },
      Constraint { "event.subject.param-id", "=", "Route" },
      Constraint { "device.api", "=", "bluez5" },
    },
    EventInterest {
      Constraint { "event.type", "=", "node-params-changed" },
      Constraint { "event.subject.param-id", "=", "Props" },
      Constraint { "device.api", "=", "bluez5" },
    },
    EventInterest {
      Constraint { "event.type", "=", "node-params-changed" },
      Constraint { "event.subject.param-id", "=", "Props" },
      Constraint { "bluez5.loopback", "=", "true", type = "pw" },
    },
  },
  execute = function (event)
    local source = event:get_source ()
    local changed = false
    for node in loopbackSources (source:call ("get-object-manager", "node")) do
      local muted = isMuted (node)
      if last_mute [node ["bound-id"]] ~= muted then
        last_mute [node ["bound-id"]] = muted
        changed = true
      end
    end
    if changed then
      source:call ("push-event", "evaluate-bluetooth-profiles", nil, nil)
    end
  end
}:register ()
