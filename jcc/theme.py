"""Dynamic Tokyo Night × Neon Cyberpunk GTK4 stylesheet generator."""

from __future__ import annotations

ACCENTS: dict[str, dict[str, str]] = {
    "cyan": {
        "label": "Neon Cyan",
        "primary": "#7dcfff",
        "primary_rgb": "125, 207, 255",
        "secondary": "#bb9af7",
        "secondary_rgb": "187, 154, 247",
        "tertiary": "#d782f2",
    },
    "blue": {
        "label": "Electric Blue",
        "primary": "#7aa2f7",
        "primary_rgb": "122, 162, 247",
        "secondary": "#7dcfff",
        "secondary_rgb": "125, 207, 255",
        "tertiary": "#bb9af7",
    },
    "purple": {
        "label": "Electric Purple",
        "primary": "#bb9af7",
        "primary_rgb": "187, 154, 247",
        "secondary": "#7dcfff",
        "secondary_rgb": "125, 207, 255",
        "tertiary": "#d782f2",
    },
    "magenta": {
        "label": "Neon Magenta",
        "primary": "#d782f2",
        "primary_rgb": "215, 130, 242",
        "secondary": "#7dcfff",
        "secondary_rgb": "125, 207, 255",
        "tertiary": "#bb9af7",
    },
}


