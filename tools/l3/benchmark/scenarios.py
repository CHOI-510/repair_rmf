"""Executable Fake inputs and versioned capability gates."""

HOMES = {"robot1": "charge_A", "robot2": "charge_B"}
POINTS = {"charge_A": (-15.5, -7.7), "charge_B": (-12.5, -7.7),
          "charge_C": (-15.5, -10.3), "charge_D": (-12.5, -10.3)}
BATCHES = {
    "S01": ((("robot1", "charge_B"),),),
    "S02": ((("robot1", "charge_B"),), (("robot1", "charge_A"),), (("robot1", "charge_B"),)),
    "S03": ((("robot1", "charge_C"), ("robot2", "charge_D")),),
    "S08": ((("robot1", "charge_B"),),),
}
PENDING = {
    "S04": "integrated multi-robot crossing graph and negotiation telemetry",
    "S05": "integrated bottleneck graph and occupancy/negotiation telemetry",
    "S06": "approved Fake equipment and correlated lock/holder/release telemetry",
    "S09": "integrated dispatch endpoint, robot eligibility and assignment telemetry",
    "S10": "integrated Compose endpoint, activity and failure propagation contract",
    "S11": "integrated four-robot workload and fleet/graph configuration",
}
SCENARIOS = tuple(f"S{i:02d}" for i in range(1, 12))


def blocker(scenario, backend):
    if scenario in PENDING:
        return PENDING[scenario]
    if scenario == "S07":
        return "Summon returns no task ID; common work cancellation, terminal and stop contract required"
    if scenario == "S03" and backend == "rmf":
        return "Pinned production adapter and Fake fleet only enroll robot1; two-robot graph and adapter required"
    return None


def backend_order(backend, repeat):
    if backend != "both":
        return [backend] * repeat
    return [name for pair in range(repeat)
            for name in (("fsm", "rmf") if pair % 2 == 0 else ("rmf", "fsm"))]
