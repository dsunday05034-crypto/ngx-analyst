from typing import Dict, Any

class FundamentalAnalyzer:
    def analyze(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pe_ratio = data.get("pe_ratio", 0)
        eps = data.get("eps", 0)
        div_yield = data.get("dividend_yield", 0)
        market_cap = data.get("market_cap", 0)
        sector = data.get("sector", "Unknown")
        
        score = 50
        
        # P/E Assessment
        pe_assessment = "Neutral"
        if 0 < pe_ratio < 10:
            pe_assessment = "Undervalued"
            score += 15
        elif 10 <= pe_ratio <= 15:
            pe_assessment = "Fair Value"
            score += 5
        elif pe_ratio > 15:
            pe_assessment = "Overvalued"
            score -= 10
            
        # Dividend Analysis
        div_analysis = "Low"
        if div_yield > 8:
            div_analysis = "High Yield"
            score += 15
        elif 4 <= div_yield <= 8:
            div_analysis = "Moderate"
            score += 5
            
        # EPS Trend
        eps_trend = "Positive" if eps > 0 else "Negative"
        if eps > 5:
            score += 10
        elif eps < 0:
            score -= 15
            
        # Market Cap Category (in Naira)
        cap_category = "Small Cap"
        if market_cap > 1000e9:  # > 1 Trillion Naira
            cap_category = "Large Cap"
            score += 10
        elif market_cap > 100e9:
            cap_category = "Mid Cap"
            score += 5
            
        score = max(0, min(100, score))
        if eps < 0:
            score = min(score, 38)
        
        return {
            "pe_assessment": pe_assessment,
            "eps_trend": eps_trend,
            "dividend_analysis": div_analysis,
            "market_cap_category": cap_category,
            "score": score
        }
