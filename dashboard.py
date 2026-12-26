
import json
import os
from datetime import datetime

import streamlit as st

DATA_FILE = "paper_data.json"

st.set_page_config(
    page_title="Solana AI Trading Dashboard",
    page_icon="🚀",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background: #080d18;
    color: #ffffff;
}
[data-testid="stMetric"] {
    background: #111b2d;
    padding: 18px;
    border: 1px solid #263750;
    border-radius: 14px;
}
[data-testid="stMetricLabel"] {
    color: #ffffff !important;
}

[data-testid="stMetricValue"] {
    color: #00e59b !important;
}

[data-testid="stMetricDelta"] {
    color: #00e59b !important;
}

[data-testid="stMetric"] p {
    color: #ffffff !important;
}

h1, h2, h3 {
    color: #ffffff;
}
.live-dot {
    color: #00e59b;
    animation: pulse 1.5s infinite;
    font-weight: bold;
}
@keyframes pulse {
    0% {opacity: 1;}
    50% {opacity: 0.35;}
    100% {opacity: 1;}
}
</style>
""", unsafe_allow_html=True)


def load_data():
    if not os.path.exists(DATA_FILE):
        return {
            "balance": 1000.0,
            "trades": [],
            "positions": {},
            "last_scan": None
        }

    try:
        with open(DATA_FILE, "r") as file:
            data = json.load(file)

        data.setdefault("balance", 1000.0)
        data.setdefault("trades", [])
        data.setdefault("positions", {})
        data.setdefault("last_scan", None)

        return data

    except (json.JSONDecodeError, OSError):
        return {
            "balance": 1000.0,
            "trades": [],
            "positions": {},
            "last_scan": None
        }


data = load_data()
trades = data["trades"]
positions = data["positions"]

st.markdown(
    "<h1>🚀 SOLANA AI TRADING BOT</h1>",
    unsafe_allow_html=True
)

st.markdown(
    '<p class="live-dot">● PAPER TRADING MODE</p>',
    unsafe_allow_html=True
)

st.caption("Real market scanner | Simulated trades | No real orders")

if st.button("🔄 Refresh Dashboard"):
    st.rerun()


# Portfolio calculations
balance = float(data.get("balance", 0))
open_positions = len(positions)
total_trades = len(trades)

market_value = 0.0
invested_value = 0.0

for position in positions.values():
    quantity = float(position.get("quantity", 0))
    price = float(position.get(
        "last_price",
        position.get("entry_price", 0)
    ))
    invested = float(position.get("invested", 0))

    market_value += quantity * price
    invested_value += invested

portfolio_equity = balance + market_value
unrealized_profit = market_value - invested_value

realized_profit = sum(
    float(trade.get("profit", 0) or 0)
    for trade in trades
    if trade.get("action") == "SELL"
)
st.divider()

st.subheader("📊 Portfolio Overview")

col1, col2, col3 = st.columns(3)

col1.metric("Available Balance", f"${balance:,.2f}")
col2.metric("Open Positions", open_positions)
col3.metric("Total Trades", total_trades)

col4, col5, col6 = st.columns(3)

col4.metric("Realized P/L", f"${realized_profit:,.2f}")
col5.metric("Portfolio Equity", f"${portfolio_equity:,.2f}")
col6.metric("Unrealized P/L", f"${unrealized_profit:,.2f}")

total_buys = sum(
    1 for trade in trades
    if trade.get("action") == "BUY"
)

total_sells = sum(
    1 for trade in trades
    if trade.get("action") == "SELL"
)

st.divider()

st.subheader("📡 Bot Activity")

left, right = st.columns(2)

with left:
    st.metric("BUY Orders", total_buys)

with right:
    st.metric("SELL Orders", total_sells)

st.write("**Last Market Scan:**")

if data["last_scan"]:
    try:
        scan_time = datetime.fromisoformat(
            data["last_scan"].replace("Z", "+00:00")
        )
        st.success(scan_time.strftime("%Y-%m-%d %H:%M:%S UTC"))
    except ValueError:
        st.write(data["last_scan"])
else:
    st.warning("No market scan recorded yet.")

st.divider()

st.subheader("💼 Open Positions")

if positions:
    for address, position in positions.items():
        with st.container(border=True):
            st.markdown(
                f"### 🟢 {position.get('symbol', 'UNKNOWN')}"
            )
            st.write(
                f"Entry Price: ${position.get('entry_price', 0):,.10f}"
            )
            st.write(
                f"Invested: ${position.get('invested', 0):,.2f}"
            )
            st.write(
                f"Quantity: {position.get('quantity', 0):,.6f}"
            )
            st.caption(f"Token: {address}")
else:
    st.info("No open positions yet. Waiting for trading signals.")

st.divider()

st.subheader("📜 Trade History")

if trades:
    for trade in reversed(trades[-50:]):
        action = trade.get("action", "UNKNOWN")
        symbol = trade.get("symbol", "UNKNOWN")

        if action == "BUY":
            st.success(
                f"🟢 BUY | {symbol} | "
                f"${trade.get('amount', 0):,.2f}"
            )
        else:
            profit = float(trade.get("profit", 0))
            if profit >= 0:
                st.success(
                    f"🟢 SELL | {symbol} | Profit: ${profit:,.2f}"
                )
            else:
                st.error(
                    f"🔴 SELL | {symbol} | Loss: ${profit:,.2f}"
                )

        st.caption(
            f"Price: ${trade.get('price', 0)} | "
            f"Time: {trade.get('time', 'Unknown')}"
        )
else:
    st.info("Trade history is empty. No trades recorded yet.")

    st.divider()

    st.caption(
        "SOLANA AI PAPER TRADING BOT | "
        "Simulation only — Real trading disabled."
    )

    st.divider()

    st.subheader("📈 Trading Performance")

sell_trades = [
    trade for trade in trades
    if trade.get("action") == "SELL"
]

if sell_trades:
    cumulative_profit = 0.0
    performance = []

    for trade in sell_trades:
        cumulative_profit += float(
            trade.get("profit", 0) or 0
        )
        performance.append(cumulative_profit)

    st.line_chart({
        "Realized P/L ($)": performance
    })

    st.metric(
        "Cumulative Realized P/L",
        f"${cumulative_profit:,.2f}"
    )
else:
    st.info("Waiting for completed trades.")

st.caption("Performance data from actual paper trading history.")
