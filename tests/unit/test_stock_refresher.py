"""Core's worker caller uses the Worker audience and fails closed on incomplete replies."""
import pytest
from google.oauth2 import id_token

from services.core.platform import stock as stock_contract
from services.core.platform.gcp import stock as gcp_stock


def test_worker_stock_refresher_uses_the_worker_audience_and_reports_mirror_fallback(monkeypatch):
    seen = {}
    monkeypatch.setattr(id_token, "fetch_id_token", lambda request, audience: (
        seen.update(audience=audience) or "signed-token"))

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"from_mirror": True, "stock": [{"part_id": "RF-410A"}]}

    def post(url, *, headers, json, timeout):
        seen.update(url=url, headers=headers, json=json, timeout=timeout)
        return Response()

    monkeypatch.setattr(gcp_stock.httpx, "post", post)
    client = gcp_stock.WorkerStockRefresher("https://worker.test/")
    assert client.refresh("WO-4412") is True
    assert seen == {
        "audience": "https://worker.test",
        "url": "https://worker.test/tasks/stock-refresh",
        "headers": {"Authorization": "Bearer signed-token"},
        "json": {"work_order_id": "WO-4412"},
        "timeout": 10.0,
    }


def test_worker_stock_refresher_does_not_treat_unavailable_stock_as_a_success(monkeypatch):
    monkeypatch.setattr(id_token, "fetch_id_token", lambda *_: "signed-token")

    class Response:
        status_code = 503

    monkeypatch.setattr(gcp_stock.httpx, "post", lambda *args, **kwargs: Response())
    with pytest.raises(stock_contract.StockRefreshError):
        gcp_stock.WorkerStockRefresher("https://worker.test").refresh("WO-4412")


def test_worker_stock_refresher_rejects_malformed_success_replies(monkeypatch):
    monkeypatch.setattr(id_token, "fetch_id_token", lambda *_: "signed-token")

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"from_mirror": "yes", "stock": []}

    monkeypatch.setattr(gcp_stock.httpx, "post", lambda *args, **kwargs: Response())
    with pytest.raises(stock_contract.StockRefreshError):
        gcp_stock.WorkerStockRefresher("https://worker.test").refresh("WO-4412")


def test_stock_refresher_is_only_created_when_a_worker_url_is_configured(monkeypatch):
    monkeypatch.delenv("STOCK_REFRESH_WORKER_URL", raising=False)
    assert gcp_stock.make_stock_refresher() is None
    monkeypatch.setenv("STOCK_REFRESH_WORKER_URL", "https://worker.test")
    assert isinstance(gcp_stock.make_stock_refresher(), gcp_stock.WorkerStockRefresher)
