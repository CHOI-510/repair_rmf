from pathlib import Path
import unittest

from jsonschema import ValidationError

from task_client import compose, schemas, validate


class InstalledSchemas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.installed = schemas(Path('/opt/ros/jazzy/include/rmf_api_msgs/schemas'))

    def test_dispatch_and_direct(self):
        request = compose(['service', 'charge_B'], 'success')
        self.assertEqual(
            [phase['activity']['category'] for phase in request['description']['phases']],
            ['go_to_place', 'perform_action', 'go_to_place'],
        )
        validate({'type': 'dispatch_task_request', 'request': request}, self.installed)
        validate({'type': 'robot_task_request', 'fleet': 'l3_fake',
                  'robot': 'robot2', 'request': request}, self.installed)

    def test_reject_incomplete_envelopes(self):
        for name in ('dispatch_task_request', 'robot_task_request', 'cancel_task_request'):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                validate({'type': name}, self.installed)

    def test_cancel(self):
        validate({'type': 'cancel_task_request', 'task_id': 'compose.dispatch-0'}, self.installed)


if __name__ == '__main__':
    unittest.main()
