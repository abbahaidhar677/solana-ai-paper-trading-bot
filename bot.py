
import json
import os
import time
import requests
from datetime import datetime, timezone, timedelta

DATA_FILE = "paper_data.json"
INITIAL_BALANCE = 1000.0

TRADE_AMOUNT = 25.0
FEE_RATE = 0.0025

MIN_LIQUIDITY_BUY = 15000.0
MIN_VOLUME_BUY = 15000.0
MIN_TOKEN_AGE_HOURS = 6

TAKE_PROFIT = 12.0
STOP_LOSS = -6.0
DAILY_LOSS_LIMIT = 3.0

MAX_TOKENS_PER_SCAN = 30
MAX_OPEN_POSITIONS = 3
MAX_BUYS_PER_DAY = 2
MINIMUM_SCORE = 6
COOLDOWN_MINUTES = 60

DEXSCREENER_API = (
    "https://api.dexscreener.com/token-profiles/latest/v1"
)


def now():
    return datetime.now(timezone.utc).isoformat()


def today():
    return datetime.now(timezone.utc).date().isoformat()


def number(value, default=0.0):
    try:
        result = float(value)
        if result != result or abs(result) == float("inf"):
            return default
        return result
    except (ValueError, TypeError):
        return default


def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as file:
            data = json.load(file)
    else:
        data = {
            "balance": INITIAL_BALANCE,
            "trades": [],
            "positions": {},
            "last_scan": None
        }

    data.setdefault("balance", INITIAL_BALANCE)
    data.setdefault("trades", [])
    data.setdefault("positions", {})
    data.setdefault("last_scan", None)

    return data


def save_data(data):
    temp_file = DATA_FILE + ".tmp"

    with open(temp_file, "w") as file:
        json.dump(data, file, indent=4)

    os.replace(temp_file, DATA_FILE)


def get_tokens():
    try:
        response = requests.get(
            DEXSCREENER_API,
            timeout=20
        )
        response.raise_for_status()

        tokens = response.json()

        if not isinstance(tokens, list):
            return []

        found = []
        seen = set()

        for token in tokens:
            if not isinstance(token, dict):
                continue

            address = token.get("tokenAddress")

            if (
                token.get("chainId") == "solana"
                and address
                and address not in seen
            ):
                found.append(token)
                seen.add(address)

        return found

    except (requests.RequestException, ValueError) as error:
        print("Market error:", error)
        return []


def analyze_token(address):
    url = (
        "https://api.dexscreener.com/latest/dex/tokens/"
        + address
    )

    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()

        result = response.json()
        pairs = result.get("pairs") or []

        
        pairs = [
            p for p in pairs
            if isinstance(p, dict)
            and p.get("chainId") == "solana"
            and (
                (p.get("baseToken") or {}).get(
                    "address", ""
                ).lower() == address.lower()
            )
            and number(p.get("priceUsd")) > 0
        ]


        if not pairs:
            return None

        pair = max(
            pairs,
            key=lambda p: number(
                (p.get("liquidity") or {}).get("usd")
            )
        )

        liquidity = number(
            (pair.get("liquidity") or {}).get("usd")
        )

        volume = number(
            (pair.get("volume") or {}).get("h24")
        )

        changes = pair.get("priceChange") or {}
        change_h1 = number(changes.get("h1"))
        change_h24 = number(changes.get("h24"))

        transactions = pair.get("txns") or {}
        tx_h1 = transactions.get("h1") or {}
        tx_h24 = transactions.get("h24") or {}

        buys_h1 = number(tx_h1.get("buys"))
        sells_h1 = number(tx_h1.get("sells"))
        buys_h24 = number(tx_h24.get("buys"))
        sells_h24 = number(tx_h24.get("sells"))

        created = number(pair.get("pairCreatedAt"))
        age_hours = 0

        if created > 0:
            age_hours = max(
                0,
                (time.time() * 1000 - created) / 3600000
            )

        price = number(pair.get("priceUsd"))

        score = 0

        if liquidity >= MIN_LIQUIDITY_BUY:
            score += 2

        if volume >= MIN_VOLUME_BUY:
            score += 2

        if change_h1 > 0:
            score += 1

        if 0 < change_h24 <= 30:
            score += 1

        if buys_h1 > sells_h1:
            score += 1

        if buys_h24 > sells_h24:
            score += 1

        if age_hours >= MIN_TOKEN_AGE_HOURS:
            score += 1

        if liquidity > 0:
            ratio = volume / liquidity
            if 0.05 <= ratio <= 5:
                score += 1

        return {
            "address": address,
            "symbol": (pair.get("baseToken") or {}).get(
                "symbol", "UNKNOWN"
            ),
            "price": price,
            "liquidity": liquidity,
            "volume": volume,
            "change": change_h24,
            "change_h1": change_h1,
            "age_hours": age_hours,
            "score": score
        }

    except (
        requests.RequestException,
        ValueError,
        TypeError,
        AttributeError
    ):
        return None


def daily_buys(data):
    count = 0

    for trade in data["trades"]:
        if trade.get("action") != "BUY":
            continue

        try:
            trade_date = datetime.fromisoformat(
                trade["time"]
            ).date().isoformat()

            if trade_date == today():
                count += 1

        except (ValueError, TypeError, KeyError):
            continue

    return count


def portfolio_value(data):
    value = number(data["balance"])

    for position in data["positions"].values():
        quantity = number(position.get("quantity"))
        price = number(
            position.get(
                "last_price",
                position.get("entry_price", 0)
            )
        )

        value += quantity * price

    return value


def setup_daily_limit(data):
    if data.get("daily_date") != today():
        data["daily_date"] = today()
        data["daily_start_equity"] = portfolio_value(data)


