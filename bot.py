
import json
import os
import time
import requests
from datetime import datetime, timezone,timedelta

DATA_FILE = "paper_data.json"
INITIAL_BALANCE = 1000.0
TRADE_AMOUNT = 25.0

MIN_LIQUIDITY_BUY = 25000.0
MIN_VOLUME_BUY = 10000.0
TAKE_PROFIT = 15.0
STOP_LOSS = -8.0
MAX_TOKENS_PER_SCAN = 30
MAX_OPEN_POSITIONS = 5
COOLDOWN_MINUTES = 60
DEXSCREENER_API = "https://api.dexscreener.com/token-profiles/latest/v1"


def now():
    return datetime.now(timezone.utc).isoformat()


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

        data.setdefault("balance", INITIAL_BALANCE)
        data.setdefault("trades", [])
        data.setdefault("positions", {})
        data.setdefault("last_scan", None)
        return data

    return {
        "balance": INITIAL_BALANCE,
        "trades": [],
        "positions": {},
        "last_scan": None
    }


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
        print("Market connection error:", error)
        return []


def analyze_token(address):
    url = f"https://api.dexscreener.com/latest/dex/tokens/{address}"

    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()

        pairs = response.json().get("pairs") or []

        pairs = [
            pair for pair in pairs
            if isinstance(pair, dict)
            and pair.get("chainId") == "solana"
            and number(pair.get("priceUsd")) > 0
        ]

        if not pairs:
            return None

        pair = max(
            pairs,
            key=lambda item: number(
                item.get("liquidity", {}).get("usd")
            )
        )

        price = number(pair.get("priceUsd"))
        liquidity = number(
            pair.get("liquidity", {}).get("usd")
        )
        volume = number(
            pair.get("volume", {}).get("h24")
        )
        change = number(
            pair.get("priceChange", {}).get("h24")
        )

        score = 0

        if liquidity >= MIN_LIQUIDITY_BUY:
            score += 2

        if volume >= MIN_VOLUME_BUY:
            score += 2

        if change > 0:
            score += 1

        return {
            "address": address,
            "symbol": pair.get("baseToken", {}).get(
                "symbol", "UNKNOWN"
            ),
            "price": price,
            "liquidity": liquidity,
            "volume": volume,
            "change": change,
            "score": score
        }

    except (
        requests.RequestException,
        ValueError,
        TypeError,
        AttributeError
    ):
        return None


def buy_token(data, token):
    address = token["address"]
    if len(data["positions"]) >= MAX_OPEN_POSITIONS:
        return
    
    if address in data["positions"]:
        return
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=COOLDOWN_MINUTES)

    for trade in reversed(data["trades"]):
        if trade.get("address") == address and trade.get("action") == "SELL":
            try:
                sold_at = datetime.fromisoformat(trade["time"])
                if sold_at > cutoff:
                    return
            except (ValueError, TypeError, KeyError):
                pass
            break
    if data["balance"] < TRADE_AMOUNT:
        return

    if token["price"] <= 0:
        return

    if token["liquidity"] < MIN_LIQUIDITY_BUY:
        return

    if token["volume"] < MIN_VOLUME_BUY:
        return

    if token["score"] < 4:
        return

    quantity = TRADE_AMOUNT / token["price"]

    data["balance"] -= TRADE_AMOUNT

    data["positions"][address] = {
        "symbol": token["symbol"],
        "entry_price": token["price"],
        "quantity": quantity,
        "invested": TRADE_AMOUNT
    }

    data["trades"].append({
        "time": now(),"address": address,
        "symbol": token["symbol"],
        "action": "BUY",
        "price": token["price"],
        "amount": TRADE_AMOUNT
    })

    print("PAPER BUY:", token["symbol"])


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

        change = ((token["price"] - entry) / entry) * 100

        print(
            "POSITION:", position["symbol"],
            "| P/L:", round(change, 2), "%"
        )

        if change >= TAKE_PROFIT or change <= STOP_LOSS:
            value = quantity * token["price"]
            profit = value - invested

            data["balance"] += value

            data["trades"].append({
                "time": now(),
                "symbol": position["symbol"],"address": address,
                "action": "SELL",
                "price": token["price"],
                "amount": round(value, 4),
                "profit": round(profit, 4)
            })

            del data["positions"][address]

            print(
                "PAPER SELL:", token["symbol"],
                "| P/L:", round(profit, 2)
            )


def run_once():
    data = load_data()

    print("\n================================")
    print(" SOLANA AI PAPER TRADING BOT")
    print("================================")
    print("MODE: PAPER TRADING ONLY")
    print("Balance:", round(data["balance"], 2))
    print("Open positions:", len(data["positions"]))

    # Check existing positions first
    check_positions(data)

    # Discover Solana tokens
    tokens = get_tokens()

    print("Solana tokens discovered:", len(tokens))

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
            "| Change:", token["change"], "%"
        )

        if token["score"] >= 4:
            buy_token(data, token)

        time.sleep(0.2)

    data["last_scan"] = now()

    save_data(data)

    print("\nScan completed.")
    print("Balance:", round(data["balance"], 2))
    print("Open positions:", len(data["positions"]))
    print("Total trades:", len(data["trades"]))


if __name__ == "__main__":
    run_once()
