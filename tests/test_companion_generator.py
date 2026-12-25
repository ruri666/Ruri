from artificial_life.companion_generator import generate_plan
from artificial_life.host import validate_result


def test_generated_activity_plan_obeys_execution_timing_contract():
    request = {"kind": "plan", "context": {}}
    result = generate_plan(request)
    validated = validate_result(result, request)
    assert validated["planning_decision"]["duration_seconds"] == 0
    assert validated["steps"]
