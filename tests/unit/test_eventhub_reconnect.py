from services.core.app.events_sse import EventHub


def test_listener_reconnect_resyncs_subscribers_but_initial_start_does_not():
    hub = EventHub("unused")
    with hub.subscribe() as queue:
        hub._listener_ready()
        assert hub._ready.is_set()
        assert queue.empty()
        hub._listener_ready()
        assert queue.get_nowait() == {"event": "resync"}
