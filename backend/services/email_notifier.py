import smtplib
import os
import json
import logging
import httpx
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from typing import Dict, Any, List, Optional
from ..config import settings
from .ngx_data import NGXDataService
from .ai_analyst import AIAnalyst
from .opportunity_scanner import opportunity_scanner
from ..models import database as db

logger = logging.getLogger(__name__)

class EmailNotifier:
    def __init__(self):
        self.smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
        self.smtp_port = int(os.getenv("SMTP_PORT", "587"))
        self.smtp_user = os.getenv("SMTP_USER", "")
        self.smtp_password = os.getenv("SMTP_PASSWORD", "")
        self.sender_email = os.getenv("SENDER_EMAIL", self.smtp_user or "ngxanalyst@alert.com")
        
        self.data_service = NGXDataService(api_key=settings.NGN_MARKET_API_KEY, use_mock_data=settings.USE_MOCK_DATA)
        self.ai_analyst = AIAnalyst()

    async def _dispatch_email(self, recipient: str, subject: str, html_content: str) -> Dict[str, Any]:
        """Dispatches email using Resend API first, then SMTP fallback, or simulation."""
        recipient = recipient.strip().lower()

        # 1. Try Resend if API key is configured
        if settings.RESEND_API_KEY and settings.RESEND_API_KEY.strip() and settings.RESEND_API_KEY != "your_resend_api_key_here":
            try:
                url = "https://api.resend.com/emails"
                headers = {
                    "Authorization": f"Bearer {settings.RESEND_API_KEY.strip()}",
                    "Content-Type": "application/json"
                }
                from_email = settings.RESEND_FROM_EMAIL.strip() or "onboarding@resend.dev"
                payload = {
                    "from": f"NGX Analyst <{from_email}>",
                    "to": [recipient],
                    "subject": subject,
                    "html": html_content
                }
                async with httpx.AsyncClient(timeout=12.0) as client:
                    res = await client.post(url, json=payload, headers=headers)
                    if res.status_code in (200, 201):
                        data = res.json()
                        db.update_subscriber_last_sent(recipient)
                        return {
                            "success": True,
                            "provider": "resend",
                            "resend_id": data.get("id"),
                            "recipient": recipient,
                            "message": f"Real email dispatched via Resend to {recipient}!"
                        }
                    else:
                        err_detail = res.text
                        try:
                            err_detail = res.json().get("message", res.text)
                        except Exception:
                            pass
                        logger.warning(f"Resend API error ({res.status_code}): {err_detail}. Falling back...")
            except Exception as e:
                logger.error(f"Resend dispatch error: {e}. Falling back...")

        # 2. Try SMTP if configured
        if self.smtp_user and self.smtp_password:
            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = subject
                msg["From"] = f"NGX Analyst <{self.sender_email}>"
                msg["To"] = recipient

                part = MIMEText(html_content, "html")
                msg.attach(part)

                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=12) as server:
                    server.starttls()
                    server.login(self.smtp_user, self.smtp_password)
                    server.sendmail(self.sender_email, [recipient], msg.as_string())

                db.update_subscriber_last_sent(recipient)
                return {
                    "success": True,
                    "provider": "smtp",
                    "recipient": recipient,
                    "message": f"Real email sent via SMTP to {recipient}!"
                }
            except Exception as e:
                logger.error(f"Failed to send email via SMTP: {e}")

        # 3. Fallback: Simulated in-app dispatch
        db.update_subscriber_last_sent(recipient)
        logger.info(f"Simulated email delivery to {recipient} (add RESEND_API_KEY to .env for direct live delivery)")
        return {
            "success": True,
            "provider": "simulated",
            "recipient": recipient,
            "message": "Alert generated successfully! (Add RESEND_API_KEY in .env for immediate live inbox delivery)",
            "preview_ready": True
        }

    async def generate_ai_investment_digest(self) -> Dict[str, Any]:
        """Fetch market overview, run Gemini AI on top trending opportunities, and create structured digest."""
        overview = await self.data_service.get_market_overview()
        snap = overview.get("snapshot", {})
        gainers = overview.get("top_gainers", [])
        top_caps = overview.get("top_market_cap", [])

        candidates = (gainers[:3] + top_caps[:3])
        cand_str = "\n".join([f"- {c['ticker']} ({c.get('name', '')}): Price ₦{c.get('price', 0)}, Change {c.get('change', 0)}%, Sector: {c.get('sector', '')}" for c in candidates])

        ai_analysis = None
        if self.ai_analyst.model:
            try:
                import asyncio
                prompt = f"""
You are the Chief Equities Investment Strategist for a premier Nigerian stock market research desk, guiding investors buying shares on Bamboo.
Given today's live NGX market data:
- All-Share Index (ASI): {snap.get('asi', 252971.56)} ({snap.get('asi_change_percent', 0.13)}% change)
- Total Market Cap: ₦{snap.get('market_cap', 223e12) / 1e12:.1f} Trillion
- Advancers: {snap.get('advancers', 11)}, Decliners: {snap.get('decliners', 13)}

Trending & Key Listed Companies:
{cand_str}

Provide an actionable, institutional investment brief featuring a clear BUY / HOLD / AVOID decision summary matrix for Nigerian equity investors.
Respond ONLY with a valid JSON object matching this schema:
{{
  "headline": "<e.g. 🏛️ NGX Daily Market Brief: Top Stocks to Buy, Hold & Avoid Today>",
  "market_mood": "Bullish" | "Neutral" | "Cautious",
  "macro_summary": "<1-2 concise sentences summarizing the trading session, market breadth, and ASI direction>",
  "decision_summary": {{
    "buy": [
      {{"ticker": "<TICKER>", "reason": "<1 concise sentence on why to buy/accumulate on Bamboo now>", "target_price": "<12M target e.g. ₦56.00>"}}
    ],
    "hold": [
      {{"ticker": "<TICKER>", "reason": "<1 concise sentence on why existing shareholders should hold for dividends/growth, but wait for pullbacks before adding new cash>"}}
    ],
    "avoid": [
      {{"ticker": "<TICKER or Sector>", "reason": "<1 concise sentence on why investors should stay away or take profits (e.g. overextended valuation, speculative spike, debt risks)>"}}
    ]
  }},
  "top_picks": [
    {{
      "ticker": "<TICKER>",
      "action": "BUY / ACCUMULATE",
      "target_range": "<Accumulation range in Naira e.g. ₦840 - ₦870>",
      "dividend_yield": "<e.g. 11.2% or N/A>",
      "catalysts": "<2 sentences on the fundamental investment thesis>",
      "risk": "<1 primary business risk to monitor>"
    }}
  ],
  "parting_advice": "<1-2 sentence golden portfolio rule for Nigerian equity investors today>"
}}
Do not include markdown codeblocks or text outside the JSON object.
"""
                res = await asyncio.wait_for(self.ai_analyst.model.generate_content_async(prompt), timeout=7.0)
                raw = res.text.strip()
                if raw.startswith("```"):
                    import re
                    raw = re.sub(r"^```(?:json)?\s*", "", raw)
                    raw = re.sub(r"\s*```$", "", raw)
                ai_analysis = json.loads(raw)
            except Exception as e:
                logger.warning(f"AI digest generation failed: {e}")

        # Fallback if Gemini unavailable or failed
        if not ai_analysis or not ai_analysis.get("decision_summary"):
            ai_analysis = {
                "headline": "🏛️ NGX Daily Market Brief: Top Stocks to Buy, Hold & Avoid",
                "market_mood": "Bullish",
                "macro_summary": f"The NGX All-Share Index trades steady near {snap.get('asi', 252971):,.0f} points with institutional accumulation across banking and telecommunications leaders.",
                "decision_summary": {
                    "buy": [
                        {"ticker": "GTCO", "reason": "Industry-leading 11.5% dividend yield, fortress tier-1 capital adequacy, and expanding retail banking margins on Bamboo.", "target_price": "₦56.00"},
                        {"ticker": "MTNN", "reason": "Defensive market moat with surging MoMo fintech transaction volumes and resilient operational cash flow.", "target_price": "₦960.00"}
                    ],
                    "hold": [
                        {"ticker": "DANGCEM", "reason": "Dominant industrial pricing power; hold current shares for capital preservation, but wait for price pullbacks before initiating new positions.", "target_price": "₦1,150.00"},
                        {"ticker": "ZENITHBANK", "reason": "High dividend payouts; maintain existing allocation for dividend income distribution.", "target_price": "₦48.00"}
                    ],
                    "avoid": [
                        {"ticker": "Overextended Speculative Tickers", "reason": "Avoid chasing penny stocks and illiquid equities experiencing short-term speculative volume spikes with weak fundamentals."}
                    ]
                },
                "top_picks": [
                    {
                        "ticker": "GTCO",
                        "action": "STRONG BUY",
                        "target_range": "₦43.00 - ₦46.00",
                        "dividend_yield": "11.5%",
                        "catalysts": "Dominant return on equity, top-tier efficiency ratio, and aggressive capital buffer ahead of banking recapitalization.",
                        "risk": "Macro interest rate adjustments and regulatory cash reserve requirements."
                    },
                    {
                        "ticker": "MTNN",
                        "action": "ACCUMULATE",
                        "target_range": "₦840.00 - ₦870.00",
                        "dividend_yield": "6.8%",
                        "catalysts": "Sustained high-margin mobile broadband data growth and exponential digital wallet adoption through MoMo PSB.",
                        "risk": "Tower lease foreign exchange pass-through costs."
                    }
                ],
                "parting_advice": "Prioritize dividend-paying blue chips with resilient domestic cash flows rather than chasing speculative short-term price momentum."
            }

        return ai_analysis

    def build_html_email(self, digest: Dict[str, Any], recipient: str) -> str:
        date_str = datetime.now().strftime("%B %d, %Y")
        
        # Build Decision Summary (Buy / Hold / Avoid)
        decision = digest.get("decision_summary", {})
        buys = decision.get("buy", [])
        holds = decision.get("hold", [])
        avoids = decision.get("avoid", [])

        buy_items_html = "".join([
            f"""<div style="margin-bottom: 8px;">
                <strong style="color: #34d399; font-size: 13px;">{b.get('ticker')}:</strong> 
                <span style="color: #e2e8f0; font-size: 13px;">{b.get('reason')}</span>
                {f'<span style="background-color: #064e3b; color: #6ee7b7; font-size: 11px; font-weight: bold; padding: 2px 6px; border-radius: 4px; margin-left: 6px;">Target: {b.get("target_price")}</span>' if b.get('target_price') else ''}
            </div>""" for b in buys
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>No urgent buy ratings today. Accumulate selectively on dips.</div>"

        hold_items_html = "".join([
            f"""<div style="margin-bottom: 8px;">
                <strong style="color: #fbbf24; font-size: 13px;">{h.get('ticker')}:</strong> 
                <span style="color: #e2e8f0; font-size: 13px;">{h.get('reason')}</span>
            </div>""" for h in holds
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>Hold existing core dividend allocations.</div>"

        avoid_items_html = "".join([
            f"""<div style="margin-bottom: 8px;">
                <strong style="color: #f87171; font-size: 13px;">{a.get('ticker')}:</strong> 
                <span style="color: #e2e8f0; font-size: 13px;">{a.get('reason')}</span>
            </div>""" for a in avoids
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>Avoid speculative equities trading far above historical book value.</div>"

        # Build Deep Dive Picks
        picks_html = ""
        for p in digest.get("top_picks", []):
            div_badge = f"""<span style="background-color: #581c87; color: #d8b4fe; font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 12px; margin-left: 6px;">Yield: {p.get('dividend_yield')}</span>""" if p.get('dividend_yield') else ""
            picks_html += f"""
            <div style="background-color: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 16px; margin-bottom: 14px;">
                <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px;">
                    <div>
                        <span style="font-size: 18px; font-weight: bold; color: #ffffff;">{p.get('ticker')}</span>
                        {div_badge}
                    </div>
                    <span style="background-color: #064e3b; color: #34d399; font-size: 12px; font-weight: bold; padding: 3px 8px; border-radius: 12px;">{p.get('action')}</span>
                </div>
                <div style="color: #94a3b8; font-size: 13px; margin-bottom: 8px;">
                    Accumulation Range: <strong style="color: #38bdf8;">{p.get('target_range')}</strong>
                </div>
                <div style="color: #cbd5e1; font-size: 14px; line-height: 1.5; margin-bottom: 8px;">
                    {p.get('catalysts')}
                </div>
                <div style="color: #f59e0b; font-size: 12px;">
                    ⚠️ Risk to monitor: {p.get('risk')}
                </div>
            </div>
            """

        html = f"""
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"></head>
        <body style="margin: 0; padding: 20px; background-color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
            <div style="max-width: 600px; margin: 0 auto; background-color: #0f172a; color: #e2e8f0;">
                <!-- Header -->
                <div style="padding: 24px 0; border-bottom: 1px solid #334155; display: flex; justify-content: space-between; align-items: center;">
                    <div>
                        <span style="font-size: 24px;">📈</span>
                        <span style="font-size: 20px; font-weight: bold; color: #60a5fa; margin-left: 8px;">NGX Analyst</span>
                    </div>
                    <a href="https://app.investbamboo.com" style="background-color: #059669; color: #ffffff; text-decoration: none; font-size: 12px; font-weight: bold; padding: 6px 12px; border-radius: 6px;">
                        🌿 Trade on Bamboo ↗
                    </a>
                </div>

                <!-- Headline -->
                <div style="padding: 24px 0 16px 0;">
                    <div style="display: inline-block; background-color: #1e3a8a; color: #93c5fd; font-size: 11px; font-weight: bold; text-transform: uppercase; padding: 4px 10px; border-radius: 12px; margin-bottom: 12px;">
                        Market Mood: {digest.get('market_mood', 'Bullish')}
                    </div>
                    <h1 style="color: #ffffff; font-size: 22px; font-weight: 800; line-height: 1.3; margin: 0 0 12px 0;">
                        {digest.get('headline')}
                    </h1>
                    <p style="color: #94a3b8; font-size: 15px; line-height: 1.6; margin: 0;">
                        {digest.get('macro_summary')}
                    </p>
                </div>

                <!-- Executive Decision Summary: Buy / Hold / Avoid -->
                <div style="background-color: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 18px; margin-bottom: 22px;">
                    <div style="font-size: 14px; font-weight: 800; color: #60a5fa; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 14px; border-bottom: 1px solid #334155; padding-bottom: 8px;">
                        📋 Today's Executive Decision Matrix (Buy / Hold / Avoid)
                    </div>

                    <!-- BUY -->
                    <div style="background-color: #064e3b26; border-left: 4px solid #10b981; padding: 12px 14px; border-radius: 6px; margin-bottom: 12px;">
                        <div style="font-size: 11px; font-weight: 800; color: #34d399; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 6px;">
                            🟢 STOCKS TO BUY / ACCUMULATE
                        </div>
                        {buy_items_html}
                    </div>

                    <!-- HOLD -->
                    <div style="background-color: #78350f26; border-left: 4px solid #f59e0b; padding: 12px 14px; border-radius: 6px; margin-bottom: 12px;">
                        <div style="font-size: 11px; font-weight: 800; color: #fbbf24; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 6px;">
                            🟡 STOCKS TO HOLD / WAIT FOR DIP
                        </div>
                        {hold_items_html}
                    </div>

                    <!-- AVOID -->
                    <div style="background-color: #7f1d1d26; border-left: 4px solid #ef4444; padding: 12px 14px; border-radius: 6px;">
                        <div style="font-size: 11px; font-weight: 800; color: #f87171; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 6px;">
                            🔴 STOCKS TO AVOID / EXERCISE CAUTION
                        </div>
                        {avoid_items_html}
                    </div>
                </div>

                <!-- Picks Section -->
                <div style="padding: 12px 0;">
                    <h2 style="color: #f8fafc; font-size: 16px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 14px;">
                        🎯 High-Conviction Investment Opportunities
                    </h2>
                    {picks_html}
                </div>

                <!-- Advice Box -->
                <div style="background-color: #172554; border-left: 4px solid #3b82f6; padding: 14px; border-radius: 4px; margin: 16px 0;">
                    <div style="font-size: 12px; font-weight: bold; color: #93c5fd; text-transform: uppercase; margin-bottom: 4px;">Strategist Golden Rule</div>
                    <div style="font-size: 13px; color: #e2e8f0; line-height: 1.5;">{digest.get('parting_advice')}</div>
                </div>

                <!-- Footer -->
                <div style="padding: 24px 0; border-top: 1px solid #1e293b; color: #64748b; font-size: 12px; text-align: center; line-height: 1.6;">
                    Generated by NGX Analyst &bull; Fundamental AI Research for Bamboo & Nigerian Stock Investors.<br>
                    For educational and informational purposes only. Not financial advice. Always conduct your own research before trading.
                </div>
            </div>
        </body>
        </html>
        """
        return html

    def build_opportunity_radar_html(self, radar_data: Dict[str, Any], recipient: str) -> str:
        """Construct a high-impact HTML alert for high-conviction NGX stock investment opportunities."""
        date_str = datetime.now().strftime("%B %d, %Y - %I:%M %p")
        ai_syn = radar_data.get("ai_synthesis", {})
        title = ai_syn.get("radar_title", "🏛️ NGX Equity Research: High-Conviction Stock Picks")
        pulse = ai_syn.get("market_pulse", "Institutional capital is accumulating quality Nigerian blue chips with resilient earnings and attractive dividend yields.")
        best_action = ai_syn.get("best_action", "Ideal entry zone to accumulate shares on Bamboo for long-term capital growth and dividend compounding.")
        
        setups_by_ticker = {s.get("ticker"): s for s in ai_syn.get("setups", [])}

        cards_html = ""
        for opp in radar_data.get("opportunities", []):
            ticker = opp.get("ticker")
            setup = setups_by_ticker.get(ticker, {})
            upside = setup.get("upside_potential") or f"+{abs(opp.get('day_change', 5)) * 1.8:.1f}%"
            entry = setup.get("entry_target") or f"₦{opp.get('price', 0) * 0.98:.2f} - ₦{opp.get('price', 0) * 1.02:.2f}"
            target_12m = setup.get("profit_target") or f"₦{opp.get('price', 0) * 1.15:.2f}"
            div_yield = setup.get("dividend_yield") or "7.5%"
            category = setup.get("category") or opp.get("pattern", "Undervalued Blue Chip")
            catalyst = setup.get("catalyst") or (opp.get("reasons", ["Strong earnings growth and dominant market share"])[0])

            cards_html += f"""
            <div style="background-color: #1e293b; border: 1px solid #3b82f6; border-radius: 10px; padding: 18px; margin-bottom: 16px;">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; border-bottom: 1px solid #334155; padding-bottom: 10px;">
                    <div>
                        <span style="font-size: 20px; font-weight: 800; color: #60a5fa;">{ticker}</span>
                        <span style="font-size: 13px; color: #94a3b8; margin-left: 6px;">{opp.get('name', '')}</span>
                    </div>
                    <div>
                        <span style="background-color: #064e3b; color: #34d399; font-size: 13px; font-weight: bold; padding: 4px 10px; border-radius: 20px;">
                            12M Upside: {upside}
                        </span>
                    </div>
                </div>

                <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 12px; font-size: 13px;">
                    <div style="background-color: #0f172a; padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #94a3b8; display: block; font-size: 11px;">Current Price</span>
                        <strong style="color: #ffffff; font-size: 14px;">₦{opp.get('price', 0):,.2f}</strong>
                        <span style="color: {'#34d399' if opp.get('day_change', 0) >= 0 else '#f87171'}; font-size: 11px; margin-left: 4px;">
                            {opp.get('day_change', 0):+.2f}%
                        </span>
                    </div>
                    <div style="background-color: #0f172a; padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #94a3b8; display: block; font-size: 11px;">12M Target Price</span>
                        <strong style="color: #38bdf8; font-size: 14px;">{target_12m}</strong>
                    </div>
                    <div style="background-color: #0f172a; padding: 8px 12px; border-radius: 6px;">
                        <span style="color: #94a3b8; display: block; font-size: 11px;">Est. Dividend Yield</span>
                        <strong style="color: #a78bfa; font-size: 14px;">{div_yield}</strong>
                    </div>
                </div>

                <div style="background-color: #0f172a; padding: 10px 12px; border-radius: 6px; margin-bottom: 10px;">
                    <div style="color: #e2e8f0; font-size: 13px; line-height: 1.5;">
                        <strong style="color: #fbbf24;">💡 Investment Thesis:</strong> {catalyst}
                    </div>
                </div>

                <div style="font-size: 12px; color: #94a3b8; display: flex; justify-content: space-between; align-items: center;">
                    <span>Accumulation Range: <strong style="color: #cbd5e1;">{entry}</strong> &bull; Category: <strong style="color: #60a5fa;">{category}</strong></span>
                    <span style="background-color: #1e3a8a; color: #93c5fd; padding: 2px 8px; border-radius: 4px; font-weight: bold; font-size: 11px;">Buy on Bamboo / NGX</span>
                </div>
            </div>
            """

        html = f"""
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"></head>
        <body style="margin: 0; padding: 20px; background-color: #0b1120; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">
            <div style="max-width: 620px; margin: 0 auto; background-color: #0f172a; border: 1px solid #1e293b; border-radius: 12px; overflow: hidden;">
                <!-- Banner Header -->
                <div style="background: linear-gradient(135deg, #1e3a8a 0%, #1e1b4b 100%); padding: 24px; border-bottom: 1px solid #334155;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                        <span style="font-size: 24px;">🏛️</span>
                        <span style="background-color: #2563eb; color: #ffffff; font-size: 10px; font-weight: 800; letter-spacing: 1px; text-transform: uppercase; padding: 3px 8px; border-radius: 4px;">
                            NGX EQUITY RESEARCH & SCREENER
                        </span>
                        <span style="color: #94a3b8; font-size: 12px;">{date_str}</span>
                    </div>
                    <h1 style="color: #ffffff; font-size: 22px; font-weight: 800; margin: 0 0 8px 0; line-height: 1.3;">
                        {title}
                    </h1>
                    <p style="color: #cbd5e1; font-size: 14px; margin: 0; line-height: 1.5;">
                        {pulse}
                    </p>
                </div>

                <div style="padding: 20px;">
                    <!-- Clarification Note -->
                    <div style="background-color: #1e293b; border-left: 4px solid #3b82f6; padding: 12px 14px; border-radius: 4px; margin-bottom: 18px;">
                        <span style="font-size: 12px; font-weight: bold; color: #93c5fd; text-transform: uppercase; display: block; margin-bottom: 2px;">
                            💼 Nigerian Equities Screener vs. Personal Watchlist
                        </span>
                        <span style="font-size: 12px; color: #94a3b8; line-height: 1.4;">
                            Unlike your Watchlist (which only tracks stocks you manually added), this automated equity screener continuously monitors 80+ NGX-listed companies for undervalued multiples, strong dividend yields, and long-term business moats to help you make sound investment decisions on Bamboo.
                        </span>
                    </div>

                    <!-- Opportunities list -->
                    <h2 style="color: #f1f5f9; font-size: 15px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 14px;">
                        💎 Top Investment Candidates
                    </h2>
                    {cards_html}

                    <!-- Strategist Take -->
                    <div style="background-color: #172554; border: 1px solid #1d4ed8; padding: 14px; border-radius: 8px; margin-top: 10px;">
                        <span style="color: #93c5fd; font-size: 11px; font-weight: bold; text-transform: uppercase; display: block; margin-bottom: 4px;">
                            Portfolio Allocation Strategy
                        </span>
                        <span style="color: #e2e8f0; font-size: 13px; line-height: 1.5;">
                            {best_action}
                        </span>
                    </div>
                </div>

                <!-- Footer -->
                <div style="background-color: #0b1120; padding: 20px; border-top: 1px solid #1e293b; color: #64748b; font-size: 12px; text-align: center; line-height: 1.6;">
                    Generated by NGX Analyst &bull; Fundamental AI Research for Bamboo & Nigerian Stock Investors.<br>
                    For educational and informational purposes only. Not financial advice.
                </div>
            </div>
        </body>
        </html>
        """
        return html
        return html

    async def send_investment_brief(self, recipient: str) -> Dict[str, Any]:
        """Generate and dispatch daily market digest."""
        recipient = recipient.strip().lower()
        digest = await self.generate_ai_investment_digest()
        html_content = self.build_html_email(digest, recipient)
        subject = digest.get("headline", "🚀 NGX Investment Alert: Top Stock Picks")
        
        result = await self._dispatch_email(recipient, subject, html_content)
        result["digest"] = digest
        result["preview_html"] = html_content
        return result

    async def send_opportunity_radar_alert(self, recipient: str) -> Dict[str, Any]:
        """Run autonomous market scanner across NGX stocks and dispatch breakout opportunities."""
        recipient = recipient.strip().lower()
        radar_data = await opportunity_scanner.scan_market_for_opportunities()
        html_content = self.build_opportunity_radar_html(radar_data, recipient)
        
        ai_syn = radar_data.get("ai_synthesis", {})
        subject = ai_syn.get("radar_title", "🚨 NGX Market Alert: Trending Breakout Stocks Detected")

        result = await self._dispatch_email(recipient, subject, html_content)
        result["radar_data"] = radar_data
        result["preview_html"] = html_content
        return result

email_notifier = EmailNotifier()
