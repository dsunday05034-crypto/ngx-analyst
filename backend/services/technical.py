import pandas as pd
import ta
from typing import Dict, Any

class TechnicalAnalyzer:
    def calculate_rsi(self, df: pd.DataFrame, period: int = 14) -> Dict[str, Any]:
        rsi_indicator = ta.momentum.RSIIndicator(close=df["close"], window=period)
        rsi_val = rsi_indicator.rsi().iloc[-1]
        
        if pd.isna(rsi_val):
            return {"value": None, "signal": "neutral"}
            
        signal = "neutral"
        if rsi_val > 70:
            signal = "overbought"
        elif rsi_val < 30:
            signal = "oversold"
            
        return {"value": float(rsi_val), "signal": signal}

    def calculate_macd(self, df: pd.DataFrame) -> Dict[str, Any]:
        macd_indicator = ta.trend.MACD(close=df["close"])
        macd_line = macd_indicator.macd().iloc[-1]
        signal_line = macd_indicator.macd_signal().iloc[-1]
        histogram = macd_indicator.macd_diff().iloc[-1]
        
        signal = "neutral"
        if pd.notna(histogram):
            if histogram > 0:
                signal = "bullish"
            elif histogram < 0:
                signal = "bearish"
                
        return {
            "macd_line": float(macd_line) if pd.notna(macd_line) else None,
            "signal_line": float(signal_line) if pd.notna(signal_line) else None,
            "histogram": float(histogram) if pd.notna(histogram) else None,
            "signal": signal
        }

    def calculate_moving_averages(self, df: pd.DataFrame) -> Dict[str, Any]:
        close = df["close"].iloc[-1]
        sma20 = df["close"].rolling(window=20).mean().iloc[-1]
        sma50 = df["close"].rolling(window=50).mean().iloc[-1]
        sma200 = df["close"].rolling(window=200).mean().iloc[-1]
        ema20 = df["close"].ewm(span=20, adjust=False).mean().iloc[-1]
        
        signal = "neutral"
        if pd.notna(sma20) and pd.notna(sma50):
            if sma20 > sma50 and close > sma20:
                signal = "bullish"
            elif sma20 < sma50 and close < sma20:
                signal = "bearish"
                
        return {
            "sma20": float(sma20) if pd.notna(sma20) else None,
            "sma50": float(sma50) if pd.notna(sma50) else None,
            "sma200": float(sma200) if pd.notna(sma200) else None,
            "ema20": float(ema20) if pd.notna(ema20) else None,
            "signal": signal
        }

    def calculate_bollinger_bands(self, df: pd.DataFrame) -> Dict[str, Any]:
        indicator_bb = ta.volatility.BollingerBands(close=df["close"], window=20, window_dev=2)
        upper = indicator_bb.bollinger_hband().iloc[-1]
        middle = indicator_bb.bollinger_mavg().iloc[-1]
        lower = indicator_bb.bollinger_lband().iloc[-1]
        close = df["close"].iloc[-1]
        
        signal = "neutral"
        if pd.notna(upper) and pd.notna(lower):
            if close > upper:
                signal = "overbought"
            elif close < lower:
                signal = "oversold"
                
        return {
            "upper": float(upper) if pd.notna(upper) else None,
            "middle": float(middle) if pd.notna(middle) else None,
            "lower": float(lower) if pd.notna(lower) else None,
            "signal": signal
        }

    def get_full_analysis(self, df: pd.DataFrame) -> Dict[str, Any]:
        if len(df) < 200:
            # Need sufficient data
            pass
            
        rsi = self.calculate_rsi(df)
        macd = self.calculate_macd(df)
        ma = self.calculate_moving_averages(df)
        bb = self.calculate_bollinger_bands(df)
        
        # Calculate a basic score (0-100)
        score = 50
        
        if rsi["signal"] == "oversold": score += 10
        elif rsi["signal"] == "overbought": score -= 10
        
        if macd["signal"] == "bullish": score += 15
        elif macd["signal"] == "bearish": score -= 15
        
        if ma["signal"] == "bullish": score += 15
        elif ma["signal"] == "bearish": score -= 15
        
        if bb["signal"] == "oversold": score += 10
        elif bb["signal"] == "overbought": score -= 10
        
        score = max(0, min(100, score))
        
        return {
            "rsi": rsi,
            "macd": macd,
            "moving_averages": ma,
            "bollinger_bands": bb,
            "score": score
        }
