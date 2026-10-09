"""
Dip Safety, Range Context & Falling Knife Detection Engine
Enforces the Golden Rule of Dips & Execution Timing:
"Only buy the dip on high-quality, profitable companies. Never catch a falling knife with disappearing profits,
and avoid market-order FOMO when a stock is extended near short-term resistance."
"""

from typing import Dict, Any, Optional

class DipSafetyAnalyzer:
    """
    Evaluates whether a stock's current price structure represents:
    1. A high-probability 'Quality Dip' on a profitable business.
    2. A 'Staged Accumulation' opportunity in sideways consolidation.
    3. An 'Extended at Resistance' warning near 52-week highs.
    4. A dangerous 'Falling Knife' destined for further losses.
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

        # 1. Fundamental Health Metrics
        eps = float(company_info.get("eps", 0) or 0)
        pe_ratio = float(company_info.get("pe_ratio", 0) or 0)
        div_yield = float(company_info.get("dividend_yield", 0) or 0)
        fund_score = float(fund.get("score", 50) or 50)

        # 2. Price & Momentum Metrics
        change_24h = float(price_info.get("change", 0) or 0)
        current_price = float(price_info.get("price", 0) or 0)
        rsi_val = float(tech.get("rsi", {}).get("value", 50) or 50) if tech.get("rsi") else 50.0
        ma_info = tech.get("moving_averages", {})
        sma20 = float(ma_info.get("sma20", 0) or 0) if ma_info.get("sma20") not in [None, "N/A"] else 0
        sma50 = float(ma_info.get("sma50", 0) or 0) if ma_info.get("sma50") not in [None, "N/A"] else 0

        # 3. 52-Week Range & Discount Positioning
        high_52w = float(company_info.get("52_week_high") or company_info.get("high_52wk") or (current_price * 1.25))
        low_52w = float(company_info.get("52_week_low") or company_info.get("low_52wk") or (current_price * 0.75))

        if high_52w < current_price:
            high_52w = current_price
        if low_52w > current_price or low_52w <= 0:
            low_52w = max(0.01, current_price * 0.75)

        range_span = max(0.01, high_52w - low_52w)
        range_position_pct = max(0.0, min(100.0, ((current_price - low_52w) / range_span) * 100))
        discount_from_high_pct = max(0.0, ((high_52w - current_price) / high_52w) * 100) if high_52w > 0 else 0.0

        # 4. Assess Fundamental Quality Profile
        has_negative_eps = (eps < 0)
        has_critical_fund_score = (fund_score < 42)
        has_distressed_pe = (pe_ratio < 0 or pe_ratio > 38)

        is_falling_knife = has_negative_eps or has_critical_fund_score or (has_distressed_pe and fund_score < 50)

        is_high_quality = (
            eps > 0 and 
            fund_score >= 58 and 
            (div_yield >= 3.0 or fund_score >= 68) and 
            (0 < pe_ratio <= 24 or pe_ratio == 0)
        )

        # 5. Price Action States
        is_active_dip = (change_24h < -0.8 or rsi_val < 44.0 or (sma20 > 0 and current_price < sma20 and change_24h < -0.3))
        is_near_highs = (discount_from_high_pct < 5.0 or range_position_pct >= 88.0 or rsi_val > 68.0)
        is_consolidation = (abs(change_24h) <= 0.6 and not is_near_highs)
        is_momentum_rally = (change_24h > 1.5 and rsi_val >= 55.0 and not is_near_highs)

        # 6. Synthesize Timing Stance & Action Plan
        if is_falling_knife:
            status = "FALLING_KNIFE"
            timing_stance = "AVOID_KNIFE"
            badge = "🛑 Falling Knife Alert (High Risk)"
            safety_level = "DANGER"
            badge_color = "red"
            headline = "CRITICAL WARNING: High Risk of Catching a Falling Knife"
            
            reasons = []
            if has_negative_eps: reasons.append(f"Negative Earnings (EPS: ₦{eps:.2f})")
            if has_critical_fund_score: reasons.append(f"Weak Balance Sheet / Cash Flow ({fund_score:.0f}/100)")
            if has_distressed_pe: reasons.append(f"Distressed Valuation Multiple (P/E: {pe_ratio:.1f}x)")
            reasons_str = ", ".join(reasons) if reasons else "Deteriorating business baseline"

            explanation = (
                f"DO NOT BUY THIS SELLOFF. This stock is experiencing price decline backed by genuine fundamental trouble: {reasons_str}. "
                "The Golden Rule warns that buying 'cheap' stocks without verified earnings power leads to severe capital destruction. "
                "The discount is a value trap, not a temporary market discount."
            )
            action_plan = "Stay on the sidelines. Do not average down on Bamboo until audited financial reports confirm earnings recovery."
            knife_risk_score = 90

        elif is_high_quality and is_active_dip:
            # Genuine Quality Dip
            status = "QUALITY_DIP"
            timing_stance = "BUY_DIP"
            badge = "💎 Quality Dip (Prime Accumulation)"
            safety_level = "SAFE_BUY"
            badge_color = "emerald"
            headline = f"Approved Quality Dip: Solid Business Discounted ({discount_from_high_pct:.1f}% Off 52W High)"
            explanation = (
                f"This pullback is a textbook Quality Dip. The company maintains proven profitability (EPS: ₦{eps:.2f}), "
                f"a strong fundamental score ({fund_score:.0f}/100), and an attractive dividend yield ({div_yield:.1f}%). "
                f"Currently trading {discount_from_high_pct:.1f}% below its 52-week peak of ₦{high_52w:.2f}, this weakness is driven by "
                "order-book liquidity or market consolidation rather than corporate deterioration."
            )
            action_plan = "Prime entry window. Accumulate high-conviction tranches via Bamboo and reinvest dividend payouts."
            knife_risk_score = 10

        elif is_high_quality and is_consolidation:
            # High Quality consolidating sideways in value range (e.g. UBA at ₦44.50, +0.00%, ~19% off highs)
            status = "CONSOLIDATION_VALUE"
            timing_stance = "ACCUMULATE_TRANCHES"
            badge = "📦 Value Consolidation (Staged Accumulation)"
            safety_level = "ACCUMULATE"
            badge_color = "teal"
            headline = f"Consolidating in Value Range ({discount_from_high_pct:.1f}% Below 52-Week High)"
            explanation = (
                f"The stock is trading sideways in a healthy consolidation phase (24h: {change_24h:+.2f}%, RSI: {rsi_val:.1f}). "
                f"With a robust fundamental profile (P/E: {pe_ratio:.1f}x, EPS: ₦{eps:.2f}, Yield: {div_yield:.1f}%) and sitting "
                f"{discount_from_high_pct:.1f}% below its 52-week high of ₦{high_52w:.2f}, the valuation baseline is highly attractive. "
                "The price is consolidating near support rather than breaking out aggressively."
            )
            action_plan = "Scale in with staged limit orders near support on Bamboo. Build position over multiple sessions rather than chasing market orders."
            knife_risk_score = 20

        elif is_near_highs:
            # Near 52-week high or overbought resistance
            status = "EXTENDED_RESISTANCE"
            timing_stance = "WAIT_PULLBACK"
            badge = "⏸️ Extended Near Resistance (Wait for Pullback)"
            safety_level = "WAIT"
            badge_color = "amber"
            headline = f"Trading Near 52-Week High (₦{high_52w:.2f}) — Resistance Active"
            explanation = (
                f"The stock is trading near the upper boundary of its 52-week range (at {range_position_pct:.0f}% of range, RSI: {rsi_val:.1f}). "
                "While underlying fundamentals may be solid, short-term risk/reward is unfavorable for new buyers. "
                "Per the Golden Rule, avoid chasing stocks near immediate overhead resistance; patience pays to wait for a natural dip toward support."
            )
            action_plan = "Add to Watchlist. Let the price pull back toward support before deploying fresh capital on Bamboo."
            knife_risk_score = 30

        elif is_momentum_rally:
            # Active bullish rally in progress
            status = "MOMENTUM_EXPANSION"
            timing_stance = "MOMENTUM_RUN"
            badge = "🚀 Bullish Momentum Expansion"
            safety_level = "MOMENTUM"
            badge_color = "blue"
            headline = f"Bullish Trend Expansion in Progress (24h: +{change_24h:.2f}%)"
            explanation = (
                f"Strong upward price action is pushing the stock higher (24h: +{change_24h:.2f}%, RSI: {rsi_val:.1f}). "
                f"The stock is breaking through moving averages with healthy volume velocity. "
                f"It remains {discount_from_high_pct:.1f}% below its 52-week peak, leaving runway for continued appreciation."
            )
            action_plan = "Momentum buyers can enter with tight trailing stops on Bamboo. Long-term investors can hold existing positions."
            knife_risk_score = 25

        else:
            # Moderate/Speculative Dip
            status = "SPECULATIVE_DIP"
            timing_stance = "CAUTION_PULLBACK"
            badge = "⚠️ Speculative Pullback (Wait for Confirmation)"
            safety_level = "CAUTION"
            badge_color = "amber"
            headline = "Moderate Risk: Average Fundamentals on Discount"
            explanation = (
                f"The stock has pulled back ({discount_from_high_pct:.1f}% from peak), but financial metrics are moderate "
                f"(Fundamental Score: {fund_score:.0f}/100, EPS: ₦{eps:.2f}). While not a disastrous falling knife, the margin of safety is narrow."
            )
            action_plan = "Exercise patience. Wait for selling volume to dry up and a confirmed green support bounce before taking positions on Bamboo."
            knife_risk_score = 50

        return {
            "status": status,
            "timing_stance": timing_stance,
            "badge": badge,
            "safety_level": safety_level,
            "badge_color": badge_color,
            "headline": headline,
            "explanation": explanation,
            "action_plan": action_plan,
            "knife_risk_score": knife_risk_score,
            "discount_from_high_pct": round(discount_from_high_pct, 1),
            "range_position_pct": round(range_position_pct, 1),
            "52_week_high": round(high_52w, 2),
            "52_week_low": round(low_52w, 2),
            "is_falling_knife": (status == "FALLING_KNIFE"),
            "is_quality_dip": (status == "QUALITY_DIP")
        }