def daily_loss_percent(data):
    starting = number(data.get("daily_start_equity"))

    if starting <= 0:
        return 0

    current = portfolio_value(data)

    return max(
        0,
        ((starting - current) / starting) * 100
    )



def buy_token(data, token):
    address = token["address"]
    symbol = token["symbol"]
    reasons = []

    if len(data["positions"]) >= MAX_OPEN_POSITIONS:
        reasons.append("Maximum open positions reached")

    if address in data["positions"]:
        reasons.append("Token already has an open position")

    if daily_buys(data) >= MAX_BUYS_PER_DAY:
        reasons.append("Daily BUY limit reached")

    if daily_loss_percent(data) >= DAILY_LOSS_LIMIT:
        reasons.append("Daily loss limit reached")

    cutoff = datetime.now(timezone.utc) - timedelta(
        minutes=COOLDOWN_MINUTES
    )

    for trade in reversed(data["trades"]):
        if (
            trade.get("address") == address
            and trade.get("action") == "SELL"
        ):
            try:
                sold_at = datetime.fromisoformat(
                    trade["time"]
                )

                if sold_at.tzinfo is None:
                    sold_at = sold_at.replace(
                        tzinfo=timezone.utc
                    )

                if sold_at > cutoff:
                    reasons.append("Cooldown period active")

            except (ValueError, TypeError, KeyError):
                pass

            break

    if number(data["balance"]) < TRADE_AMOUNT * (1 + FEE_RATE):
        reasons.append("Insufficient balance")

    if number(token["price"]) <= 0:
        reasons.append("Invalid token price")

    if number(token["liquidity"]) < MIN_LIQUIDITY_BUY:
        reasons.append("Liquidity below minimum")

    if number(token["volume"]) < MIN_VOLUME_BUY:
        reasons.append("Volume below minimum")

    if number(token["age_hours"]) < MIN_TOKEN_AGE_HOURS:
        reasons.append("Token age below minimum")

    if (
        number(token["change_h1"]) <= 0
        or number(token["change"]) <= 0
    ):
        reasons.append("Negative price movement")

    if number(token["score"]) < MINIMUM_SCORE:
        reasons.append("Score below minimum")

    if reasons:
        for reason in reasons:
            print(
                "BUY REJECTED:", symbol,
                "| Reason:", reason
            )
        return

    cost = TRADE_AMOUNT * (1 + FEE_RATE)
    quantity = TRADE_AMOUNT / token["price"]

    data["balance"] -= cost

    data["positions"][address] = {
        "symbol": symbol,
        "entry_price": token["price"],
        "last_price": token["price"],
        "quantity": quantity,
        "invested": cost
    }

    data["trades"].append({
        "time": now(),
        "address": address,
        "symbol": symbol,
        "action": "BUY",
        "price": token["price"],
        "amount": TRADE_AMOUNT,
        "fee": round(cost - TRADE_AMOUNT, 4)
    })

    print("PAPER BUY:", symbol)


def check_positions(data):
    for address in list(data["positions"]):
        token = analyze_token(address)

        if not token:
            print("Price unavailable:", address)
            continue

        position = data["positions"][address]

        entry = number(position.get("entry_price"))
        quantity = number(position.get("quantity"))
        invested = number(position.get("invested"))

        if entry <= 0 or quantity <= 0:
            continue

        position["last_price"] = token["price"]

        change = (
            (token["price"] - entry) / entry
        ) * 100

        print(
            "POSITION:", position["symbol"],
            "| P/L:", round(change, 2), "%"
        )

        if change >= TAKE_PROFIT or change <= STOP_LOSS:
            gross_value = quantity * token["price"]
            fee = gross_value * FEE_RATE
            proceeds = gross_value - fee
            profit = proceeds - invested

            data["balance"] += proceeds

            data["trades"].append({
                "time": now(),
                "symbol": position["symbol"],
                "address": address,
                "action": "SELL",
                "price": token["price"],
                "amount": round(proceeds, 4),
                "fee": round(fee, 4),
                "profit": round(profit, 4)
            })

            del data["positions"][address]

            print(
                "PAPER SELL:", token["symbol"],
                "| P/L:", round(profit, 2)
            )


def run_once():
    data = load_data()

    setup_daily_limit(data)

    print("\n================================")
    print(" SOLANA AI PAPER TRADING BOT V3")
    print("================================")
    print("MODE: PAPER TRADING ONLY")

    check_positions(data)

    tokens = get_tokens()

    print("Tokens discovered:", len(tokens))

    if not tokens:
        print("No tokens returned. Skipping BUY scan.")

    else:
        for item in tokens[:MAX_TOKENS_PER_SCAN]:
            address = item["tokenAddress"]

            if address in data["positions"]:
                continue

            token = analyze_token(address)

            if not token:
                continue

            print(
                token["symbol"],
                "| Score:", token["score"],
                "| Liquidity:", round(token["liquidity"], 2),
                "| Volume:", round(token["volume"], 2),
                "| Age:", round(token["age_hours"], 1),
                "| Change:", token["change"], "%"
            )

           buy_token(data, token) 

            time.sleep(0.2)

    data["last_scan"] = now()

    save_data(data)

    print("\n========== SUMMARY ==========")
    print("Balance:", round(data["balance"], 2))
    print("Portfolio equity:", round(portfolio_value(data), 2))
    print("Open positions:", len(data["positions"]))
    print("Today's BUY:", daily_buys(data))
    print("Daily loss:", round(daily_loss_percent(data), 2), "%")
    print("Total trades:", len(data["trades"]))
    print("Scan completed.")


if __name__ == "__main__":
    run_once()

           
