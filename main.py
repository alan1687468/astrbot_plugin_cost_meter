"""花多少钱了：按 provider_stats 里的真实 token 用量算钱。

只读数据库，不改任何东西。算不出来就安静地不吭声。
"""

import asyncio
import datetime
import json
import os
import sqlite3

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

PLUGIN_NAME = "astrbot_plugin_cost_meter"
DEFAULT_PRICES = {
    "deepseek-flash": {"input": 2.0, "cached": 0.2, "output": 3.0},
    "default": {"input": 2.0, "cached": 0.2, "output": 3.0},
}
STATE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".cost_meter_state.json"
)


def _candidates_db():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", ".."))
    return [
        os.path.join(root, "data_v4.db"),
        os.path.join(root, "data", "data_v4.db"),
        r"D:\bots\dafeiyu\AstrBotBot\data\data_v4.db",
    ]


def _load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except Exception:
        pass


def _money(x: float) -> str:
    if x >= 10:
        return "%.0f" % x
    return ("%.2f" % x).rstrip("0").rstrip(".")


@register(
    PLUGIN_NAME,
    "徐知鱼",
    "按真实 token 用量算每天/每月花了多少钱",
    "1.0.0",
)
class CostMeter(Star):
    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self._task = None
        self._db = ""
        for p in _candidates_db():
            if os.path.exists(p):
                try:
                    with sqlite3.connect(p, timeout=3) as c:
                        c.execute("select 1 from provider_stats limit 1").fetchall()
                    self._db = p
                    break
                except Exception:
                    continue

    # ---------- 配置 ----------
    def _cfg(self, key, default):
        try:
            v = self.config.get(key, default)
        except Exception:
            return default
        return default if v is None else v

    def _prices(self) -> dict:
        raw = self._cfg("prices", "")
        try:
            data = json.loads(raw) if isinstance(raw, str) and raw.strip() else {}
            if not isinstance(data, dict) or not data:
                raise ValueError
            return data
        except Exception:
            return DEFAULT_PRICES

    def _price_for(self, model: str, prices: dict) -> dict:
        m = (model or "").lower()
        if m in prices:
            return prices[m]
        for k, v in prices.items():
            if k != "default" and k and k.lower() in m:
                return v
        return prices.get("default", DEFAULT_PRICES["default"])

    # ---------- 统计 ----------
    def _cost_rows(self, start_ts: float):
        """返回 (总金额, 次数, 按天聚合 dict)"""
        if not self._db:
            raise RuntimeError("找不到 data_v4.db")
        prices = self._prices()
        rows = []
        with sqlite3.connect(self._db, timeout=5) as c:
            cur = c.execute(
                "select start_time, provider_model, token_input_other,"
                " token_input_cached, token_output from provider_stats"
                " where start_time >= ?",
                (start_ts,),
            )
            rows = cur.fetchall()
        total = 0.0
        per_day = {}
        for ts, model, inp, cached, out in rows:
            p = self._price_for(model, prices)
            cost = (
                (inp or 0) * float(p.get("input", 2.0))
                + (cached or 0) * float(p.get("cached", 0.2))
                + (out or 0) * float(p.get("output", 3.0))
            ) / 1_000_000.0
            total += cost
            try:
                day = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            except Exception:
                continue
            per_day[day] = per_day.get(day, 0.0) + cost
        return total, len(rows), per_day

    def _day_start(self) -> float:
        now = datetime.datetime.now()
        return datetime.datetime(now.year, now.month, now.day).timestamp()

    def _month_start(self) -> float:
        now = datetime.datetime.now()
        return datetime.datetime(now.year, now.month, 1).timestamp()

    def today_cost(self):
        return self._cost_rows(self._day_start())[0]

    def summary_text(self) -> str:
        try:
            t_total, t_n, _ = self._cost_rows(self._day_start())
            m_total, m_n, per_day = self._cost_rows(self._month_start())
        except Exception as e:
            logger.warning("[cost_meter] 统计失败: %s", e)
            return "账本翻不出来…数据库没找着喵。"
        budget = float(self._cfg("daily_budget_cny", 10.0))
        days = max(1, len(per_day))
        avg = m_total / days
        left = budget - t_total
        line1 = "今天 ¥%s（%d 次），预算 ¥%s" % (
            _money(t_total),
            t_n,
            _money(budget),
        )
        if left >= 0:
            line2 = "还够花 ¥%s" % _money(left)
        else:
            line2 = "超了 ¥%s，我收着点" % _money(-left)
        line3 = "这月 ¥%s，日均 ¥%s" % (_money(m_total), _money(avg))
        return line1 + "\n" + line2 + "\n" + line3

    # ---------- 命令 ----------
    @filter.command("花费", alias={"花了多少", "多少钱了", "查花费"})
    async def cmd_cost(self, event: AstrMessageEvent):
        yield event.plain_result(self.summary_text())

    @filter.command("月花费", alias={"本月花费", "这月花了多少"})
    async def cmd_month(self, event: AstrMessageEvent):
        try:
            m_total, m_n, per_day = self._cost_rows(self._month_start())
        except Exception as e:
            logger.warning("[cost_meter] 月统计失败: %s", e)
            yield event.plain_result("账本翻不出来…数据库没找着喵。")
            return
        days = max(1, len(per_day))
        head = "本月 ¥%s（%d 次，%d 天）" % (_money(m_total), m_n, days)
        top = sorted(per_day.items(), key=lambda kv: kv[1], reverse=True)[:3]
        detail = "最贵几天：" + "、".join("%s ¥%s" % (d[5:], _money(v)) for d, v in top)
        yield event.plain_result(head + "\n" + detail)

    @filter.llm_tool(name="get_spending")
    async def tool_spending(self, event: AstrMessageEvent) -> str:
        """查询本机 AI 花了多少钱。爸爸问“今天花了多少/这月花了多少”时调用。

        Returns:
            今天的金额、预算余额、本月合计，简短中文。
        """
        return self.summary_text().replace("\n", "；")

    # ---------- 预算提醒 ----------
    async def initialize(self):
        if not self._cfg("enabled", True):
            return
        if not self._db:
            logger.warning("[cost_meter] 没找到 data_v4.db，花费统计不生效")
            return
        self._task = asyncio.create_task(self._watch_loop())
        logger.info("[cost_meter] 账本已开，db=%s", self._db)

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _watch_loop(self):
        interval = max(5, int(self._cfg("check_interval_minutes", 15))) * 60
        while True:
            try:
                await asyncio.sleep(interval)
                await self._check_budget()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.warning("[cost_meter] 预算检查出错: %s", e)

    async def _check_budget(self):
        budget = float(self._cfg("daily_budget_cny", 10.0))
        ratio = float(self._cfg("warn_ratio", 0.8))
        if budget <= 0:
            return
        spent = self.today_cost()
        today = datetime.date.today().isoformat()
        state = _load_state()
        if state.get("date") != today:
            state = {"date": today, "warned": False, "over": False}
        umo = str(self._cfg("alert_umo", "")).strip()
        if not umo:
            return
        msg = ""
        if spent >= budget and not state.get("over"):
            msg = "爸爸，今天花超了，已经 ¥%s，预算 ¥%s。我不乱说话了喵。" % (
                _money(spent),
                _money(budget),
            )
            state["over"] = True
        elif spent >= budget * ratio and not state.get("warned"):
            msg = "爸爸，今天已经花到 ¥%s 了，预算 ¥%s。" % (
                _money(spent),
                _money(budget),
            )
            state["warned"] = True
        _save_state(state)
        if not msg:
            return
        try:
            from astrbot.api.message_components import Plain
            from astrbot.api.platform import MessageType

            chain = [Plain(msg)]
            try:
                from astrbot.core.message.message_event_result import MessageChain

                chain = MessageChain().message(msg)
            except Exception:
                pass
            session = umo
            if session.count(":") < 2:
                session = "大肥鱼:FriendMessage:" + session
            await self.context.send_message(session, chain)
        except Exception as e:
            logger.warning("[cost_meter] 提醒发送失败: %s", e)
