"""Assert live Benchmark and Dashboard output against the Fake work request."""
import json
from pathlib import Path
from urllib.request import urlopen

from std_msgs.msg import String


class Benchmark:
    def __init__(self, probe, out):
        self.events = []
        self.path = out / 'events.jsonl'
        self.path.touch()

        def receive(msg):
            event = json.loads(msg.data)
            self.events.append(event)
            with self.path.open('a') as stream:
                stream.write(json.dumps(event) + '\n')

        self.sub = probe.node.create_subscription(String, '/benchmark/events', receive, 100)

    def result(self, task, booking, goal):
        events = [event for event in self.events if event.get('task_id') == task]
        terminal = [event for event in events if event.get('event_type') == 'terminal']
        assert len(terminal) <= 1, terminal
        booking_activities = {
            event['activity_id'] for event in events
            if event.get('backend_task_id') == booking and event.get('activity_id')
        }
        return (
            bool(terminal) and terminal[0].get('status') == 'canceled'
            and any(event.get('event_type') == 'request' for event in events)
            and any(event.get('activity_id') in booking_activities
                    and str(event.get('goal_uuid', '')).replace('-', '') == goal
                    for event in events)
        )



class Dashboard:
    def __init__(self, probe, out, launch, graph):
        self.out = out
        server = Path('/tmp/e2e/rmf/tools/visualization/serve.py')
        launch('dashboard', 'python3', str(server), '--mode', 'live-fake', '--backend', 'rmf',
               '--port', '8155', '--robots', 'robot1', '--graph', str(graph))
        probe.wait(lambda: 'http://127.0.0.1:8155' in (out / 'dashboard.log').read_text(), 'dashboard HTTP')

    def result(self, booking, pose):
        try:
            with urlopen('http://127.0.0.1:8155/api/state', timeout=1) as response:
                snapshot = json.load(response)
        except OSError:
            return False
        (self.out / 'dashboard-state.json').write_text(json.dumps(snapshot, indent=2) + '\n')
        return (any(row.get('rmf_id') == booking and row.get('status') == 'canceled'
                    for row in snapshot['task'])
                and any(row.get('name') == 'robot1' and row.get('availability') == 'FRESH'
                        and 0 <= row['age'] <= 3
                        and abs(row['pose']['x'] - pose[0]) < 0.25
                        and abs(row['pose']['y'] - pose[1]) < 0.25
                        for row in snapshot['robots']))
