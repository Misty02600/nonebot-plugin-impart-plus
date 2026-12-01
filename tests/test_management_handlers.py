from typing import cast

import pytest
from nonebot.exception import FinishedException
from nonebot.matcher import Matcher

from .bot_test_utils import (
    FinishingMatcherStub,
    MatcherStub,
    make_ref_context,
    make_scene_ref,
    make_user_ref,
)


@pytest.mark.parametrize(
    ("enabled", "reply"),
    [
        (True, "功能已开启喵"),
        (False, "功能已禁用喵"),
    ],
)
async def test_toggle_handler_uses_uninfo_scene(
    monkeypatch: pytest.MonkeyPatch,
    enabled: bool,
    reply: str,
):
    from nonebot_plugin_uniref import SceneRef

    from nonebot_plugin_impart_plus.bot.handlers import control

    calls: list[tuple[SceneRef, bool]] = []

    async def set_scene_enabled(scene_ref: SceneRef, value: bool) -> None:
        calls.append((scene_ref, value))

    monkeypatch.setattr(control.game_app, "set_scene_enabled", set_scene_enabled)
    matcher = MatcherStub()
    await control.toggle_module(
        cast(Matcher, matcher),
        make_ref_context(scene_id="12345"),
        enabled,
    )

    assert calls == [(make_scene_ref("12345"), enabled)]
    assert matcher.messages == [reply]


async def test_help_uses_unimessage_auto_fallback():
    from nonebot_plugin_alconna import AUTO, Text, UniMessage

    from nonebot_plugin_impart_plus.bot.handlers import control

    matcher = MatcherStub()

    await control.yinpa_introduce(cast(Matcher, matcher))

    assert isinstance(matcher.raw_messages[0], UniMessage)
    assert isinstance(matcher.raw_messages[0][0], Text)
    assert matcher.options[0]["fallback"] is AUTO


@pytest.mark.parametrize(
    ("total", "status"),
    [(200.0, "已经是xnn啦"), (200.001, "快要变成女孩子啦")],
)
async def test_query_merges_xnn_state_and_daily_total(
    monkeypatch: pytest.MonkeyPatch,
    total: float,
    status: str,
) -> None:
    from nonebot_plugin_alconna import At, CommandResult, Match
    from nonebot_plugin_uninfo import Interface
    from nonebot_plugin_uniref import SceneRef, UserRef

    from nonebot_plugin_impart_plus.bot.handlers import query
    from nonebot_plugin_impart_plus.bot.matchers import IMPART_COMMAND
    from nonebot_plugin_impart_plus.impart.app import QueryOutcome, QueryOutcomeType
    from nonebot_plugin_impart_plus.impart.core import LengthState

    calls: list[tuple[SceneRef, UserRef, UserRef, bool]] = []

    async def query_user(
        scene_ref: SceneRef,
        requester_ref: UserRef,
        target_ref: UserRef,
        *,
        history: bool,
    ) -> QueryOutcome:
        calls.append((scene_ref, requester_ref, target_ref, history))
        return QueryOutcome(
            QueryOutcomeType.COMPLETED,
            length=4.0,
            win_probability=0.45678,
            state=LengthState.XNN,
            today_total=total,
        )

    monkeypatch.setattr(query.game_app, "query_user", query_user)
    monkeypatch.setattr(query, "choice", lambda _: "牛牛")
    matcher = FinishingMatcherStub()

    with pytest.raises(FinishedException):
        await query.query_user(
            cast(Matcher, matcher),
            make_ref_context(scene_id="12345"),
            CommandResult(result=IMPART_COMMAND.parse("银趴查询")),
            Match(At("user", "67890"), True),
            cast(Interface, None),
        )

    assert calls == [
        (make_scene_ref("12345"), make_user_ref(), make_user_ref("67890"), False)
    ]
    assert matcher.messages == [
        f"TA{status}！目前长度为4.0cm，目前胜率为45.678%，当日总注入量为{total}ml喵"
    ]