def build_css(accent_key: str = "cyan", layout: str = "spacious") -> str:
    acc = ACCENTS.get(accent_key, ACCENTS["cyan"])
    pad_card = "18px" if layout == "spacious" else "12px"
    pad_page = "24px" if layout == "spacious" else "14px"

    return f"""
/* Javad & Amir — Tokyo Night × Neon Cyberpunk */
window,
.jcc-window {{
    background-color: #0f111a;
    color: #c0caf5;
    font-family: "Inter", "Noto Sans", sans-serif;
}}

/* Headerbar */
headerbar.jcc-header {{
    background-color: #131624;
    border-bottom: 1px solid rgba({acc["primary_rgb"]}, 0.18);
    box-shadow: none;
    min-height: 44px;
    color: #c0caf5;
}}

headerbar.jcc-header:backdrop {{
    background-color: #111320;
    color: #565f89;
}}

/* Sidebar */
.jcc-sidebar {{
    background: linear-gradient(180deg, #131624 0%, #0f111c 100%);
    border-right: 1px solid rgba({acc["secondary_rgb"]}, 0.18);
    padding: 14px 10px;
}}

.jcc-brand-title {{
    color: #e6ecff;
    font-size: 13px;
    font-weight: 800;
    letter-spacing: 1.4px;
}}

.jcc-brand-sub {{
    color: {acc["primary"]};
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
    font-size: 10px;
    letter-spacing: 0.9px;
}}

.jcc-nav-list {{
    background-color: transparent;
}}

.jcc-nav-list > row {{
    border-radius: 11px;
    margin: 2px 0;
    padding: 8px 12px;
    color: #9aa5ce;
    border: 1px solid transparent;
    transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}}

.jcc-nav-list > row:hover {{
    background-color: rgba({acc["secondary_rgb"]}, 0.12);
    color: #e6ecff;
}}

.jcc-nav-list > row:selected {{
    background: linear-gradient(90deg, rgba({acc["primary_rgb"]}, 0.20) 0%, rgba({acc["secondary_rgb"]}, 0.10) 100%);
    border: 1px solid rgba({acc["primary_rgb"]}, 0.36);
    color: #eef4ff;
    font-weight: 600;
}}

.jcc-nav-list > row:selected image {{
    color: {acc["primary"]};
}}

.jcc-sidebar-footer {{
    background-color: rgba(26, 27, 38, 0.72);
    border: 1px solid rgba({acc["secondary_rgb"]}, 0.16);
    border-radius: 12px;
    padding: 10px 12px;
}}

/* Main content area */
.jcc-content {{
    background: radial-gradient(circle at 88% 8%, rgba({acc["secondary_rgb"]}, 0.08) 0%, rgba(15, 17, 26, 0.0) 42%),
                radial-gradient(circle at 12% 90%, rgba({acc["primary_rgb"]}, 0.07) 0%, rgba(15, 17, 26, 0.0) 40%),
                #0f111a;
    padding: {pad_page};
}}

/* Glass Cards */
.jcc-card {{
    background-color: rgba(22, 24, 36, 0.90);
    border: 1px solid rgba(122, 162, 247, 0.16);
    border-radius: 16px;
    padding: {pad_card};
    box-shadow: 0 8px 24px rgba(5, 6, 12, 0.38);
}}

.jcc-card-accent {{
    background: linear-gradient(135deg, rgba(26, 29, 46, 0.96) 0%, rgba(20, 22, 34, 0.94) 100%);
    border: 1px solid rgba({acc["primary_rgb"]}, 0.28);
    border-radius: 18px;
    padding: {pad_card};
    box-shadow: 0 10px 28px rgba(5, 6, 14, 0.46);
}}

.jcc-card:hover {{
    border-color: rgba({acc["primary_rgb"]}, 0.28);
}}

/* Typography */
.jcc-greeting {{
    font-size: 24px;
    font-weight: 700;
    color: #eef2ff;
}}

.jcc-hero-clock {{
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
    font-size: 32px;
    font-weight: 600;
    color: {acc["primary"]};
    letter-spacing: 0.5px;
}}

.jcc-section-title {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.2px;
    color: {acc["secondary"]};
}}

.jcc-page-title {{
    font-size: 22px;
    font-weight: 700;
    color: #eef2ff;
}}

.jcc-card-title {{
    font-size: 14px;
    font-weight: 600;
    color: #e6ecff;
}}

.jcc-muted {{
    color: #7982a9;
    font-size: 12px;
}}

.jcc-mono {{
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
}}

.jcc-big-value {{
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
    font-size: 20px;
    font-weight: 600;
    color: #eef2ff;
}}

.jcc-pill {{
    background-color: rgba({acc["primary_rgb"]}, 0.14);
    border: 1px solid rgba({acc["primary_rgb"]}, 0.30);
    border-radius: 99px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    color: {acc["primary"]};
}}

.jcc-pill-purple {{
    background-color: rgba({acc["secondary_rgb"]}, 0.15);
    border: 1px solid rgba({acc["secondary_rgb"]}, 0.32);
    border-radius: 99px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    color: {acc["secondary"]};
}}

.jcc-pill-green {{
    background-color: rgba(158, 206, 106, 0.14);
    border: 1px solid rgba(158, 206, 106, 0.32);
    border-radius: 99px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    color: #9ece6a;
}}

.jcc-pill-warn {{
    background-color: rgba(224, 175, 104, 0.15);
    border: 1px solid rgba(224, 175, 104, 0.34);
    border-radius: 99px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    color: #e0af68;
}}

.jcc-pill-red {{
    background-color: rgba(247, 118, 142, 0.15);
    border: 1px solid rgba(247, 118, 142, 0.34);
    border-radius: 99px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    color: #f7768e;
}}

/* Buttons */
button.jcc-btn {{
    background-color: #1f2335;
    border: 1px solid rgba(122, 162, 247, 0.24);
    border-radius: 10px;
    color: #c0caf5;
    padding: 6px 14px;
    transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}}

button.jcc-btn:hover {{
    background-color: #292e42;
    border-color: rgba({acc["primary_rgb"]}, 0.50);
    color: #eef4ff;
}}

button.jcc-btn-primary {{
    background-color: {acc["primary"]};
    border: 1px solid {acc["primary"]};
    border-radius: 10px;
    color: #0f111a;
    font-weight: 700;
    padding: 6px 16px;
}}

button.jcc-btn-primary:hover {{
    opacity: 0.90;
}}

button.jcc-icon-btn {{
    background-color: rgba(31, 35, 53, 0.90);
    border: 1px solid rgba(122, 162, 247, 0.20);
    border-radius: 99px;
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    color: #c0caf5;
}}

button.jcc-icon-btn:hover {{
    background-color: rgba({acc["secondary_rgb"]}, 0.22);
    border-color: rgba({acc["primary_rgb"]}, 0.48);
    color: {acc["primary"]};
}}

button.jcc-play-btn {{
    background-color: {acc["primary"]};
    border: none;
    border-radius: 99px;
    min-width: 48px;
    min-height: 48px;
    color: #0f111a;
}}

button.jcc-play-btn:hover {{
    background-color: {acc["secondary"]};
}}

button.jcc-launch-tile {{
    background-color: rgba(26, 29, 46, 0.85);
    border: 1px solid rgba(122, 162, 247, 0.16);
    border-radius: 14px;
    padding: 12px 10px;
    color: #c0caf5;
}}

button.jcc-launch-tile:hover {{
    background-color: rgba({acc["primary_rgb"]}, 0.14);
    border-color: rgba({acc["primary_rgb"]}, 0.44);
    color: #eef4ff;
}}

button.jcc-danger {{
    background-color: rgba(247, 118, 142, 0.12);
    border: 1px solid rgba(247, 118, 142, 0.30);
    border-radius: 9px;
    color: #f7768e;
    padding: 4px 10px;
}}

button.jcc-danger:hover {{
    background-color: rgba(247, 118, 142, 0.26);
}}

/* Inputs & Text views */
entry,
textview,
spinbutton {{
    background-color: #131624;
    border: 1px solid rgba(86, 95, 137, 0.42);
    border-radius: 10px;
    color: #e6ecff;
}}

entry:focus-within,
textview:focus-within {{
    border-color: {acc["primary"]};
}}

textview text {{
    background-color: #131624;
    color: #c0caf5;
    font-family: "JetBrainsMono Nerd Font", "Inter", sans-serif;
    font-size: 13px;
}}

/* Progress bars & sliders */
progressbar trough {{
    background-color: #24283b;
    border-radius: 99px;
    min-height: 7px;
}}

progressbar progress {{
    background: linear-gradient(90deg, {acc["primary"]} 0%, {acc["secondary"]} 100%);
    border-radius: 99px;
    min-height: 7px;
}}

scale trough {{
    background-color: #24283b;
    border-radius: 99px;
    min-height: 6px;
}}

scale highlight {{
    background: linear-gradient(90deg, {acc["primary"]} 0%, {acc["secondary"]} 100%);
    border-radius: 99px;
}}

scale slider {{
    background-color: #e6ecff;
    border: 2px solid {acc["primary"]};
    border-radius: 99px;
    min-width: 14px;
    min-height: 14px;
}}

/* Calendar */
calendar.jcc-calendar {{
    background-color: #131624;
    border: 1px solid rgba({acc["primary_rgb"]}, 0.20);
    border-radius: 14px;
    color: #c0caf5;
    padding: 8px;
}}

calendar.jcc-calendar:selected {{
    background-color: {acc["primary"]};
    color: #0f111a;
    border-radius: 8px;
    font-weight: 700;
}}

/* Scrollbars */
scrollbar slider {{
    background-color: #3b4261;
    border-radius: 99px;
    min-width: 6px;
    min-height: 6px;
}}

scrollbar slider:hover {{
    background-color: {acc["primary"]};
}}

/* Toast / status banner */
.jcc-toast {{
    background-color: rgba(20, 23, 36, 0.96);
    border: 1px solid rgba({acc["primary_rgb"]}, 0.36);
    border-radius: 99px;
    padding: 5px 14px;
    color: #e6ecff;
    font-size: 12px;
}}

/* Task rows */
.jcc-task-row {{
    background-color: rgba(26, 29, 46, 0.72);
    border: 1px solid rgba(122, 162, 247, 0.14);
    border-radius: 12px;
    padding: 10px 12px;
}}

.jcc-task-row:hover {{
    border-color: rgba({acc["secondary_rgb"]}, 0.32);
}}

.jcc-task-done {{
    color: #565f89;
}}

/* Album art frame */
.jcc-art-frame {{
    background: linear-gradient(135deg, rgba({acc["primary_rgb"]}, 0.18) 0%, rgba({acc["secondary_rgb"]}, 0.22) 100%);
    border: 1px solid rgba({acc["primary_rgb"]}, 0.28);
    border-radius: 14px;
}}

/* Accent swatches */
button.jcc-swatch {{
    border-radius: 99px;
    min-width: 28px;
    min-height: 28px;
    padding: 0;
    border: 2px solid transparent;
}}

button.jcc-swatch-active {{
    border: 2px solid #eef4ff;
}}

/* Libadwaita preferences polish inside Settings */
.jcc-pref-row {{
    background-color: rgba(26, 29, 46, 0.65);
    border: 1px solid rgba(122, 162, 247, 0.12);
    border-radius: 12px;
    padding: 10px 14px;
}}

/* Antigravity Workspace */
.jcc-agy-toolbar {{
    background-color: rgba(19, 22, 36, 0.94);
    border: 1px solid rgba({acc["secondary_rgb"]}, 0.24);
    border-radius: 14px;
    padding: 10px 14px;
}}

.jcc-agy-surface {{
    background-color: #131624;
    border: 1px solid rgba({acc["primary_rgb"]}, 0.22);
    border-radius: 14px;
}}

.jcc-agy-log text {{
    background-color: #0d1018;
    color: #a9b1d6;
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
    font-size: 11.5px;
}}

.jcc-status-dot-on {{
    color: #9ece6a;
    font-size: 11px;
    font-weight: 700;
}}

.jcc-status-dot-warn {{
    color: #e0af68;
    font-size: 11px;
    font-weight: 700;
}}

.jcc-status-dot-off {{
    color: #7982a9;
    font-size: 11px;
    font-weight: 700;
}}

/* GitHub Command Center */
.jcc-diff-view text {{
    background-color: #0d1018;
    color: #c0caf5;
    font-family: "JetBrainsMono Nerd Font Mono", "JetBrains Mono", monospace;
    font-size: 11.5px;
}}

.jcc-repo-card {{
    background-color: rgba(24, 27, 42, 0.88);
    border: 1px solid rgba(122, 162, 247, 0.16);
    border-radius: 14px;
    padding: 14px;
}}

.jcc-repo-card:hover {{
    border-color: rgba({acc["primary_rgb"]}, 0.36);
}}
"""


def hex_to_rgb_tuple(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]
