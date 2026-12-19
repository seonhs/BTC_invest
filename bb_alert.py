import os
import time
import statistics as st
import requests

base_url = "https://api.coinone.co.kr/public/v2/"
headers = {"accept": "application/json"}

QUOTE, TARGET = "KRW", "BTC" # 원화, 비트코인
INTERVAL, INTERVAL_MS = "4h", 4 * 60 * 60 * 1000

# 볼린저밴더 설정
PERIOD, NUM_STD = 20, 2.00 # 기간, 표준편차

# 알람 설정
POLL_SEC = 60*4          # 현재가 확인 주기
BAND_REFRESH_SEC = 60*5   # 밴드 재계산 주기
COOLDOWN_SEC = 4 * 60 * 60  # 같은 방향 알람 최소 간격

# 알람보낼 메신저 API
# TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
# TG_CHAT = os.getenv("TELEGRAM_CHAT_ID")

def get_json(path, params=None):
    """코인원 API 호출 후 토근 검증 및 JSON 반환"""
    url = base_url+path
    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()
    if data.get("result") != "success":
        raise RuntimeError(f"코인원 API 에러: {data.get('error_code')}")
    return data

def fetch_bands():
    """최근 20개 4시간 캔들 차드에서 종가로 볼린저 밴드 계산"""
    # https://api.coinone.co.kr/public/v2/chart/KRW/BTC?interval=4h&size=20
    response = get_json(f"chart/{QUOTE}/{TARGET}?interval={INTERVAL}&size={PERIOD + 1}")
    chart = response.get("chart")  # key: chart value: candle 정보 리스트
    # chart는 candle 정보 리스트
    # 각 candle은 timestamp, open, high, low, close, volume 등의 정보가 딕셔너리로 저장
    candle_data = []

    candles = sorted(response["chart"], key=lambda c: c["timestamp"])

    # 진행 중인 봉 제외 (timestamp가 봉 시작 시각이라고 가정)
    now_ms = int(time.time() * 1000) # 현재 시각 밀리초
    if candles and candles[-1]["timestamp"] + INTERVAL_MS > now_ms:
        candles = candles[:-1]
    candles = candles[-PERIOD:]
    if len(candles) < PERIOD:
        raise RuntimeError(f"캔들 부족: {len(candles)}개")

    closes = [float(c["close"]) for c in candles]
    ma = st.mean(closes)
    sd = st.pstdev(closes)  # 모표준편차 (볼린저 밴드 표준 방식)
    return ma, ma + NUM_STD * sd, ma - NUM_STD * sd


def fetch_price():
    t = get_json(f"ticker_new/{QUOTE}/{TARGET}")["tickers"][0]
    return float(t["last"])


# def notify(msg):
#     # 텔레그램 알람 전송
#     print(msg, flush=True)
#     if TG_TOKEN and TG_CHAT:
#         try:
#             requests.post(
#                 f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
#                 data={"chat_id": TG_CHAT, "text": msg}, timeout=10)
#         except requests.RequestException as e:
#             print(f"텔레그램 전송 실패: {e}", flush=True)

def classify(price, upper, lower):
    if price >= upper:
        return "UPPER"
    if price <= lower:
        return "LOWER"
    return "INSIDE"


def main():
    bands, last_refresh = None, 0.0
    prev_state = None
    last_alert = {"UPPER": 0.0, "LOWER": 0.0}

    while True:
        try:
            now = time.time()
            if bands is None or now - last_refresh >= BAND_REFRESH_SEC:
                bands, last_refresh = fetch_bands(), now
            ma, upper, lower = bands

            price = fetch_price()
            state = classify(price, upper, lower)

            # 시작 시점 상태는 알람 없이 기록만
            if prev_state is None:
                prev_state = state
                print(f"시작: 현재가 {price:,.0f} / 상단 {upper:,.0f} / 하단 {lower:,.0f}",
                      flush=True)
            elif state != prev_state:
                # 밴드 안 -> 밖으로 진입할 때만 알람 (연속 알람 방지)
                if state in ("UPPER", "LOWER") and now - last_alert[state] >= COOLDOWN_SEC:
                    pct_b = (price - lower) / (upper - lower) * 100
                    width = (upper - lower) / ma * 100
                    if state == "UPPER":
                        head = "🔴 상단 밴드 도달 → 매도 검토"
                    else:
                        head = "🟢 하단 밴드 도달 → 매수 검토"
                    # notify(
                    #     f"{head}\n"
                    #     f"[{QUOTE}/{TARGET} {INTERVAL} BB({PERIOD}, {NUM_STD:.2f})]\n"
                    #     f"현재가: {price:,.0f}\n"
                    #     f"상단: {upper:,.0f} / 중심: {ma:,.0f} / 하단: {lower:,.0f}\n"
                    #     f"%B: {pct_b:.1f}% / 밴드폭: {width:.2f}%"
                    # )
                    last_alert[state] = now
                prev_state = state

        except Exception as e:  # 네트워크/API 오류 시 계속 동작
            print(f"오류: {e}", flush=True)

        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()