@pytest.mark.parametrize(
    ("mentioned", "render_fails"), [(False, False), (True, False), (True, True)]
)
async def test_history_query_appends_total_and_chart(
    monkeypatch: pytest.MonkeyPatch,
    mentioned: bool,
    render_fails: bool,
) -> None:
    from nonebot_plugin_alconna import (
        AUTO,
        At,
        CommandResult,
        Image,
        Match,
        Text,
        UniMessage,
    )
    from nonebot_plugin_uninfo import Interface, User
    from nonebot_plugin_uniref import SceneRef, UserRef

    from nonebot_plugin_impart_plus.bot.handlers import query
    from nonebot_plugin_impart_plus.bot.matchers import IMPART_COMMAND
    from nonebot_plugin_impart_plus.impart.app import QueryOutcome, QueryOutcomeType
    from nonebot_plugin_impart_plus.impart.core import LengthState

    async def query_user(
        _: SceneRef,
        __: UserRef,
        ___: UserRef,
        *,
        history: bool,
    ) -> QueryOutcome:
        assert history is True
        return QueryOutcome(
            QueryOutcomeType.COMPLETED,
            length=-2.5,
            win_probability=0.0,
            state=LengthState.GIRL,
            today_total=5.5,
            history_total=8.5,
            history={"2026-08-30": 3.0, "2026-08-31": 5.5},
        )

    user_calls: list[str] = []

    class InterfaceStub:
        async def get_user(self, user_id: str) -> User:
            user_calls.append(user_id)
            return User(
                id=user_id, nick="六个汉字昵称", avatar="https://example.com/avatar.png"
            )

    async def draw_line(
        data: dict[str, float], *, name: str, avatar_url: str | None, total: float
    ) -> bytes:
        assert data == {"2026-08-30": 3.0, "2026-08-31": 5.5}
        assert name == "六个汉字昵称"
        assert avatar_url == "https://example.com/avatar.png"
        assert total == 8.5
        if render_fails:
            raise RuntimeError("渲染失败")
        return b"png"

    monkeypatch.setattr(query.game_app, "query_user", query_user)
    monkeypatch.setattr(query.chart_renderer, "render_history", draw_line)
    matcher = FinishingMatcherStub()

    with pytest.raises(FinishedException):
        await query.query_user(
            cast(Matcher, matcher),
            make_ref_context(scene_id="12345"),
            CommandResult(result=IMPART_COMMAND.parse("银趴查询历史")),
            Match(At("user", "67890"), mentioned),
            cast(Interface, InterfaceStub()),
        )

    assert user_calls == ["67890" if mentioned else "10001"]
    pronoun = "TA" if mentioned else "你"
    assert f"{pronoun}的小学目前深度为2.5cm" in matcher.messages[0]
    assert "目前胜率为0%" in matcher.messages[0]
    assert "当日总注入量为5.5ml" in matcher.messages[0]
    assert "历史总注入量为8.5ml" in matcher.messages[0]
    assert "\n" not in matcher.messages[0]
    assert matcher.messages[0].count("喵") == 1
    if render_fails:
        assert matcher.messages[0].endswith("，图表生成失败喵")
        return
    assert isinstance(matcher.raw_messages[0], UniMessage)
    assert isinstance(matcher.raw_messages[0][0], Text)
    assert matcher.raw_messages[0][0].text.endswith("ml喵")
    assert isinstance(matcher.raw_messages[0][1], Image)
    assert matcher.options[0]["fallback"] is AUTO


