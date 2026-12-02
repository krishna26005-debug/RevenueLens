"""Live Demo Mode: historical event replay into a separate event store."""
import secrets
from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import ui
from components.theme import AQUA, BLUE, STATUS
from revenuelens.config import REPLAY_DIR
from revenuelens.live.paths import cleanup_old_streams, stream_path
from revenuelens.live.replay import ReplayController, ReplaySource
from revenuelens.live.store import LiveStore

ui.page_header(
    "Live demo mode",
    "Watch events flow into a dashboard",
    "Real transactions from Nov–Dec 2011 are <b>replayed</b> one by one into a separate event store, as if they "
    "were arriving now. The dashboard below reads only that store.",
    [("● REPLAY of historical 2011 transactions — not current purchases", "live"),
     ("Customer IDs pseudonymised", ""), ("Separate from the historical analytics", "")],
)


@st.cache_resource(show_spinner=False)
def replay_source() -> ReplaySource:
    return ReplaySource(REPLAY_DIR / "replay_events.parquet")


@st.cache_resource(show_spinner=False)
def _cleanup_once() -> int:
    return cleanup_old_streams()


_cleanup_once()
qp = st.query_params
if "stream" not in qp:
    qp["stream"] = secrets.token_hex(4)   # each visitor gets their own stream; the URL lets them resume it
stream = qp["stream"]
try:
    store = LiveStore(stream_path(stream))
except ValueError:
    st.error("Invalid stream name in the URL.")
    st.stop()
src = replay_source()
ctl = ReplayController(store, src)
state = store.get_state()

ui.section("Controls")
c1, c2, c3, c4, c5 = st.columns([1.1, 1.4, 1.2, 1.4, 1.1])
running = state.get("replay_status") == "running"
if c1.button("⏸ Pause" if running else "▶ Start replay", type="primary", width="stretch"):
    ctl.pause() if running else ctl.start()
    st.rerun()
speeds = {"1 min / sec": 60, "10 min / sec": 600, "1 hour / sec": 3600, "4 hours / sec": 14400}
cur_speed = float(state.get("speed", 3600))
label = next((k for k, v in speeds.items() if v == cur_speed), "1 hour / sec")
spd = c2.selectbox("Replay speed (historical time per real second)", list(speeds), index=list(speeds).index(label),
                   label_visibility="collapsed")
if speeds[spd] != cur_speed:
    ctl.set_speed(speeds[spd])
outage = c3.toggle("Simulate outage", value=state.get("simulate_outage") == "1",
                   help="Make the source unreachable. Pulls fail and are retried; no events are lost.")
if outage != (state.get("simulate_outage") == "1"):
    ctl.set_outage(outage)
if c4.button("Resend last 20 events", width="stretch", help="Redeliver already-stored events to show deduplication."):
    ins, dup = ctl.resend_recent(20)
    st.toast(f"Redelivered {ins + dup} events: {ins} inserted, {dup} rejected as duplicates.")
if c5.button("Reset stream", width="stretch"):
    ctl.reset()
    st.rerun()
st.caption(f"Stream `{stream}` — bookmark this page's URL to resume the same stream after a reload or app restart.")


def fmt_ts(s: str | None) -> str:
    if not s:
        return "—"
    return datetime.fromisoformat(s).strftime("%d %b %Y %H:%M")


def ago(s: str | None) -> str:
    if not s:
        return "never"
    secs = (datetime.now(timezone.utc) - datetime.fromisoformat(s)).total_seconds()
    return f"{secs:.0f}s ago" if secs < 120 else f"{secs / 60:.0f} min ago"


