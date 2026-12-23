
# MQTT topic patterns

def device_commands(school_id, device_id):
    return f"school/{school_id}/device/{device_id}/commands"


def device_events(school_id, device_id):
    return f"school/{school_id}/device/{device_id}/events"


def device_status(school_id, device_id):
    return f"school/{school_id}/device/{device_id}/status"


def device_results(school_id, device_id):
    return f"school/{school_id}/device/{device_id}/results"
