"""Audit MoveTo senders during the QA-only single-robot regression."""
import json
import os
import time

trace = os.environ.get('QA_MOVE_TO_SENDS')
if trace:
    from rclpy.action import ActionClient

    original = ActionClient.send_goal_async

    def audited(self, goal, feedback_callback=None, goal_uuid=None):
        future = original(self, goal, feedback_callback, goal_uuid)
        if self._action_name.rstrip('/').endswith('/move_to') or self._action_name == 'move_to':
            event = {'action': self._action_name, 'node': self._node.get_fully_qualified_name(),
                     'time': time.monotonic()}
            with open(trace, 'a') as stream:
                stream.write(json.dumps(event) + '\n')
        return future

    ActionClient.send_goal_async = audited
