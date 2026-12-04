"""The silence numbers and how they are read from the environment."""
from services.core.voice.idle import DEFAULT_IDLE, IdlePolicy


def test_no_environment_gives_the_defaults():
    assert IdlePolicy.from_env({}) == DEFAULT_IDLE
    assert DEFAULT_IDLE.nudge_first_s < DEFAULT_IDLE.nudge_second_s < DEFAULT_IDLE.pause_s


def test_each_value_can_be_set():
    policy = IdlePolicy.from_env({
        "FIELDSURE_IDLE_NUDGE1_S": "10", "FIELDSURE_IDLE_NUDGE2_S": "30",
        "FIELDSURE_IDLE_PAUSE_S": "90", "FIELDSURE_MIC_STALL_S": "5"})
    assert (policy.nudge_first_s, policy.nudge_second_s, policy.pause_s, policy.mic_stall_s) == (
        10.0, 30.0, 90.0, 5.0)


def test_text_zero_and_negative_values_fall_back_to_the_default():
    for bad in ("soon", "", "0", "-5", "nan"):
        policy = IdlePolicy.from_env({"FIELDSURE_MIC_STALL_S": bad})
        assert policy.mic_stall_s == DEFAULT_IDLE.mic_stall_s, bad


def test_times_that_do_not_grow_fall_back_together():
    policy = IdlePolicy.from_env({"FIELDSURE_IDLE_NUDGE1_S": "50", "FIELDSURE_IDLE_NUDGE2_S": "40"})
    assert (policy.nudge_first_s, policy.nudge_second_s, policy.pause_s) == (
        DEFAULT_IDLE.nudge_first_s, DEFAULT_IDLE.nudge_second_s, DEFAULT_IDLE.pause_s)