@st.fragment(run_every="2s")
def live_panel():
    res = ctl.tick()
    stt = store.get_state()
    s = store.summary()
    status = stt.get("replay_status", "paused")
    conn = stt.get("connection", "connected")
    if conn == "degraded":
        badge, color = "Degraded — retrying", STATUS["critical"]
    elif status == "running":
        badge, color = "Connected — streaming", STATUS["good"]
    elif status == "completed":
        badge, color = "Replay complete", BLUE
    else:
        badge, color = "Connected — paused", STATUS["warning"]
    st.markdown(f'<span class="rl-status"><span class="rl-dot" style="background:{color}"></span>{badge}</span>'
                f' &nbsp;·&nbsp; Source: <b>historical replay</b> (UCI Online Retail II, Nov–Dec 2011) &nbsp;·&nbsp; '
                f'Last successful refresh: <b>{ago(stt.get("last_success_at"))}</b>', unsafe_allow_html=True)
    if res.error:
        ui.callout(f"⚠ Last pull failed: {res.error}. The checkpoint was not advanced, so the next pull retries "
                   "from the same point.", "danger")
    progress = store.max_seq() / len(src)
    st.progress(min(progress, 1.0), text=f"Replay clock (historical time): {fmt_ts(res.replay_clock)} · "
                                         f"{store.max_seq():,} of {len(src):,} events delivered")
    ui.kpi_row([
        ui.kpi_card("Events stored", ui.num(s["events"]), f"{s['orders']:,} orders · {s['returns']:,} returns", kind="obs", icon="bolt", tint="aqua"),
        ui.kpi_card("Replay revenue", ui.money(s["net"]), f"gross {ui.money(s['gross'])}", kind="obs", icon="revenue", tint="aqua"),
        ui.kpi_card("Customers", ui.num(s["customers"]), "pseudonymous refs", kind="obs", icon="users", tint="aqua"),
        ui.kpi_card("Duplicates rejected", ui.num(s["duplicates_rejected"]), "same event_id resent", kind="obs", icon="shield", tint="aqua"),
        ui.kpi_card("Failed / rejected", ui.num(s["failed_pulls"]), "pulls or requests", kind="obs", icon="returns", tint="aqua"),
    ])
    ev = store.events()
    if ev.empty:
        ui.callout("No events yet. Press <b>Start replay</b> — the first orders from 1 Nov 2011 will appear within "
                   "a few seconds.")
        return
    ev["event_ts"] = pd.to_datetime(ev["event_ts"])
    a, b = st.columns([3, 2], gap="large")
    with a:
        e = ev.sort_values("event_ts")
        e["cum_net"] = e["amount"].cumsum()
        fig = go.Figure(go.Scatter(x=e.event_ts, y=e.cum_net, mode="lines", line=dict(color=BLUE, width=2),
                                   fill="tozeroy", fillcolor="rgba(37,125,224,0.08)",
                                   hovertemplate="%{x|%d %b %Y %H:%M}<br>Cumulative net £%{y:,.0f}<extra></extra>"))
        fig.update_layout(title="Cumulative replayed net revenue (by original event time)", height=300,
                          yaxis_tickprefix="£", yaxis_tickformat="~s")
        st.plotly_chart(fig, width="stretch", config={"displaylogo": False}, key="live_cum")
    with b:
        d = ev[ev.event_type == "order"].set_index("event_ts").resample("D").size().reset_index(name="orders")
        fig = go.Figure(go.Bar(x=d.event_ts, y=d.orders, width=0.8 * 86400000,
                               marker=dict(color=AQUA, cornerradius=3),
                               hovertemplate="%{x|%d %b %Y}: %{y} orders<extra></extra>"))
        fig.update_layout(title="Orders per historical day", height=300,
                          xaxis=dict(type="date", tickformat="%d %b", dtick=86400000 * (1 if len(d) <= 10 else 7),
                                     range=[d.event_ts.min() - pd.Timedelta(hours=12),
                                            d.event_ts.max() + pd.Timedelta(hours=12)]))
        st.plotly_chart(fig, width="stretch", config={"displaylogo": False}, key="live_daily")
    a, b = st.columns([3, 2], gap="large")
    with a:
        st.markdown("**Latest events**")
        show = ev.head(12)[["event_ts", "received_at", "event_type", "amount", "event_id"]].copy()
        show["received_at"] = show.received_at.str[11:19]
        st.dataframe(show, hide_index=True, width="stretch", height=300, column_config={
            "event_ts": st.column_config.DatetimeColumn("Original event time (2011)", format="D MMM YYYY HH:mm"),
            "received_at": st.column_config.TextColumn("Received (UTC)"), "event_type": "Type",
            "amount": st.column_config.NumberColumn("Amount", format="£%.2f")})
    with b:
        st.markdown("**Ingestion log**")
        log = store.ingestion_log(12)[["at", "status", "received", "inserted", "duplicates", "message"]]
        log["at"] = log["at"].str[11:19]
        st.dataframe(log, hide_index=True, width="stretch", height=300)


live_panel()

with st.expander("How the live pipeline works", expanded=False):
    st.markdown("""
**Flow:** replay feed (`data/replay/replay_events.parquet`, real Nov–Dec 2011 orders and credit notes) →
replay controller (advances a historical clock at the chosen speed) → **pull** of due events after the last
checkpoint → validation (`OrderEvent`) → **SQLite event store** (`INSERT OR IGNORE` on `event_id`) → this page,
which re-reads the store every 2 seconds.

**Reliability**
- *Duplicates*: `event_id` is the primary key, so redelivered events are counted and ignored.
- *Connection failures*: a failed pull is logged and leaves the checkpoint unchanged; the next refresh retries.
  Delivery is at-least-once and the store makes it effectively exactly-once.
- *Restarts*: stream state (clock, checkpoint, status) lives in the SQLite file, so the same stream URL resumes
  where it stopped. Catch-up after a long gap is capped to 30 seconds of replay time per refresh.

**Privacy**: customer IDs are replaced with salted one-way hashes; the salt was discarded when the feed was built.

**Webhook path (local only)**: `scripts/run_webhook.py` exposes a signed `POST /webhook` endpoint (HMAC-SHA256,
secret from an environment variable) and `scripts/replay_producer.py` sends the same events over HTTP with
retries. Open this page with `?stream=webhook` to watch them arrive. A Shopify payload mapper exists and is tested
with synthetic payloads only — no real sandbox store has been connected.

**Scope**: the inactivity model is **not** applied to this stream. It was trained and validated on the historical
dataset only and would need separate validation before being used on another store's data.
""")
ui.footer()
