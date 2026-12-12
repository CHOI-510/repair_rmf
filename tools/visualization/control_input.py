"""Project typed cooperative status to the observer's read-only contract."""
CONTROL_ROBOT = (
    "CHARGING", "MOVING", "DETECTING", "PICKING", "PLACING", "WAITING", "BLOCKED",
    "FAILED", "ESTOP", "YIELDING_REPORTED", "OFFLINE",
)
CONTROL_TASK = ("preparing", "working", "assisting", "success", "failed", "allocating", "canceled")
CONTROL_EQUIPMENT = ("IDLE", "BUSY", "FAILED", "OFFLINE")
CONTROL_LOCATION = ("EMPTY_REPORTED", "OCCUPIED_REPORTED", "BLOCKED_REPORTED")


def status_for(statuses, value):
    return statuses[value] if 0 <= value < len(statuses) else "UNKNOWN"


def snapshot(message, robot_ids):
    return {
        "estop": message.estop,
        "robots": [{"name": row.robot_id, "status": status_for(CONTROL_ROBOT, row.state),
                    "location": row.location, "task_id": row.task_id}
                   for row in message.robots if row.robot_id in robot_ids],
        "tasks": [{"key": row.task_id, "status": status_for(CONTROL_TASK, row.state),
                   "robots": list(row.robots), "workplace": row.workplace, "step": row.step}
                  for row in message.tasks],
        "locations": [{"key": row.name, "status": status_for(CONTROL_LOCATION, row.state),
                       "holder": row.robot_id} for row in message.locations if row.state != 0],
        "equipment": [{"key": row.equipment_id, "status": status_for(CONTROL_EQUIPMENT, row.state),
                       "phase": row.phase, "position": row.position} for row in message.equipment],
        "source": "/control/status",
    }
