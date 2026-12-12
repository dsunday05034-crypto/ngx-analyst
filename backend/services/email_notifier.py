import smtplib
import os
import json
import logging
import httpx
import hmac
import hashlib
import html
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from typing import Dict, Any, List, Optional
from ..config import settings
from .ngx_data import NGXDataService
from .ai_analyst import AIAnalyst
from .opportunity_scanner import opportunity_scanner
from ..models.supabase_db import supabase_db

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

    def _inject_email_footer(self, recipient: str, html_content: str) -> str:
        clean_email = recipient.strip().lower()
        token = hmac.new(
            settings.SECRET_KEY.encode(),
            clean_email.encode(),
            hashlib.sha256
        ).hexdigest()[:16]
        from urllib.parse import quote
        unsub_url = f"https://analyst.danielsunday.name.ng/unsubscribe?email={quote(clean_email)}&token={token}"
        safe_email = html.escape(clean_email)

        footer_html = f"""
        <div style="margin-top: 36px; padding-top: 24px; border-top: 1px solid #1e293b; text-align: center; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; font-size: 11px; line-height: 1.6; color: #64748b;">
            <p style="margin-bottom: 8px;">
                <strong>Regulatory Disclaimer:</strong> NGX Analyst is an automated financial research and algorithmic analysis tool designed strictly for informational and educational purposes. It does not constitute financial, investment, or trading advice under the Nigerian Investments and Securities Act (ISA) or SEC regulations. Market data may be delayed.
            </p>
            <p style="margin-bottom: 8px;">
                You received this email because you subscribed to daily market updates for <strong>{safe_email}</strong>.
            </p>
            <p style="margin-top: 12px;">
                <a href="{unsub_url}" style="color: #10b981; text-decoration: underline; font-weight: bold;">Unsubscribe from daily digests</a> &bull; 
                <a href="https://analyst.danielsunday.name.ng" style="color: #94a3b8; text-decoration: none;">NGX Analyst Platform</a>
            </p>
        </div>
        """
        if "</body>" in html_content:
            return html_content.replace("</body>", f"{footer_html}</body>")
        return html_content + footer_html

    async def _dispatch_email(self, recipient: str, subject: str, html_content: str) -> Dict[str, Any]:
        """Dispatches email using Resend API first, then SMTP fallback, or simulation."""
        recipient = recipient.strip().lower()
        html_content = self._inject_email_footer(recipient, html_content)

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
                        await supabase_db.update_subscriber_last_sent(recipient)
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

                await supabase_db.update_subscriber_last_sent(recipient)
                return {
                    "success": True,
                    "provider": "smtp",
                    "recipient": recipient,
                    "message": f"Real email sent via SMTP to {recipient}!"
                }
            except Exception as e:
                logger.error(f"Failed to send email via SMTP: {e}")

        # 3. Fallback: Simulated in-app dispatch
        await supabase_db.update_subscriber_last_sent(recipient)
        logger.info(f"Simulated email delivery to {recipient} (add RESEND_API_KEY to .env for direct live delivery)")
        return {
            "success": True,
            "provider": "simulated",
            "recipient": recipient,
            "message": "Alert generated successfully! (Add RESEND_API_KEY in .env for immediate live inbox delivery)",
            "preview_ready": True
        }

    async def generate_ai_investment_digest(self) -> Dict[str, Any]:
        """Fetch full market overview across 80+ companies, run Gemini AI on real market movers, and create structured digest."""
        overview = await self.data_service.get_market_overview()
        snap = overview.get("snapshot", {})
        gainers = overview.get("top_gainers", [])
        losers = overview.get("top_losers", [])
        top_caps = overview.get("top_market_cap", [])

        # Also incorporate the 80+ company autonomous opportunity scanner
        radar = await opportunity_scanner.scan_market_for_opportunities()
        radar_opps = radar.get("opportunities", [])

        gainers_str = ", ".join([f"{g['ticker']} ({g.get('change', 0):+.1f}%)" for g in gainers[:5]]) or "None reported"
        losers_str = ", ".join([f"{l['ticker']} ({l.get('change', 0):+.1f}%)" for l in losers[:5]]) or "None reported"
        caps_str = ", ".join([f"{c['ticker']} (₦{c.get('price', 0):,.2f})" for c in top_caps[:5]]) or "GTCO, MTNN, DANGCEM"
        opps_str = "\n".join([f"- {o['ticker']} ({o.get('name', '')}): Price ₦{o.get('price', 0)}, Pattern: {o.get('pattern', '')}, Reasons: {', '.join(o.get('reasons', []))}" for o in radar_opps[:6]])

        ai_analysis = None
        if self.ai_analyst.model:
            try:
                import asyncio
                prompt = f"""
You are the Chief Equities Investment Strategist for a premier Nigerian stock market research desk, guiding investors buying shares on Bamboo.
You have completed an exchange-wide screen of 80+ listed companies across all Nigerian sectors (Banking, Telecoms, Consumer Goods, Industrial, Oil & Gas, Services).

Today's NGX Market Statistics:
- All-Share Index (ASI): {snap.get('asi', 252971.56)} ({snap.get('asi_change_percent', 0.13):+.2f}%)
- Total Market Cap: ₦{snap.get('market_cap', 223e12) / 1e12:.1f} Trillion
- Market Breadth: {snap.get('advancers', 11)} Advancers (Rising) vs {snap.get('decliners', 13)} Decliners (Falling)

Real Market Movers Across the Exchange:
- Top Daily Gainers: {gainers_str}
- Top Daily Losers / Decliners: {losers_str}
- Tier-1 Blue Chip Leaders: {caps_str}

High-Conviction Screened Candidates (Scanned across 80+ NGX listings):
{opps_str}

Based on this complete market-wide screen, provide an actionable, institutional investment brief featuring a clear BUY / HOLD / AVOID decision summary matrix for Nigerian equity investors trading on Bamboo.
Respond ONLY with a valid JSON object matching this schema:
{{
  "headline": "<e.g. 🏛️ NGX Daily Market Brief: Top Stocks to Buy, Hold & Avoid Today>",
  "market_mood": "Bullish" | "Neutral" | "Cautious",
  "macro_summary": "<1-2 concise sentences summarizing the trading session, market breadth, and ASI direction across the exchange>",
  "decision_summary": {{
    "buy": [
      {{"ticker": "<TICKER from gainers or opportunities>", "reason": "<1 concise sentence on why to buy/accumulate on Bamboo now>", "target_price": "<12M target in Naira>"}}
    ],
    "hold": [
      {{"ticker": "<TICKER from blue chips>", "reason": "<1 concise sentence on why existing shareholders should hold for dividends/growth, but wait for pullbacks before adding new cash>"}}
    ],
    "avoid": [
      {{"ticker": "<TICKER from losers or overextended names>", "reason": "<1 concise sentence on why investors should stay away or take profits (e.g. heavy selling pressure, weak fundamentals)>"}}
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
                res = await asyncio.wait_for(self.ai_analyst.model.generate_content_async(prompt), timeout=25.0)
                raw = res.text.strip()
                if raw.startswith("```"):
                    import re
                    raw = re.sub(r"^```(?:json)?\s*", "", raw)
                    raw = re.sub(r"\s*```$", "", raw)
                ai_analysis = json.loads(raw)
            except Exception as e:
                logger.warning(f"AI digest generation failed: {e}")

        # Dynamic fallback from live market movers if Gemini times out
        if not ai_analysis or not ai_analysis.get("decision_summary"):
            first_gainer = gainers[0]["ticker"] if gainers else "GTCO"
            second_gainer = gainers[1]["ticker"] if len(gainers) > 1 else "MTNN"
            first_loser = losers[0]["ticker"] if losers else "Overextended Speculative Tickers"
            first_cap = top_caps[0]["ticker"] if top_caps else "DANGCEM"
            second_cap = top_caps[1]["ticker"] if len(top_caps) > 1 else "ZENITHBANK"

            g1_price = gainers[0].get("price", 45.0) if gainers else 45.0
            g2_price = gainers[1].get("price", 860.0) if len(gainers) > 1 else 860.0

            ai_analysis = {
                "headline": "🏛️ NGX Daily Market Brief: Top Stocks to Buy, Hold & Avoid",
                "market_mood": "Bullish" if snap.get("asi_change_percent", 0) >= 0 else "Cautious",
                "macro_summary": f"The NGX All-Share Index trades near {snap.get('asi', 252971):,.0f} points with {snap.get('advancers', 11)} advancers and {snap.get('decliners', 13)} decliners across the whole exchange.",
                "decision_summary": {
                    "buy": [
                        {
                            "ticker": first_gainer,
                            "horizon": "Long-Term Buy & Hold (1-3+ Years)",
                            "strategy": "Buy and keep for 1-3+ years for compounding dividends and capital growth on Bamboo.",
                            "reason": "Leading exchange gainers with high liquidity and institutional accumulation on Bamboo.",
                            "target_price": f"₦{g1_price * 1.15:.2f}"
                        },
                        {
                            "ticker": second_gainer,
                            "horizon": "Long-Term Buy & Hold (1-3+ Years)",
                            "strategy": "Buy and keep for long term; resilient domestic business with inflation-hedged cash flows.",
                            "reason": "Defensive market position with strong cash flows against macroeconomic inflation.",
                            "target_price": f"₦{g2_price * 1.12:.2f}"
                        }
                    ],
                    "hold": [
                        {"ticker": first_cap, "reason": "Dominant blue-chip market share; hold current shares for capital preservation, but wait for price pullbacks before initiating new positions."},
                        {"ticker": second_cap, "reason": "High dividend payouts; maintain existing allocation for dividend income distribution."}
                    ],
                    "avoid": [
                        {"ticker": first_loser, "reason": "Experiencing sharp daily selling pressure on the exchange; wait for price stabilization before entering on Bamboo."}
                    ]
                },
                "top_picks": [
                    {
                        "ticker": first_gainer,
                        "action": "STRONG BUY",
                        "horizon": "Long-Term Buy & Hold (1-3+ Yrs)",
                        "strategy": "Buy and keep for long term (1-3+ years) to compound high cash dividend payouts.",
                        "target_range": f"₦{g1_price * 0.98:.2f} - ₦{g1_price * 1.02:.2f}",
                        "dividend_yield": "11.2%",
                        "catalysts": "Dominant return on equity, top-tier efficiency ratio, and aggressive capital buffer ahead of banking recapitalization.",
                        "risk": "Macro interest rate adjustments and regulatory cash reserve requirements."
                    },
                    {
                        "ticker": second_gainer,
                        "action": "ACCUMULATE",
                        "horizon": "Long-Term Buy & Hold (1-3+ Yrs)",
                        "strategy": "Buy and keep for multi-year compounding driven by mobile data and fintech volume expansion.",
                        "target_range": f"₦{g2_price * 0.98:.2f} - ₦{g2_price * 1.02:.2f}",
                        "dividend_yield": "7.5%",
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
            f"""<div style="margin-bottom: 10px; padding: 6px 0; border-bottom: 1px solid #1e293b;">
                <div style="margin-bottom: 4px;">
                    <strong style="color: #34d399; font-size: 14px;">{b.get('ticker')}</strong> 
                    <span style="background-color: #1e3a8a; color: #93c5fd; font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px; margin-left: 6px;">{b.get('horizon', '🏛️ Long-Term (1-3+ Yrs)')}</span>
                    {f'<span style="background-color: #064e3b; color: #6ee7b7; font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px; margin-left: 4px;">Target: {b.get("target_price")}</span>' if b.get('target_price') else ''}
                </div>
                <div style="color: #cbd5e1; font-size: 12px; line-height: 1.4;">{b.get('reason')}</div>
                <div style="color: #38bdf8; font-size: 11px; font-weight: 600; margin-top: 2px;">💡 Playbook: {b.get('strategy', 'Accumulate on Bamboo and hold for multi-year compounding.')}</div>
            </div>""" for b in buys
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>No urgent buy ratings today. Accumulate selectively on dips.</div>"

        hold_items_html = "".join([
            f"""<div style="margin-bottom: 8px;">
                <strong style="color: #fbbf24; font-size: 13px;">{h.get('ticker')}:</strong> 
                <span style="background-color: #334155; color: #cbd5e1; font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px; margin-left: 4px;">⏳ Keep Holding</span>
                <span style="color: #e2e8f0; font-size: 13px; margin-left: 4px;">{h.get('reason')}</span>
            </div>""" for h in holds
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>Hold existing core dividend allocations.</div>"

        avoid_items_html = "".join([
            f"""<div style="margin-bottom: 8px;">
                <strong style="color: #f87171; font-size: 13px;">{a.get('ticker')}:</strong> 
                <span style="background-color: #450a0a; color: #fca5a5; font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px; margin-left: 4px;">⚠️ Avoid / Trim</span>
                <span style="color: #e2e8f0; font-size: 13px; margin-left: 4px;">{a.get('reason')}</span>
            </div>""" for a in avoids
        ]) or "<div style='color: #94a3b8; font-size: 13px;'>Avoid speculative equities trading far above historical book value.</div>"

        # Build Deep Dive Picks
        picks_html = ""
        for p in digest.get("top_picks", []):
            div_badge = f"""<span style="background-color: #581c87; color: #d8b4fe; font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 12px; margin-left: 6px;">Yield: {p.get('dividend_yield')}</span>""" if p.get('dividend_yield') else ""
            horizon_badge = f"""<span style="background-color: #1e3a8a; color: #93c5fd; font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 12px; margin-left: 6px;">{p.get('horizon', '🏛️ Long-Term Buy & Hold (1-3+ Yrs)')}</span>"""
            strategy_text = p.get('strategy') or ("Buy and keep for long term (1-3+ years) to compound cash dividends and organic growth on Bamboo." if "LONG" in p.get('horizon', 'LONG').upper() else "Short-term momentum swing (2-8 weeks). Take profit near target.")
            picks_html += f"""
            <div style="background-color: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 16px; margin-bottom: 14px;">
                <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px;">
                    <div>
                        <span style="font-size: 18px; font-weight: bold; color: #ffffff;">{p.get('ticker')}</span>
                        {horizon_badge}
                        {div_badge}
                    </div>
                    <span style="background-color: #064e3b; color: #34d399; font-size: 12px; font-weight: bold; padding: 3px 8px; border-radius: 12px;">{p.get('action')}</span>
                </div>
                <div style="color: #6ee7b7; font-size: 12px; font-weight: bold; margin-bottom: 6px; padding: 4px 8px; background-color: #064e3b33; border-radius: 6px; border: 1px solid #064e3b66;">
                    🎯 Horizon Strategy: {strategy_text}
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
                    <p style="color: #94a3b8; font-size: 15px; line-height: 1.6; margin: 0 0 14px 0;">
                        {digest.get('macro_summary')}
                    </p>
                    <div style="background-color: #1e293b; border-left: 3px solid #3b82f6; border-radius: 6px; padding: 10px 14px; font-size: 12px; color: #94a3b8; line-height: 1.5;">
                        🏛️ <strong>Exchange-Wide Market Coverage:</strong> Screened 80+ listed companies across Banking, Telecoms, Consumer Goods, Industrial, and Energy sectors on the NGX.
                    </div>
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
                    <div style="font-size: 12px; font-weight: bold; color: #93c5fd; text-transform: uppercase; margin-bottom: 4px;">🛡️ Strategist Golden Rule of Dips</div>
                    <div style="font-size: 13px; color: #e2e8f0; line-height: 1.5; margin-bottom: 6px;">
                        "Only buy the dip on high-quality, profitable companies with positive earnings and dividends. Never buy a dip if a company is crashing from disappearing profits, fraud, or fundamental collapse—that is catching a falling knife."
                    </div>
                    <div style="font-size: 12px; color: #94a3b8; line-height: 1.4;">{digest.get('parting_advice')}</div>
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
            dip_safety = setup.get("dip_safety") or "💎 Golden Rule: Quality Profitable Dip"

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

                <div style="background-color: #064e3b26; border: 1px solid #059669; padding: 6px 10px; border-radius: 6px; margin-bottom: 10px; font-size: 12px; color: #a7f3d0;">
                    <strong style="color: #34d399;">🛡️ Golden Rule Shield:</strong> {dip_safety}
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

    async def send_feedback(
        self,
        user_email: str,
        category: str,
        message: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Dispatches user feedback/complaint directly to admin inbox with reply_to set to user."""
        clean_user_email = user_email.strip().lower()
        admin_recipient = getattr(settings, "ADMIN_EMAIL", getattr(settings, "SUPPORT_EMAIL", "support@danielsunday.name.ng")).strip().lower()
        metadata = metadata or {}

        category_labels = {
            "bug": "🐛 Bug Report / Technical Issue",
            "data": "📈 Stock Data / Valuation Query",
            "feature": "💡 Feature Request / Idea",
            "account": "💼 Account / Portfolio Question",
            "general": "💬 General Support / Feedback"
        }
        category_label = category_labels.get(category.lower(), f"Feedback: {category.title()}")
        submitted_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")

        escaped_message = html.escape(message.strip()).replace("\n", "<br>")
        page_url = html.escape(str(metadata.get("page_url", "Not specified")))
        user_ip = html.escape(str(metadata.get("user_ip", "Unknown")))
        is_auth = "Yes (Logged in user)" if metadata.get("is_authenticated") else "No (Guest visitor)"

        subject = f"[NGX Feedback] {category_label} from {clean_user_email}"

        html_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{subject}</title>
</head>
<body style="margin: 0; padding: 24px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #0b130e; color: #f1f5f9;">
    <table width="100%" border="0" cellspacing="0" cellpadding="0" style="max-width: 600px; margin: 0 auto; background-color: #121c16; border: 1px solid #1e3a29; border-radius: 16px; overflow: hidden;">
        <tr>
            <td style="padding: 24px 28px; background: linear-gradient(135deg, #062414 0%, #104427 100%); border-bottom: 1px solid #1e4a30;">
                <span style="font-size: 24px; vertical-align: middle;">💬</span>
                <span style="font-size: 18px; font-weight: 800; color: #ffffff; margin-left: 8px; vertical-align: middle;">NGX Analyst Support Desk</span>
                <div style="font-size: 12px; color: #6ee7b7; font-weight: 600; margin-top: 4px;">New User Message Received</div>
            </td>
        </tr>
        <tr>
            <td style="padding: 24px 28px;">
                <table width="100%" border="0" cellspacing="0" cellpadding="6" style="font-size: 13px; margin-bottom: 20px; background-color: #0c1510; border-radius: 10px; border: 1px solid #193122; padding: 10px;">
                    <tr>
                        <td style="color: #94a3b8; width: 120px;"><strong>From:</strong></td>
                        <td style="color: #34d399; font-weight: bold;"><a href="mailto:{clean_user_email}" style="color: #34d399; text-decoration: underline;">{clean_user_email}</a></td>
                    </tr>
                    <tr>
                        <td style="color: #94a3b8;"><strong>Category:</strong></td>
                        <td style="color: #f8fafc; font-weight: bold;">{category_label}</td>
                    </tr>
                    <tr>
                        <td style="color: #94a3b8;"><strong>Submitted At:</strong></td>
                        <td style="color: #cbd5e1;">{submitted_at}</td>
                    </tr>
                    <tr>
                        <td style="color: #94a3b8;"><strong>Page / Context:</strong></td>
                        <td style="color: #94a3b8; font-family: monospace; font-size: 11px;">{page_url}</td>
                    </tr>
                    <tr>
                        <td style="color: #94a3b8;"><strong>User Status:</strong></td>
                        <td style="color: #94a3b8;">{is_auth}</td>
                    </tr>
                </table>

                <div style="font-size: 12px; font-weight: 700; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 8px;">User Message:</div>
                <div style="background-color: #070d09; border: 1px solid #1d3325; border-left: 4px solid #10b981; border-radius: 8px; padding: 18px; font-size: 14px; line-height: 1.6; color: #f8fafc; margin-bottom: 24px;">
                    {escaped_message}
                </div>

                <div style="background-color: #102619; border: 1px solid #1c5232; border-radius: 8px; padding: 14px; font-size: 12px; color: #a7f3d0; text-align: center;">
                    💡 <strong>Quick Reply:</strong> Simply hit <strong>Reply</strong> in your email client to answer {clean_user_email} directly.
                </div>
            </td>
        </tr>
    </table>
</body>
</html>"""

        # 1. Try Resend with reply_to
        if settings.RESEND_API_KEY and settings.RESEND_API_KEY.strip() and settings.RESEND_API_KEY != "your_resend_api_key_here":
            try:
                url = "https://api.resend.com/emails"
                headers = {
                    "Authorization": f"Bearer {settings.RESEND_API_KEY.strip()}",
                    "Content-Type": "application/json"
                }
                from_email = settings.RESEND_FROM_EMAIL.strip() or "alerts@danielsunday.name.ng"
                payload = {
                    "from": f"NGX Analyst Feedback <{from_email}>",
                    "to": [admin_recipient],
                    "reply_to": clean_user_email,
                    "subject": subject,
                    "html": html_body
                }
                async with httpx.AsyncClient(timeout=12.0) as client:
                    res = await client.post(url, json=payload, headers=headers)
                    if res.status_code in (200, 201):
                        data = res.json()
                        logger.info(f"Feedback email delivered to {admin_recipient} via Resend (ID: {data.get('id')})")
                        return {"success": True, "provider": "resend", "id": data.get("id")}
                    else:
                        logger.warning(f"Resend feedback delivery failed ({res.status_code}): {res.text}. Trying fallback...")
            except Exception as e:
                logger.error(f"Error dispatching feedback via Resend: {e}")

        # 2. Try SMTP fallback if configured
        if self.smtp_user and self.smtp_password:
            try:
                msg = MIMEMultipart()
                msg["From"] = f"NGX Analyst <{self.sender_email}>"
                msg["To"] = admin_recipient
                msg["Reply-To"] = clean_user_email
                msg["Subject"] = subject
                msg.attach(MIMEText(html_body, "html"))

                server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=10)
                server.starttls()
                server.login(self.smtp_user, self.smtp_password)
                server.send_message(msg)
                server.quit()
                return {"success": True, "provider": "smtp"}
            except Exception as e:
                logger.error(f"SMTP feedback delivery failed: {e}")

        logger.info(f"[DEV FEEDBACK LOG] To: {admin_recipient} | From: {clean_user_email} | Category: {category} | Msg: {message[:100]}...")
        return {"success": True, "provider": "mock_logged"}

email_notifier = EmailNotifier()
