import pytest

from services.worker.erp.erpnext import ErpNextAdapter
from services.worker.erp.factory import make_adapter
from services.worker.erp.fake import FakeErpAdapter

REAL = {"ERP_MODE": "erpnext", "ERP_BASE_URL": "https://erp.test", "ERP_API_KEY": "k",
        "ERP_API_SECRET": "s"}


def test_fake_is_the_default():
    assert isinstance(make_adapter({}), FakeErpAdapter)
    assert isinstance(make_adapter({"ERP_MODE": "fake"}), FakeErpAdapter)


def test_erpnext_mode_builds_the_real_adapter():
    assert isinstance(make_adapter(REAL), ErpNextAdapter)


@pytest.mark.parametrize("missing", ["ERP_BASE_URL", "ERP_API_KEY", "ERP_API_SECRET"])
def test_erpnext_mode_needs_its_settings(missing):
    env = {k: v for k, v in REAL.items() if k != missing}
    with pytest.raises(RuntimeError, match=missing):
        make_adapter(env)


def test_an_unknown_mode_is_refused():
    with pytest.raises(RuntimeError, match="ERP_MODE"):
        make_adapter({"ERP_MODE": "sap"})


@pytest.mark.parametrize("value", ["not json", "[]", "null"])
def test_reservation_bindings_must_be_json_object(value):
    with pytest.raises(RuntimeError, match="ERP_RESERVATION_BINDINGS_JSON"):
        make_adapter({**REAL, "ERP_RESERVATION_BINDINGS_JSON": value})
