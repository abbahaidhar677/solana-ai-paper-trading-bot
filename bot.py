
import json
import os
import time
import requests
from datetime import datetime, timezone

DATA_FILE = "paper_data.json"
INITIAL_BALANCE = 1000.0
TRADE_AMOUNT = 25.0
SCAN_INTERVAL = 60

DEXSCREENER_API = "https://api.dexscreener.com/token-profiles/latest/v1"


def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as file:
            return json.load(file)

    return {
        "balance": INITIAL_BALANCE,
        "trades": [],
        "positions": {},
        "last_scan": None
    }


def save_data(data):
    with open(DATA_FILE, "w") as file:
        json.dump(data, file, indent=4)


def get_tokens():
    try:
        response = requests.get(DEXSCREENER_API, timeout=20)
        response.raise_for_status()

        tokens = response.json()
        return [
            token for token in tokens
            if token.get("chainId") == "solana"
            and token.get("tokenAddress")
        ]

    except requests.RequestException as error:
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
            if pair.get("chainId") == "solana"
            and pair.get("priceUsd")
            and pair.get("liquidity", {}).get("usd", 0) >= 10000
        ]

        if not pairs:
            return None

        pair = max(
            pairs,
            key=lambda item: item.get("liquidity", {}).get("usd", 0)
        )

        price = float(pair["priceUsd"])
        liquidity = float(pair["liquidity"]["usd"])
        volume = float(pair.get("volume", {}).get("h24", 0))
        change = float(pair.get("priceChange", {}).get("h24", 0))

        score = 0

        if liquidity >= 25000:
            score += 2

        if volume >= 10000:
            score += 2

        if change > 0:
            score += 1

        return {
            "address": address,
            "symbol": pair.get("baseToken", {}).get("symbol", "UNKNOWN"),
            "price": price,
            "liquidity": liquidity,
            "volume": volume,
            "change": change,
            "score": score
        }

    except (requests.RequestException, ValueError, TypeError):
        return None


def buy_token(data, token):
    address = token["address"]

    if address in data["positions"]:
        return

    if data["balance"] < TRADE_AMOUNT:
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
        "time": datetime.now(timezone.utc).isoformat(),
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
            continue

        position = data["positions"][address]
        entry = position["entry_price"]
        change = ((token["price"] - entry) / entry) * 100

        if change >= 15 or change <= -8:
            value = position["quantity"] * token["price"]
            profit = value - position["invested"]

            data["balance"] += value

            data["trades"].append({
                "time": datetime.now(timezone.utc).isoformat(),
                "symbol": position["symbol"],
                "action": "SELL",
                "price": token["price"],
                "profit": round(profit, 4)
            })

            del data["positions"][address]

            print("PAPER SELL:", token["symbol"], "P/L:", round(profit, 2))


def run_once():
    data = load_data()

    print("\n================================")
    print(" SOLANA AI PAPER TRADING BOT")
    print("================================")
    print("Balance:", round(data["balance"], 2))
    print("Open positions:", len(data["positions"]))

    check_positions(data)

    tokens = get_tokens()
    print("Solana tokens discovered:", len(tokens))

    for item in tokens[:30]:
        address = item["tokenAddress"]
        token = analyze_token(address)

        if not token:
            continue

        print(
            token["symbol"],
            "| Score:", token["score"],
            "| Change:", token["change"], "%"
        )

        if token["score"] >= 4:
            buy_token(data, token)

        time.sleep(0.2)

    data["last_scan"] = datetime.now(timezone.utc).isoformat()
    save_data(data)

    print("Scan completed.")
    print("Balance:", round(data["balance"], 2))


if __name__ == "__main__":
    run_once()
