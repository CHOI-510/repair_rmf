"""Expose the existing coordinator readiness predicate to the Fake QA observer."""
from repair_control import control_node

Original = control_node.ControlNode


class ObservedControlNode(Original):
    def __init__(self):
        super().__init__()
        self.readiness_timer = self.create_timer(0.25, self.observe_ready)

    def observe_ready(self):
        io = self.mover.io
        if io.ready() and io.pose('robot1') is not None:
            print('QA_CONTROL_RMF_READY', flush=True)
            self.readiness_timer.cancel()


control_node.ControlNode = ObservedControlNode
control_node.main()
