"""
Dip Safety & Falling Knife Detection Engine
Enforces the Golden Rule of Dips:
"Only buy the dip on high-quality, profitable companies. Never buy a dip if a company
is crashing due to a real business disaster, fraud, or disappearing profits (catching a falling knife)."
"""

from typing import Dict, Any, Optional

class DipSafetyAnalyzer:
    """
    Evaluates whether a stock's current price drop/pullback represents a high-probability
    'Quality Dip' on a profitable business or a dangerous 'Falling Knife' destined for further losses.
    """

    @staticmethod
    def evaluate(
        company_info: Dict[str, Any],
        price_info: Dict[str, Any],
        technical_analysis: Optional[Dict[str, Any]] = None,
        fundamental_analysis: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        tech = technical_analysis or {}
        fund = fundamental_analysis or {}

        # 1. Extract Fundamental Health Metrics
        eps = float(company_info.get("eps", 0) or 0)
        pe_ratio = float(company_info.get("pe_ratio", 0) or 0)
        div_yield = float(company_info.get("dividend_yield", 0) or 0)
        fund_score = float(fund.get("score", 50) or 50)

        # 2. Extract Price & Momentum Metrics
        change_24h = float(price_info.get("change", 0) or 0)
        current_price = float(price_info.get("price", 0) or 0)
        rsi_val = float(tech.get("rsi", {}).get("value", 50) or 50) if tech.get("rsi") else 50.0
        ma_info = tech.get("moving_averages", {})
        sma20 = float(ma_info.get("sma20", 0) or 0) if ma_info.get("sma20") not in [None, "N/A"] else 0

        # 3. Detect if the stock is actually in a "Dip" or Pullback
        # A dip occurs if 24h change is negative, RSI is pulling back (< 48), or price is below 20-day SMA
        is_dipping = (
            change_24h < -0.3 or 
            rsi_val < 48.0 or 
            (sma20 > 0 and current_price < sma20)
        )

        # 4. Assess Quality vs Falling Knife
        # Condition A: Severe Falling Knife Flags
        has_negative_eps = (eps < 0)
        has_critical_fund_score = (fund_score < 42)
        has_distressed_pe = (pe_ratio < 0 or pe_ratio > 35)

        is_falling_knife = has_negative_eps or has_critical_fund_score or (has_distressed_pe and is_dipping and fund_score < 50)

        # Condition B: High Quality Blue-Chip / Profitable Compounder
        is_high_quality = (
            eps > 0 and 
            fund_score >= 58 and 
            (div_yield >= 3.5 or fund_score >= 70) and 
            (0 < pe_ratio <= 22 or pe_ratio == 0)
        )

        if not is_dipping and not is_falling_knife:
            # Stock is trending upward / momentum rally
            status = "NO_DIP_RALLY"
            badge = "🚀 Momentum Rally (No Dip Active)"
            safety_level = "NO_DIP"
            badge_color = "blue"
            headline = "Stock is Trading at Highs — No Dip Active"
            explanation = (
                f"The stock is currently trading with positive momentum (24h: {change_24h:+.2f}%, RSI: {rsi_val:.1f}). "
                "There is no price pullback today. Per the Golden Rule, avoid chasing prices near short-term resistance; "
                "patience pays to wait for a healthy pullback to support before deploying fresh capital."
            )
            action_plan = "Add to Bamboo Watchlist. Wait for a natural pullback or consolidation before buying."
            knife_risk_score = 15  # Low knife risk

        elif is_falling_knife:
            # DANGER: Falling Knife Warning!
            status = "FALLING_KNIFE"
            badge = "🛑 Falling Knife Warning (High Risk)"
            safety_level = "DANGER"
            badge_color = "red"
            headline = "CRITICAL WARNING: High Risk of Catching a Falling Knife"
            
            reasons = []
            if has_negative_eps:
                reasons.append(f"Negative/Eroded Earnings (EPS: ₦{eps:.2f})")
            if has_critical_fund_score:
                reasons.append(f"Weak Fundamental Health ({fund_score:.0f}/100)")
            if has_distressed_pe:
                reasons.append(f"Distressed Valuation Multiple (P/E: {pe_ratio:.1f}x)")
            
            reasons_str = ", ".join(reasons) if reasons else "Deteriorating financial profile"
            
            explanation = (
                f"DO NOT BUY THIS DIP. This stock is experiencing price decline backed by genuine fundamental weakness: {reasons_str}. "
                "The Golden Rule warns that buying 'cheap' stocks without verified earnings power often results in severe capital destruction. "
                "The selloff is driven by business trouble, not temporary market discount."
            )
            action_plan = "Stay away or enforce strict stop-loss. Do not average down on Bamboo until audited profits recover."
            knife_risk_score = 90  # Critical knife risk

        elif is_high_quality:
            # SAFE: High Quality Dip Opportunity
            status = "QUALITY_DIP"
            badge = "💎 High-Quality Dip (Safe Accumulation)"
            safety_level = "SAFE_BUY"
            badge_color = "emerald"
            headline = "Approved by Golden Rule: Quality Pullback on a Solid Business"
            explanation = (
                f"This pullback is a textbook Quality Dip. The company maintains strong fundamental health ({fund_score:.0f}/100), "
                f"verified positive profitability (EPS: ₦{eps:.2f}), and an attractive dividend yield ({div_yield:.1f}%). "
                "Recent price softness reflects general market fluctuation or short-term profit taking, rather than underlying insolvency."
            )
            action_plan = "Safe to accumulate in tranches via Bamboo. Reinvest dividends to compound long-term returns."
            knife_risk_score = 10  # Very safe

        else:
            # CAUTION: Speculative Dip
            status = "SPECULATIVE_DIP"
            badge = "⚠️ Speculative Dip (Wait for Support)"
            safety_level = "CAUTION"
            badge_color = "amber"
            headline = "Moderate Risk: Average Fundamentals on Discount"
            explanation = (
                f"The stock is discounted, but financial metrics are moderate (Fundamental Score: {fund_score:.0f}/100, EPS: ₦{eps:.2f}). "
                "While not an outright falling knife, the margin of safety is thin. The company lacks the fortress balance sheet of top blue chips."
            )
            action_plan = "Exercise patience. Wait for selling volume to dry up and a confirmed green bounce candle before entering."
            knife_risk_score = 55  # Medium knife risk

        return {
            "status": status,
            "badge": badge,
            "safety_level": safety_level,
            "badge_color": badge_color,
            "headline": headline,
            "explanation": explanation,
            "action_plan": action_plan,
            "knife_risk_score": knife_risk_score,
            "is_falling_knife": (status == "FALLING_KNIFE"),
            "is_quality_dip": (status == "QUALITY_DIP")
        }
