from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

# Injected via components.html so Streamlit does not strip the stylesheet.
CSS = """
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Manrope:wght@500;600;700&display=swap');

:root {
  --ink: #121a24;
  --muted: #5a6573;
  --paper: #f3f6f8;
  --card: #ffffff;
  --line: #cfd8e3;
  --teal: #0d6e66;
  --teal-deep: #09524c;
  --soft: #e5f3f1;
}

html, body {
  font-family: Manrope, system-ui, sans-serif !important;
  background: transparent !important;
}

.vc-shell {
  font-family: Manrope, system-ui, sans-serif;
  color: var(--ink);
  animation: rise 0.55s ease both;
}

.vc-logo {
  font-family: Fraunces, Georgia, serif;
  font-size: 1.15rem;
  font-weight: 700;
  color: var(--teal);
  margin-bottom: 1.25rem;
  animation: floaty 4.5s ease-in-out infinite;
}

.vc-title {
  font-family: Fraunces, Georgia, serif;
  font-size: clamp(2.2rem, 4.5vw, 3.1rem);
  line-height: 1.08;
  margin: 0 0 0.75rem 0;
  max-width: 13ch;
  animation: rise 0.65s ease both;
}

.vc-one {
  font-size: 1.12rem;
  line-height: 1.5;
  color: var(--muted);
  max-width: 28rem;
  margin: 0 0 1.5rem 0;
  animation: rise 0.7s ease 0.05s both;
}

.vc-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.75rem;
  margin-top: 1.75rem;
}

.vc-card {
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 1rem 1rem 1.05rem;
  box-shadow: 0 8px 24px rgba(18, 26, 36, 0.04);
  animation: rise 0.6s ease both;
  transition: transform 0.2s ease, border-color 0.2s ease;
}
.vc-card:nth-child(1) { animation-delay: 0.12s; }
.vc-card:nth-child(2) { animation-delay: 0.22s; }
.vc-card:nth-child(3) { animation-delay: 0.32s; }
.vc-card:hover {
  transform: translateY(-4px);
  border-color: var(--teal);
}

.vc-n {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  background: var(--soft);
  color: var(--teal-deep);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 0.85rem;
  margin-bottom: 0.55rem;
}

.vc-card strong {
  display: block;
  margin-bottom: 0.25rem;
  font-size: 0.98rem;
}

.vc-card span {
  color: var(--muted);
  font-size: 0.9rem;
  line-height: 1.4;
}

.vc-page-title {
  font-family: Fraunces, Georgia, serif;
  font-size: 2rem;
  margin: 0 0 0.4rem 0;
  animation: rise 0.45s ease both;
}

.vc-page-sub {
  color: var(--muted);
  font-size: 1.02rem;
  margin: 0 0 1rem 0;
  max-width: 34rem;
  animation: rise 0.5s ease 0.05s both;
}

.vc-tip {
  background: var(--soft);
  border-left: 4px solid var(--teal);
  border-radius: 0 10px 10px 0;
  padding: 0.85rem 1rem;
  margin: 0.75rem 0 1rem;
  animation: rise 0.45s ease both;
}

.vc-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 0.65rem;
  margin: 0.5rem 0 1rem;
}

.vc-stat {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0.8rem 0.9rem;
  animation: rise 0.45s ease both;
}
.vc-stat .l {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--muted);
  font-weight: 700;
}
.vc-stat .v {
  font-family: Fraunces, Georgia, serif;
  font-size: 1.4rem;
  margin-top: 0.15rem;
}

.vc-advice {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0.95rem 1.05rem;
  margin: 0.55rem 0;
  animation: rise 0.4s ease both;
}
.vc-tag {
  display: inline-block;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--teal-deep);
  background: var(--soft);
  padding: 0.2rem 0.5rem;
  border-radius: 999px;
  margin-bottom: 0.35rem;
}
.vc-tag.limit { color: #8a4b10; background: #f7ecdf; }
.vc-tag.remove { color: #8a2e2e; background: #f6e4e4; }

@keyframes rise {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes floaty {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-5px); }
}

@media (max-width: 800px) {
  .vc-row, .vc-stats { grid-template-columns: 1fr; }
  .vc-title { max-width: 100%; }
}
"""

APP_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Manrope:wght@500;600;700&display=swap');

html, body, [class*="css"], .stApp, .stMarkdown, p, label, div {
  font-family: Manrope, system-ui, sans-serif !important;
}

.stApp {
  background:
    radial-gradient(900px 420px at 0% -10%, rgba(13,110,102,0.18), transparent 55%),
    radial-gradient(700px 380px at 100% 0%, rgba(18,26,36,0.06), transparent 50%),
    linear-gradient(180deg, #fbfcfd 0%, #f3f6f8 50%, #e8eef3 100%) !important;
}

[data-testid="stHeader"] { background: transparent !important; }
#MainMenu, footer { visibility: hidden; }

.block-container {
  padding-top: 1.4rem !important;
  max-width: 920px !important;
}

div[data-testid="stSidebar"] {
  background: #eef5f4 !important;
  border-right: 1px solid #cfe0dd !important;
}

div[data-testid="stSidebar"] * {
  color: #121a24 !important;
}

.stButton > button[kind="primary"],
.stButton > button {
  background: #0d6e66 !important;
  border: 1px solid #09524c !important;
  color: #fff !important;
  border-radius: 10px !important;
  font-weight: 700 !important;
  transition: transform 0.15s ease, background 0.15s ease !important;
}
.stButton > button:hover {
  background: #09524c !important;
  transform: translateY(-1px) !important;
}

[data-baseweb="tab"] {
  font-weight: 600 !important;
}

h1, h2, h3 {
  font-family: Fraunces, Georgia, serif !important;
  color: #121a24 !important;
}
</style>
"""


def inject_styles() -> None:
    # Native Streamlit chrome (buttons/sidebar/background)
    st.markdown(APP_CSS, unsafe_allow_html=True)
    # Also push through components for stubborn installs
    components.html(
        f"<style>{CSS}</style><div style='height:0;overflow:hidden'>vc</div>",
        height=0,
    )


def block(markup: str, height: int = 420) -> None:
    """Render animated HTML that Streamlit cannot flatten into plain text."""
    components.html(
        f"""
        <style>{CSS}</style>
        <div class="vc-shell">{markup}</div>
        """,
        height=height,
        scrolling=False,
    )
