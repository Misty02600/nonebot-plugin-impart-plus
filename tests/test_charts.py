from datetime import date, timedelta

import httpx
import pytest


def test_ranking_keeps_self_neighbors_and_duplicate_names() -> None:
    from nonebot_plugin_impart_plus.infra.chart_layout import (
        RankEntry,
        make_ranking_context,
        select_indices,
    )

    indices = select_indices(32, 11)
    assert indices == [0, 1, 2, 3, 4, 10, 11, 12, 27, 28, 29, 30, 31]
    entries = [RankEntry(str(i), "同名用户", 20.0 - i, i + 1, i == 11) for i in indices]
    context = make_ranking_context(entries)
    assert len(context["entries"]) == 13
    assert [row["rank"] for row in context["entries"] if row["is_self"]] == [12]
    assert len(context["gaps"]) == 2
    assert select_indices(7, 3) == list(range(7))


def test_signed_bars_share_scale() -> None:
    from nonebot_plugin_impart_plus.infra.chart_layout import (
        RankEntry,
        make_ranking_context,
    )

    context = make_ranking_context(
        [
            RankEntry("a", "甲", 0.001, 1, True),
            RankEntry("b", "乙", -0.001, 2),
        ]
    )
    positive, negative = context["entries"]
    assert positive["value"] == "0.001"
    assert negative["value"] == "-0.001"
    assert positive["bar_height"] == negative["bar_height"]


def test_history_limits_details_but_keeps_all_points() -> None:
    from nonebot_plugin_impart_plus.infra.chart_layout import make_history_context

    history = {
        (date(2026, 1, 1) + timedelta(days=i)).isoformat(): float(i) for i in range(365)
    }
    context = make_history_context(history)
    assert len(context["points"]) == 365
    assert len(context["segments"]) == 364
    assert len(context["records"]) == 19
    assert context["records"][9] is None
    assert context["records"][0]["date"] == "2026-01-01"
    assert context["records"][-1]["date"] == "2026-12-31"
    assert context["canvas_height"] == 1098


def test_sparse_dates_and_small_ticks() -> None:
    import pytest

    from nonebot_plugin_impart_plus.infra.chart_layout import make_history_context

    context = make_history_context(
        {"2026-09-05": 0.001, "2026-09-01": 0, "2026-09-02": 0.001}
    )
    first, middle, last = context["points"]
    assert last["x"] - middle["x"] == pytest.approx(3 * (middle["x"] - first["x"]))
    labels = [tick["label"] for tick in context["y_ticks"]]
    assert len(labels) == len(set(labels))


@pytest.mark.parametrize(
    "family", [None, "  ", "Maple Mono NF CN", 'A"</style><script>x</script>\\B']
)
async def test_chart_fonts_match_measurement_and_keep_fallbacks(
    monkeypatch: pytest.MonkeyPatch, family: str | None
) -> None:
    import struct

    from nonebot_plugin_impart_plus.config import Config
    from nonebot_plugin_impart_plus.infra import chart_renderer
    from nonebot_plugin_impart_plus.infra.chart_layout import RankEntry

    monkeypatch.setattr(
        chart_renderer,
        "get_plugin_config",
        lambda _: Config() if family is None else Config(impart_font_family=family),
    )
    rendered: list[str] = []
    measured: list[str] = []

    async def render(html: str, *, width: int = 3200, refit: bool = False) -> bytes:
        (measured if refit else rendered).append(html)
        return (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + b"IHDR"
            + struct.pack(">II", 100 if refit else width, 30 if refit else 1880)
        )

    async def avatars(_):
        return {}

    monkeypatch.setattr(chart_renderer, "_render_png", render)
    monkeypatch.setattr(chart_renderer, "_load_avatars", avatars)
    await chart_renderer.render_ranking([RankEntry("1", "六个汉字昵称", 1.0, 1, True)])
    await chart_renderer.render_history(
        {"2026-09-01": 1, "2026-09-02": 2}, name="六个汉字昵称", total=12.345
    )

    font_family = chart_renderer._font_family()
    defaults = '"Noto Sans CJK SC"'
    assert font_family.endswith(defaults)
    if not family or not family.strip():
        assert font_family == defaults
    elif family == "Maple Mono NF CN":
        assert font_family == f'"Maple Mono NF CN", {defaults}'
    assert len(rendered) == 2
    assert "累计 12.345" in rendered[1]
    assert measured
    assert all(f"span{{font-family:{font_family};" in html for html in measured)
    for html in rendered:
        assert f"body {{ font-family: {font_family}; }}" in html
        assert html.count("font-family:") == 1
        assert html.count("</style>") == 1
        assert "<script>" not in html


@pytest.mark.parametrize("urls", [[], [None, ""]])
async def test_empty_avatars_do_not_create_http_client(
    monkeypatch: pytest.MonkeyPatch, urls: list[str | None]
) -> None:
    from nonebot_plugin_impart_plus.infra import chart_renderer

    def unexpected_client(**_):
        pytest.fail("没有头像时不应创建 HTTP 客户端")

    monkeypatch.setattr(chart_renderer.httpx, "AsyncClient", unexpected_client)
    assert await chart_renderer._load_avatars(urls) == {}


async def test_avatar_failures_leave_empty_without_loading_local_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from nonebot_plugin_impart_plus.infra import chart_renderer

    requested: list[str] = []
    png = b"\x89PNG\r\n\x1a\n" + bytes(16)

    def response(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/failure":
            raise httpx.ConnectError("unavailable", request=request)
        if request.url.path == "/large":
            return httpx.Response(200, content=png + bytes(32))
        if request.url.path == "/html":
            return httpx.Response(200, content=b"<html>error</html>")
        return httpx.Response(200, content=png)

    client_type = httpx.AsyncClient
    monkeypatch.setattr(chart_renderer, "MAX_AVATAR_BYTES", 32)
    monkeypatch.setattr(
        chart_renderer.httpx,
        "AsyncClient",
        lambda **kwargs: client_type(transport=httpx.MockTransport(response), **kwargs),
    )
    urls = [
        f"https://example.com/{path}" for path in ("ok", "failure", "large", "html")
    ]
    avatars = await chart_renderer._load_avatars(
        [*urls, urls[0], "file:///private.png", None]
    )
    assert avatars[urls[0]].startswith("data:image/png;base64,")
    assert all(avatars[url] == "" for url in urls[1:])
    assert avatars["file:///private.png"] == ""
    assert sorted(requested) == ["/failure", "/html", "/large", "/ok"]