async def test_query_uses_held_tier_for_title_in_retention_band(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from nonebot_plugin_alconna import At, CommandResult, Match
    from nonebot_plugin_uninfo import Interface

    from nonebot_plugin_impart_plus.bot.handlers import query
    from nonebot_plugin_impart_plus.bot.matchers import IMPART_COMMAND
    from nonebot_plugin_impart_plus.impart.app import QueryOutcome, QueryOutcomeType
    from nonebot_plugin_impart_plus.impart.core import classify_length

    for tier, length, positive, negative in (
        (1, 27, "日耀の柱", "虛空の眼"),
        (2, 310, "贯星长枪", "世界大穴"),
        (3, 1020, "牛々の神", "深淵の主"),
    ):
        for sign, title in ((1, positive), (-1, negative)):
            outcome = QueryOutcome(
                QueryOutcomeType.COMPLETED,
                length=sign * length,
                challenge_tier=tier,
                state=classify_length(sign * length, challenge_tier=tier),
            )
            monkeypatch.setattr(
                query.game_app, "query_user", AsyncMock(return_value=outcome)
            )
            matcher = FinishingMatcherStub()
            with pytest.raises(FinishedException):
                await query.query_user(
                    cast(Matcher, matcher),
                    make_ref_context(),
                    CommandResult(result=IMPART_COMMAND.parse("银趴查询")),
                    Match(At("user", "unused"), False),
                    cast(Interface, None),
                )
            assert title in matcher.messages[0]
            leading, title_line, body = matcher.messages[0].split("\n")
            assert leading == ""
            assert title in title_line
            assert body.startswith("你的")
            assert matcher.messages[0].count("喵") == 1
            assert matcher.messages[0].endswith("喵")


@pytest.mark.parametrize(
    ("total", "self_index", "render_fails"),
    [(32, 11, False), (7, 3, False), (32, 11, True)],
)
async def test_rank_uses_uninfo_user_directory(
    monkeypatch: pytest.MonkeyPatch,
    total: int,
    self_index: int,
    render_fails: bool,
):
    from nonebot_plugin_uninfo import Interface, User
    from nonebot_plugin_uniref import SceneRef, UserRef

    from nonebot_plugin_impart_plus.bot.handlers import records
    from nonebot_plugin_impart_plus.impart.app import (
        RankingEntry,
        RankingOutcome,
        RankingOutcomeType,
    )
    from nonebot_plugin_impart_plus.infra.chart_layout import RankEntry, select_indices

    ranking = [
        RankingEntry(make_user_ref(str(user_id)), float(total - user_id - 2))
        for user_id in range(1, total + 1)
    ]
    app_calls: list[tuple[SceneRef, UserRef]] = []
    user_calls: list[str] = []
    chart_data: list[list[RankEntry]] = []

    async def query_ranking(
        scene_ref: SceneRef,
        user_ref: UserRef,
    ) -> RankingOutcome:
        app_calls.append((scene_ref, user_ref))
        return RankingOutcome(
            RankingOutcomeType.COMPLETED,
            ranking=ranking,
            index=self_index,
        )

    class InterfaceStub:
        async def get_user(self, user_id: str) -> User:
            user_calls.append(user_id)
            if user_id == "2":
                raise RuntimeError("用户目录暂不可用")
            return User(
                id=user_id, nick="同名用户", avatar=f"https://example.com/{user_id}.png"
            )

    async def draw_bar(data: list[RankEntry]) -> bytes:
        chart_data.append(data)
        if render_fails:
            raise RuntimeError("渲染失败")
        return b"png"

    monkeypatch.setattr(records.game_app, "query_ranking", query_ranking)
    monkeypatch.setattr(records.chart_renderer, "render_ranking", draw_bar)
    matcher = FinishingMatcherStub()

    with pytest.raises(FinishedException):
        await records.jjrank(
            cast(Matcher, matcher),
            make_ref_context(scene_id="12345"),
            cast(Interface, InterfaceStub()),
        )

    assert app_calls == [(make_scene_ref("12345"), make_user_ref())]
    expected = [index + 1 for index in select_indices(total, self_index)]
    assert user_calls == [str(rank) for rank in expected]
    assert [entry.rank for entry in chart_data[0]] == expected
    assert [entry.rank for entry in chart_data[0] if entry.is_self] == [self_index + 1]
    assert chart_data[0][0].name == "同名用户"
    assert chart_data[0][-1].name == "同名用户"
    assert chart_data[0][1].name == "2"
    assert chart_data[0][1].avatar_url is None
    assert chart_data[0][0].avatar_url == "https://example.com/1.png"
    assert f"你的排名为{self_index + 1}喵" in matcher.messages[0]
    if render_fails:
        assert matcher.messages == [f"你的排名为{self_index + 1}喵\n图表生成失败"]
        return
    from nonebot_plugin_alconna import AUTO, Image, Text, UniMessage

    assert isinstance(matcher.raw_messages[0], UniMessage)
    assert isinstance(matcher.raw_messages[0][0], Image)
    assert isinstance(matcher.raw_messages[0][1], Text)
    assert matcher.options[0]["fallback"] is AUTO
