from html import escape
import json
import re
from pathlib import Path
import time

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from alerts import changes, describe, fresh_flags
from catalog import device_summary, load_catalog
from detector import VITALS
from insights import (
    channel_zscores,
    cohort_summary,
    detector_agreement,
    group_episodes,
    signal_quality,
)
from patients import identity, patient_ids
from patient_board import render_board
from alert_history import sync, history, acknowledge
from thesis_eval import (
    THESIS_AUDIT_NOTES,
    THESIS_TABLE_4_1,
    correlation_audit,
    evaluate_models,
    fallback_audit,
)

SIGNAL_UNITS = {
    'HR': 'bpm',
    'ART_SBP': 'mmHg',
    'ART_DBP': 'mmHg',
    'ART_MBP': 'mmHg',
    'BT': '°C',
    'RR': 'br/min',
    'FEO2': '%',
    'FIO2': '%',
    'ETCO2': 'mmHg',
}

SIGNAL_LABELS = {
    'HR': 'Heart Rate',
    'ART_SBP': 'Arterial SBP',
    'ART_DBP': 'Arterial DBP',
    'ART_MBP': 'Arterial MBP',
    'BT': 'Body Temp',
    'RR': 'Resp. Rate',
    'FEO2': 'Expired O₂',
    'FIO2': 'Inspired O₂',
    'ETCO2': 'End-Tidal CO₂',
}

THEMES = {
    'light': {
        'bg': '#F6F5F0',
        'header_bg': 'rgba(246, 245, 240, 0.92)',
        'sidebar': '#EFECE6',
        'surface': '#FFFFFF',
        'surface_subtle': '#FAF9F6',
        'border': '#DFDCD4',
        'border_strong': '#C8C3B8',
        'ink': '#151719',
        'ink_secondary': '#52565C',
        'ink_muted': '#767A81',
        'accent': '#1C3D52',
        'accent_soft': '#EDF2F5',
        'crimson': '#B42318',
        'crimson_bg': '#FCF3F2',
        'crimson_border': '#EBC5C1',
        'pine': '#246353',
        'pine_bg': '#F1F6F4',
        'pine_border': '#C3DCD4',
        'ochre': '#8F5211',
        'ochre_bg': '#FBF5EC',
        'ochre_border': '#E5CFB0',
        'slate': '#355070',
        'slate_bg': '#F3F5F8',
        'slate_border': '#CED7E2',
        'grid_y': '#EFECE5',
        'grid_x': '#F5F3EE',
        'zero': '#CFCAC0',
        'flag_ring': '#FFFFFF',
        'overlay_band': 'rgba(180, 35, 24, 0.10)',
        'overlay_swatch_bg': 'rgba(180, 35, 24, 0.12)',
        'overlay_swatch_border': '#EBC5C1',
        'overlay_palette': [
            '#1C3D52',
            '#246353',
            '#9A5B13',
            '#6B5B7B',
            '#3E6E8E',
            '#8C3B3B',
            '#5F7448',
            '#4B5563',
            '#B07A3D',
        ],
    },
    'dark': {
        'bg': '#121315',
        'header_bg': 'rgba(18, 19, 21, 0.92)',
        'sidebar': '#181A1D',
        'surface': '#1D1F23',
        'surface_subtle': '#23262B',
        'border': '#2F3339',
        'border_strong': '#434850',
        'ink': '#EBEAE4',
        'ink_secondary': '#A7ABB2',
        'ink_muted': '#81868E',
        'accent': '#7FB0CC',
        'accent_soft': '#202D37',
        'crimson': '#E06C62',
        'crimson_bg': '#2B1D1C',
        'crimson_border': '#5C312E',
        'pine': '#63B09A',
        'pine_bg': '#192622',
        'pine_border': '#2D5247',
        'ochre': '#DDA15E',
        'ochre_bg': '#292117',
        'ochre_border': '#584226',
        'slate': '#8EA4BD',
        'slate_bg': '#1E232A',
        'slate_border': '#354150',
        'grid_y': '#282C32',
        'grid_x': '#23262C',
        'zero': '#434850',
        'flag_ring': '#1D1F23',
        'overlay_band': 'rgba(224, 108, 98, 0.16)',
        'overlay_swatch_bg': 'rgba(224, 108, 98, 0.18)',
        'overlay_swatch_border': '#5C312E',
        'overlay_palette': [
            '#7FB0CC',
            '#63B09A',
            '#DDA15E',
            '#A89BB9',
            '#7E9EB8',
            '#D47A72',
            '#94AD78',
            '#9CA3AF',
            '#C9A26B',
        ],
    },
}

DARK_OVERRIDES = """
<style>
:root {
  color-scheme: dark;
  --bg: #121315;
  --sidebar: #181A1D;
  --surface: #1D1F23;
  --surface-subtle: #23262B;
  --border: #2F3339;
  --border-strong: #434850;
  --ink: #EBEAE4;
  --ink-secondary: #A7ABB2;
  --ink-muted: #81868E;
  --accent: #7FB0CC;
  --accent-soft: #202D37;
  --crimson: #E06C62;
  --crimson-bg: #2B1D1C;
  --crimson-border: #5C312E;
  --pine: #63B09A;
  --pine-bg: #192622;
  --pine-border: #2D5247;
  --ochre: #DDA15E;
  --ochre-bg: #292117;
  --ochre-border: #584226;
  --slate: #8EA4BD;
  --slate-bg: #1E232A;
  --slate-border: #354150;
}

[data-testid="stHeader"] {
  background-color: rgba(18, 19, 21, 0.92) !important;
  color: var(--ink) !important;
}

[data-testid="stHeader"] [data-testid="stIconMaterial"],
[data-testid="stSidebarCollapseButton"] [data-testid="stIconMaterial"],
[data-testid="stExpandSidebarButton"] [data-testid="stIconMaterial"],
[data-testid="stExpander"] [data-testid="stIconMaterial"],
[data-testid="stSidebarHeader"] [data-testid="stIconMaterial"] {
  color: #B4B8BF !important;
}

[data-testid="stHeader"] button,
[data-testid="stHeader"] svg,
[data-testid="stSidebarHeader"] button,
[data-testid="stSidebarHeader"] svg,
[data-testid="stSidebarCollapseButton"] button,
[data-testid="stSidebarCollapseButton"] svg,
[data-testid="stExpandSidebarButton"] button,
[data-testid="stExpandSidebarButton"] svg {
  color: #B4B8BF !important;
  fill: #B4B8BF !important;
}

[data-testid="stSidebar"] [data-testid="stToggle"] p,
[data-testid="stRadio"] label p,
[data-testid="stRadioOption"] p,
[data-testid="stCaptionContainer"] p,
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary svg {
  color: var(--ink) !important;
}

[data-testid="stExpander"] summary:hover {
  background-color: #2A2D33 !important;
}

/* react-aria Selectbox & Multiselect closed inputs */
[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"],
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"] {
  background-color: #1D1F23 !important;
  border: 1px solid #434850 !important;
  color: #EBEAE4 !important;
}

[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"] input[role="combobox"],
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"] input[role="combobox"] {
  background-color: transparent !important;
  color: #EBEAE4 !important;
  -webkit-text-fill-color: #EBEAE4 !important;
  caret-color: #EBEAE4 !important;
}

[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"] button,
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"] button {
  background-color: transparent !important;
  color: #A7ABB2 !important;
}

[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"] svg,
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"] svg {
  color: #A7ABB2 !important;
  fill: #A7ABB2 !important;
}

[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"]:focus-within,
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"]:focus-within {
  border-color: #7FB0CC !important;
  box-shadow: 0 0 0 1px #7FB0CC !important;
}

/* Open dropdown popovers */
[role="listbox"],
.react-aria-Popover {
  background-color: #1D1F23 !important;
  border-color: #434850 !important;
  color: #EBEAE4 !important;
}

[role="option"] {
  background-color: #1D1F23 !important;
  color: #EBEAE4 !important;
}

[role="option"]:hover,
[role="option"][aria-selected="true"],
[role="option"][data-focused="true"] {
  background-color: #282D34 !important;
  color: #EBEAE4 !important;
}

/* Multiselect chips */
[data-testid="stMultiSelectTagsContainer"] [data-tag=""],
[data-testid="stMultiSelect"] [data-tag=""] {
  background-color: #22323D !important;
  border: 1px solid #3C5566 !important;
  color: #D7E6EE !important;
}

[data-testid="stMultiSelectTagsContainer"] [data-tag=""] span,
[data-testid="stMultiSelect"] [data-tag=""] span {
  color: #D7E6EE !important;
  -webkit-text-fill-color: #D7E6EE !important;
}

[data-testid="stMultiSelectTagsContainer"] [data-tag=""] button,
[data-testid="stMultiSelectTagsContainer"] [data-tag=""] svg,
[data-testid="stMultiSelect"] [data-tag=""] svg {
  fill: #98B2C2 !important;
  color: #98B2C2 !important;
}

[data-testid="stNumberInput"] input,
[data-testid="stNumberInput"] button,
[data-testid="stTextInput"] input,
[data-testid="stTextInput"] > div > div {
  background-color: var(--surface) !important;
  color: var(--ink) !important;
  border-color: var(--border-strong) !important;
}

[data-testid="stTextInput"] input::placeholder {
  color: var(--ink-muted) !important;
}

/* react-aria Radio buttons */
[data-testid="stRadioOption"] > div:first-of-type > div:first-child {
  background-color: #1D1F23 !important;
  border: 1.5px solid #636A75 !important;
}

[data-testid="stRadioOption"] > div:first-of-type > div:first-child > div:first-child {
  background-color: transparent !important;
}

[data-testid="stRadioOption"][data-selected="true"] > div:first-of-type > div:first-child {
  background-color: #7FB0CC !important;
  border-color: #7FB0CC !important;
}

[data-testid="stRadioOption"][data-selected="true"] > div:first-of-type > div:first-child > div:first-child {
  background-color: #121315 !important;
}

[data-testid="stToggle"] label > div:first-child > div:first-child,
[data-testid="stToggle"] [data-baseweb="checkbox"] > div {
  background-color: #363A42 !important;
}

[data-testid="stToggle"] input:checked + div {
  background-color: #5C8CA8 !important;
}

.delta-chip {
  background: rgba(18, 19, 21, 0.55) !important;
  border-color: rgba(235, 234, 228, 0.14) !important;
  color: var(--ink) !important;
}

.threshold-note {
  color: #EBCBA4 !important;
}

.status-badge.done {
  color: var(--accent) !important;
  border-color: #355061 !important;
  background: var(--accent-soft) !important;
}

[data-testid="stDownloadButton"] button:hover {
  border-color: var(--accent) !important;
  background-color: var(--accent-soft) !important;
  color: var(--accent) !important;
}
</style>
"""

PLOTLY_CONFIG = {
    'displaylogo': False,
    'modeBarButtonsToRemove': [
        'select2d',
        'lasso2d',
        'autoScale2d',
        'toggleSpikelines',
        'hoverCompareCartesian',
        'hoverClosestCartesian',
    ],
}

STYLES = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,500;1,6..72,400&display=swap" rel="stylesheet">
<style>
:root {
  --bg: #F6F5F0;
  --sidebar: #EFECE6;
  --surface: #FFFFFF;
  --surface-subtle: #FAF9F6;
  --border: #DFDCD4;
  --border-strong: #C8C3B8;
  --ink: #151719;
  --ink-secondary: #52565C;
  --ink-muted: #767A81;
  --accent: #1C3D52;
  --accent-soft: #EDF2F5;
  --crimson: #B42318;
  --crimson-bg: #FCF3F2;
  --crimson-border: #EBC5C1;
  --pine: #246353;
  --pine-bg: #F1F6F4;
  --pine-border: #C3DCD4;
  --ochre: #8F5211;
  --ochre-bg: #FBF5EC;
  --ochre-border: #E5CFB0;
  --slate: #355070;
  --slate-bg: #F3F5F8;
  --slate-border: #CED7E2;
  --serif: 'Newsreader', Georgia, 'Times New Roman', serif;
  --sans: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --mono: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
}

html, body, [class*="css"] {
  font-family: var(--sans);
  color: var(--ink);
  -webkit-font-smoothing: antialiased;
}

[data-testid="stAppViewContainer"],
[data-testid="stApp"] {
  background-color: var(--bg);
}

[data-testid="stHeader"] {
  background-color: rgba(246, 245, 240, 0.92);
  backdrop-filter: blur(6px);
  border-bottom: 1px solid transparent;
}

[data-testid="stToolbar"] [data-testid="stAppDeployButton"],
[data-testid="stDecoration"],
#MainMenu,
footer {
  display: none !important;
}

[data-testid="stMainBlockContainer"] {
  padding: 4.5rem 2.75rem 3.5rem;
  max-width: 1380px;
}

/* Sidebar */
[data-testid="stSidebar"] {
  background-color: var(--sidebar);
  border-right: 1px solid var(--border);
}

[data-testid="stSidebarHeader"] {
  padding-top: 0.5rem !important;
  padding-bottom: 0.1rem !important;
  min-height: 2.25rem !important;
}

[data-testid="stSidebarUserContent"] {
  padding-top: 0.25rem !important;
  padding-bottom: 0.75rem !important;
}

[data-testid="stSidebar"] > div:first-child {
  padding-top: 0.25rem;
}

[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
  gap: 0.42rem;
}

[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
  font-family: var(--mono);
  font-size: 0.65rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink-secondary);
}

.sb-brand {
  padding-bottom: 0.55rem;
  margin-bottom: 0.15rem;
  border-bottom: 1px solid var(--border-strong);
}

.sb-brand-name {
  font-family: var(--serif);
  font-size: 1.38rem;
  font-weight: 500;
  letter-spacing: -0.02em;
  color: var(--ink);
  line-height: 1.08;
}

.sb-brand-sub {
  font-family: var(--mono);
  font-size: 0.61rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--ink-muted);
  margin-top: 0.2rem;
}

.sb-rule {
  height: 1px;
  background: var(--border);
  margin: 0.12rem 0;
}

.sb-note {
  font-size: 0.71rem;
  line-height: 1.38;
  color: var(--ink-secondary);
  border-top: 1px solid var(--border-strong);
  padding-top: 0.55rem;
  margin-top: 0.2rem;
}

.sb-note-title {
  font-family: var(--mono);
  font-size: 0.61rem;
  font-weight: 500;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: var(--ink);
  margin-bottom: 0.28rem;
}

.sb-note p {
  margin: 0 0 0.36rem 0;
}

.sb-note strong {
  color: var(--ink);
  font-weight: 500;
}

/* Native controls polish (Streamlit react-aria widgets) */
[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"],
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"] {
  background-color: var(--surface) !important;
  border: 1px solid var(--border-strong) !important;
  border-radius: 3px !important;
  box-shadow: none !important;
}

[data-testid="stSelectbox"] .react-aria-ComboBox > div[role="group"]:focus-within,
[data-testid="stMultiSelect"] .react-aria-ComboBox > div[role="group"]:focus-within {
  border-color: var(--accent) !important;
  box-shadow: 0 0 0 1px var(--accent) !important;
}

[data-testid="stMultiSelectTagsContainer"] [data-tag=""],
[data-testid="stMultiSelect"] [data-tag=""] {
  background-color: #E7EEF2 !important;
  border: 1px solid #C2CFD8 !important;
  border-radius: 2px !important;
  color: #1C3D52 !important;
  font-family: var(--mono) !important;
  font-size: 0.69rem !important;
  height: 1.42rem !important;
}

[data-testid="stMultiSelectTagsContainer"] [data-tag=""] span,
[data-testid="stMultiSelect"] [data-tag=""] span {
  color: #1C3D52 !important;
}

[data-testid="stMultiSelectTagsContainer"] [data-tag=""] svg,
[data-testid="stMultiSelect"] [data-tag=""] svg {
  fill: #526877 !important;
  color: #526877 !important;
}

[data-testid="stRadio"] [role="radiogroup"] {
  gap: 0.35rem;
}

[data-testid="stRadio"] label p {
  font-size: 0.85rem;
  color: var(--ink);
}

[data-testid="stWidgetLabel"] p {
  font-family: var(--mono);
  font-size: 0.68rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink-secondary);
}

[data-testid="stExpander"] {
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 3px;
  overflow: hidden;
}

[data-testid="stExpander"] summary {
  background-color: var(--surface-subtle);
  padding: 0.78rem 1.05rem;
  font-family: var(--sans);
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--ink);
}

[data-testid="stExpander"] summary:hover {
  background-color: #F3F1EC;
}

[data-testid="stExpanderDetails"] {
  border-top: 1px solid var(--border);
  padding: 1rem 1.1rem 1.15rem;
}

[data-testid="stDownloadButton"] button {
  background-color: var(--surface);
  color: var(--ink);
  border: 1px solid var(--border-strong);
  border-radius: 3px;
  font-family: var(--mono);
  font-size: 0.73rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  padding: 0.55rem 1.05rem;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

[data-testid="stDownloadButton"] button:hover {
  border-color: var(--accent);
  background-color: var(--accent-soft);
  color: var(--accent);
}

[data-testid="stDataFrame"] {
  border: 1px solid var(--border);
  border-radius: 2px;
}

[data-testid="stPlotlyChart"] {
  background-color: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: 3px !important;
  padding: 0.55rem 0.65rem 0.75rem !important;
  box-sizing: border-box !important;
  overflow: hidden !important;
}

[data-testid="stPlotlyChart"] > div {
  margin-bottom: 0 !important;
}

/* Custom editorial components */
.masthead {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.55rem 1.25rem;
  padding-bottom: 0.85rem;
  border-bottom: 1px solid var(--ink);
  margin-bottom: 1.2rem;
}

.masthead-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.35rem 0.55rem;
  font-family: var(--mono);
  font-size: 0.7rem;
  letter-spacing: 0.11em;
  text-transform: uppercase;
  color: var(--ink-secondary);
}

.masthead-left span,
.masthead-left strong {
  white-space: nowrap;
}

.masthead-left strong {
  color: var(--ink);
  font-weight: 500;
}

.masthead-sep {
  color: var(--border-strong);
}

.masthead-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.65rem 1rem;
  font-family: var(--mono);
  font-size: 0.68rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--ink-muted);
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.42rem;
  padding: 0.22rem 0.58rem;
  border-radius: 2px;
  font-family: var(--mono);
  font-size: 0.66rem;
  font-weight: 500;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--ink-secondary);
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--ink-muted);
  display: inline-block;
}

.status-badge.live {
  color: var(--pine);
  border-color: var(--pine-border);
  background: var(--pine-bg);
}

.status-badge.live .status-dot {
  background: var(--pine);
}

.status-badge.wait {
  color: var(--ochre);
  border-color: var(--ochre-border);
  background: var(--ochre-bg);
}

.status-badge.wait .status-dot {
  background: var(--ochre);
}

.status-badge.done {
  color: var(--accent);
  border-color: #C8D6DF;
  background: var(--accent-soft);
}

.status-badge.done .status-dot {
  background: var(--accent);
}

.case-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 0.75rem 2rem;
  margin-bottom: 1.25rem;
}

.case-eyebrow {
  font-family: var(--mono);
  font-size: 0.67rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: var(--ink-muted);
  margin-bottom: 0.3rem;
}

.case-title {
  font-family: var(--serif);
  font-size: clamp(1.9rem, 3vw, 2.55rem);
  font-weight: 400;
  letter-spacing: -0.022em;
  line-height: 1.08;
  color: var(--ink);
  margin: 0;
}

.case-meta {
  font-size: 0.86rem;
  color: var(--ink-secondary);
  margin-top: 0.35rem;
}

.case-meta code {
  font-family: var(--mono);
  font-size: 0.78rem;
  color: var(--ink);
  background: transparent;
  padding: 0;
}

.kpi-ledger {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 3px;
  margin: 1rem 0 1.25rem;
}

.kpi-ledger.cols-5 {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}

.kpi-cell {
  padding: 1rem 1.2rem;
  border-right: 1px solid var(--border);
  min-width: 0;
}

.kpi-cell:last-child {
  border-right: none;
}

.kpi-label {
  font-family: var(--mono);
  font-size: 0.65rem;
  font-weight: 500;
  letter-spacing: 0.09em;
  text-transform: uppercase;
  color: var(--ink-muted);
  margin-bottom: 0.45rem;
}

.kpi-value {
  font-family: var(--mono);
  font-size: 1.55rem;
  font-weight: 500;
  letter-spacing: -0.02em;
  line-height: 1.15;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.kpi-value.crimson { color: var(--crimson); }
.kpi-value.pine { color: var(--pine); }
.kpi-value.ochre { color: var(--ochre); }

.kpi-sub {
  font-size: 0.72rem;
  color: var(--ink-muted);
  margin-top: 0.28rem;
}

/* Status cards */
.incident-grid {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  gap: 0.9rem;
  margin-bottom: 0.9rem;
}

.incident-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left-width: 3px;
  border-radius: 2px;
  padding: 0.95rem 1.15rem;
  min-width: 0;
}

.incident-card.alert {
  border-color: var(--crimson-border);
  border-left-color: var(--crimson);
  background: var(--crimson-bg);
}

.incident-card.clear {
  border-color: var(--pine-border);
  border-left-color: var(--pine);
  background: var(--pine-bg);
}

.incident-card.change {
  border-color: var(--slate-border);
  border-left-color: var(--slate);
  background: var(--slate-bg);
}

.incident-kicker {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.4rem;
  font-family: var(--mono);
  font-size: 0.65rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  margin-bottom: 0.4rem;
}

.incident-card.alert .incident-kicker { color: var(--crimson); }
.incident-card.clear .incident-kicker { color: var(--pine); }
.incident-card.change .incident-kicker { color: var(--slate); }

.incident-tag {
  padding: 0.12rem 0.42rem;
  border-radius: 2px;
  font-size: 0.61rem;
  border: 1px solid currentColor;
  opacity: 0.85;
}

.incident-headline {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--ink);
  line-height: 1.38;
  margin-bottom: 0.32rem;
}

.incident-detail {
  font-family: var(--mono);
  font-size: 0.75rem;
  color: var(--ink-secondary);
  margin-bottom: 0.5rem;
  overflow-wrap: anywhere;
}

.delta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}

.delta-chip {
  font-family: var(--mono);
  font-size: 0.72rem;
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid rgba(21, 23, 25, 0.12);
  border-radius: 2px;
  padding: 0.16rem 0.48rem;
  color: var(--ink);
  white-space: nowrap;
}

.threshold-note {
  background: var(--ochre-bg);
  border: 1px solid var(--ochre-border);
  border-left: 3px solid var(--ochre);
  border-radius: 2px;
  padding: 0.68rem 1rem;
  font-size: 0.83rem;
  color: #5C350B;
  margin-bottom: 0.9rem;
}

.threshold-note strong {
  font-weight: 600;
  color: var(--ochre);
}

.micro-caption {
  font-size: 0.75rem;
  color: var(--ink-muted);
  line-height: 1.45;
  margin: 0.25rem 0 1.25rem;
}

/* Channel readout strip */
.channel-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0.4rem 0 1.2rem;
}

.channel-pill {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 2px;
  padding: 0.52rem 0.8rem;
  min-width: 132px;
  flex: 1 1 140px;
}

.channel-pill.sparse {
  border-color: var(--ochre-border);
  background: var(--ochre-bg);
}

.channel-pill-top {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.5rem;
  margin-bottom: 0.22rem;
}

.channel-name {
  font-family: var(--mono);
  font-size: 0.66rem;
  font-weight: 500;
  letter-spacing: 0.06em;
  color: var(--ink-secondary);
}

.channel-cov {
  font-family: var(--mono);
  font-size: 0.62rem;
  color: var(--ink-muted);
}

.channel-pill.sparse .channel-cov {
  color: var(--ochre);
  font-weight: 500;
}

.channel-val {
  font-family: var(--mono);
  font-size: 1.05rem;
  font-weight: 500;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.channel-unit {
  font-family: var(--sans);
  font-size: 0.68rem;
  font-weight: 400;
  color: var(--ink-muted);
  margin-left: 0.22rem;
}

/* Section headers */
.section-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.5rem 1.5rem;
  padding-top: 1.5rem;
  margin-top: 1.5rem;
  border-top: 1px solid var(--border);
  margin-bottom: 0.7rem;
}

.section-title {
  font-family: var(--serif);
  font-size: 1.48rem;
  font-weight: 400;
  letter-spacing: -0.015em;
  color: var(--ink);
  margin: 0;
}

.legend-inline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.9rem 1.15rem;
  font-family: var(--mono);
  font-size: 0.68rem;
  letter-spacing: 0.03em;
  color: var(--ink-secondary);
}

.leg-item {
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
}

.leg-line {
  width: 14px;
  height: 2px;
  background: var(--accent);
  display: inline-block;
}

.leg-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--crimson);
  display: inline-block;
}

.leg-dash {
  width: 14px;
  height: 0;
  border-top: 1.5px dashed var(--pine);
  display: inline-block;
}

.section-sub {
  font-size: 0.82rem;
  color: var(--ink-secondary);
  margin: 0 0 0.85rem;
}

.footer-divider {
  border-top: 1px solid var(--border-strong);
  margin: 2rem 0 0.85rem;
  width: 100%;
}

.footer-caption {
  font-size: 0.75rem;
  color: var(--ink-muted);
  line-height: 1.45;
  padding: 0.25rem 0;
}

.footer-export {
  display: flex;
  justify-content: flex-end;
}

/* Editorial data tables (theme-aware in both light & dark modes) */
.ed-table-wrap {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 3px;
  overflow-x: auto;
  overflow-y: auto;
  max-height: 410px;
  margin-bottom: 0.45rem;
}

.ed-table {
  width: 100%;
  border-collapse: collapse;
  font-family: var(--mono);
  font-size: 0.74rem;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.ed-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--surface-subtle);
  color: var(--ink-secondary);
  font-size: 0.63rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  text-align: left;
  padding: 0.62rem 0.78rem;
  border-bottom: 1px solid var(--border-strong);
  white-space: nowrap;
}

.ed-table tbody td {
  padding: 0.56rem 0.78rem;
  border-bottom: 1px solid var(--border);
  color: var(--ink);
  vertical-align: middle;
  white-space: nowrap;
}

.ed-table tbody td.wrap-cell {
  white-space: normal;
  min-width: 190px;
  font-size: 0.71rem;
  color: var(--ink-secondary);
}

.ed-table tbody tr:last-child td {
  border-bottom: none;
}

.ed-table tbody tr:hover td {
  background: var(--surface-subtle);
}

.ed-pill {
  display: inline-block;
  padding: 0.12rem 0.45rem;
  border-radius: 2px;
  font-size: 0.62rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  border: 1px solid var(--border-strong);
  color: var(--ink-secondary);
  background: var(--surface-subtle);
}

.ed-pill.ok {
  color: var(--pine);
  border-color: var(--pine-border);
  background: var(--pine-bg);
}

.ed-pill.warn {
  color: var(--ochre);
  border-color: var(--ochre-border);
  background: var(--ochre-bg);
}

.ed-pill.bad {
  color: var(--crimson);
  border-color: var(--crimson-border);
  background: var(--crimson-bg);
}

.ed-pill.info {
  color: var(--accent);
  border-color: var(--slate-border);
  background: var(--accent-soft);
}

/* Editorial tabs */
[data-testid="stTabs"] [role="tablist"] {
  gap: 1.6rem;
  border-bottom: 1px solid var(--border);
  margin: 0.35rem 0 1.25rem;
}

[data-testid="stTabs"] [role="tab"] {
  font-family: var(--mono);
  font-size: 0.72rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink-muted);
  padding: 0.55rem 0.1rem 0.7rem;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
}

[data-testid="stTabs"] [role="tab"] p {
  font-family: var(--mono) !important;
  font-size: 0.72rem !important;
  letter-spacing: 0.08em !important;
  text-transform: uppercase !important;
  color: inherit !important;
}

[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: var(--ink) !important;
  border-bottom-color: var(--accent) !important;
}

[data-testid="stTabs"] [role="tab"]:hover {
  color: var(--ink) !important;
}

[data-testid="stTabs"] [data-baseweb="tab-highlight"] {
  background-color: var(--accent) !important;
}

[data-testid="stTabs"] [data-baseweb="tab-border"] {
  background-color: var(--border) !important;
}

.empty-state {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 3px;
  padding: 2.5rem 2rem;
  text-align: center;
  margin-top: 1.5rem;
}

.empty-state-title {
  font-family: var(--serif);
  font-size: 1.35rem;
  color: var(--ink);
  margin-bottom: 0.35rem;
}

.empty-state-sub {
  font-size: 0.85rem;
  color: var(--ink-secondary);
}

@media (max-width: 760px) {
  [data-testid="stMainBlockContainer"] {
    padding: 4.25rem 1rem 2.5rem;
  }
  .masthead {
    margin-bottom: 1rem;
    gap: 0.5rem 0.75rem;
  }
  .masthead-hide-sm {
    display: none;
  }
  .masthead-right {
    gap: 0.45rem 0.75rem;
    font-size: 0.64rem;
  }
  .kpi-ledger,
  .kpi-ledger.cols-5 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .kpi-cell {
    padding: 0.8rem 0.9rem;
    border-bottom: 1px solid var(--border);
  }
  .kpi-cell:nth-child(even) {
    border-right: none;
  }
  .kpi-cell:last-child {
    border-bottom: none;
  }
  .kpi-value {
    font-size: 1.28rem;
  }
  .incident-grid {
    grid-template-columns: 1fr;
  }
  .channel-pill {
    min-width: 112px;
    flex: 1 1 calc(50% - 0.5rem);
  }
}
</style>
"""


def signal_short(col: str) -> str:
    return col.split('/')[-1]


def load_coverage() -> dict[int, dict[str, float]]:
    path = Path('data/coverage.csv')
    if not path.exists():
        return {}
    try:
        cov = pd.read_csv(path)
        result: dict[int, dict[str, float]] = {}
        for _, row in cov.iterrows():
            total = float(row.get('seconds', 0) or 0)
            if total <= 0:
                continue
            cid = int(row['caseid'])
            result[cid] = {
                c: (float(row[c]) / total) * 100.0
                for c in VITALS
                if c in cov.columns and pd.notna(row[c])
            }
        return result
    except Exception:
        return {}


def render_delta_chips(text: str) -> str:
    if not text or text in ('First reading', 'No change from the previous reading'):
        return f'<span class="delta-chip">{escape(text)}</span>'
    parts = [p.strip() for p in text.split(' · ') if p.strip()]
    return ''.join(f'<span class="delta-chip">{escape(p)}</span>' for p in parts)


def format_value(val: float, short: str) -> str:
    if pd.isna(val):
        return '—'
    if short == 'BT':
        return f'{val:.1f}'
    return f'{val:.0f}' if float(val).is_integer() else f'{val:.1f}'


def render_editorial_table(
    frame: pd.DataFrame,
    status_col: str | None = None,
    wrap_cols: set[str] | None = None,
    max_height: int = 410,
) -> str:
    """Render a crisp, theme-aware HTML table with optional semantic status badges."""
    wraps = wrap_cols or set()
    int_cols = {c for c in frame.columns if pd.api.types.is_integer_dtype(frame[c])}
    headers = ''.join(f'<th>{escape(str(c))}</th>' for c in frame.columns)
    body_rows: list[str] = []
    for _, row in frame.iterrows():
        cells: list[str] = []
        for col in frame.columns:
            raw = row[col]
            if raw is None or (isinstance(raw, float) and pd.isna(raw)):
                text = '—'
            elif isinstance(raw, bool):
                text = 'Yes' if raw else 'No'
            elif col in int_cols:
                text = f'{int(raw):,}' if col in ('Seconds', 'Out-of-range s', 'Second', 'Start (s)', 'End (s)', 'Peak (s)', 'Duration (s)', 'Flagged (s)', 'Hybrid flags', 'IF flags', 'SVM flags') else str(int(raw))
            else:
                text = str(raw)
            if col == status_col:
                low = text.lower()
                if low in ('final', 'nominal', 'fixed in code', 'primary ok') or low.startswith('active'):
                    cls = 'ed-pill ok'
                elif low in ('ready · universal', 'fallback helps'):
                    cls = 'ed-pill info'
                elif low in ('provisional', 'sparse source', 'mostly flat', 'ready · partial', 'gap noted', 'missing artifact', 'minor erratum', 'sparse'):
                    cls = 'ed-pill warn'
                elif low in ('check artifacts', 'yes', 'exceeded', 'contradiction', 'missing in core 9'):
                    cls = 'ed-pill bad'
                else:
                    cls = 'ed-pill'
                cells.append(f'<td><span class="{cls}">{escape(text)}</span></td>')
            elif col in wraps:
                cells.append(f'<td class="wrap-cell">{escape(text)}</td>')
            else:
                cells.append(f'<td>{escape(text)}</td>')
        body_rows.append(f'<tr>{"".join(cells)}</tr>')
    return (
        f'<div class="ed-table-wrap" style="max-height:{max_height}px;">'
        f'<table class="ed-table"><thead><tr>{headers}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>'
    )


def apply_chart_theme(fig: go.Figure, height: int, theme: dict) -> None:
    fig.update_layout(uirevision='patient-vitals')
    fig.update_layout(
        height=height,
        paper_bgcolor=theme['surface'],
        plot_bgcolor=theme['surface'],
        font=dict(family='IBM Plex Sans, -apple-system, sans-serif', color=theme['ink'], size=11),
        hoverlabel=dict(
            bgcolor=theme['surface'],
            bordercolor=theme['border_strong'],
            font=dict(family='IBM Plex Mono, ui-monospace, monospace', size=11, color=theme['ink']),
        ),
        margin=dict(l=54, r=54, t=22, b=46),
        hovermode='x unified',
    )


def build_waveform_figure(
    view: pd.DataFrame,
    hits: pd.DataFrame,
    score: pd.Series,
    signals: list[str],
    method: str,
    theme: dict,
) -> go.Figure:
    n = len(signals)
    spacing = min(0.055, 0.36 / max(n, 1)) if n > 1 else 0.04
    fig = make_subplots(
        rows=n,
        cols=1,
        shared_xaxes=True,
        specs=[[{'secondary_y': True}] for _ in signals],
        vertical_spacing=spacing,
    )
    score_label = 'SVM norm.' if method == 'One-Class SVM' else ('Seq. vote' if method == 'Sequence' else 'Score')
    for i, c in enumerate(signals, 1):
        short = signal_short(c)
        unit = SIGNAL_UNITS.get(short, '')
        title_label = f'{short} ({unit})' if unit else short
        fig.add_trace(
            go.Scattergl(
                x=view.time_index,
                y=view[c],
                name=short,
                line=dict(color=theme['accent'], width=1.35),
                hovertemplate=f'<b>{short}</b> %{{y:.2f}} {unit}<extra></extra>',
            ),
            i,
            1,
        )
        if len(hits):
            fig.add_trace(
                go.Scattergl(
                    x=hits.time_index,
                    y=hits[c],
                    name=f'{short} flag',
                    mode='markers',
                    marker=dict(
                        color=theme['crimson'],
                        size=6.5,
                        line=dict(color=theme['flag_ring'], width=1),
                    ),
                    hovertemplate=f'<b>Flag</b> %{{y:.2f}} {unit}<extra></extra>',
                ),
                i,
                1,
            )
        fig.add_trace(
            go.Scattergl(
                x=view.time_index,
                y=score.loc[view.index],
                name=score_label,
                line=dict(color=theme['pine'], dash='dash', width=1.0),
                opacity=0.78,
                hovertemplate=f'{score_label} %{{y:.4f}}<extra></extra>',
            ),
            i,
            1,
            secondary_y=True,
        )
        fig.update_yaxes(
            title_text=title_label,
            title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            showgrid=True,
            gridcolor=theme['grid_y'],
            gridwidth=1,
            zeroline=False,
            showline=True,
            linecolor=theme['border'],
            row=i,
            col=1,
            secondary_y=False,
        )
        fig.update_yaxes(
            tickfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['pine']),
            showgrid=False,
            zeroline=False,
            showline=False,
            row=i,
            col=1,
            secondary_y=True,
        )
        fig.update_xaxes(
            showgrid=True,
            gridcolor=theme['grid_x'],
            showline=True,
            linecolor=theme['border'],
            tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
            row=i,
            col=1,
        )
    fig.update_xaxes(
        title_text='Elapsed seconds',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        row=n,
        col=1,
    )
    apply_chart_theme(fig, height=max(260, 212 * n), theme=theme)
    fig.update_layout(showlegend=False)
    return fig


def build_overlay_figure(df: pd.DataFrame, view: pd.DataFrame, signals: list[str], theme: dict) -> go.Figure:
    overlay = go.Figure()
    palette = theme['overlay_palette']
    for idx, c in enumerate(signals):
        short = signal_short(c)
        std = df[c].std() or 1
        color = palette[idx % len(palette)]
        overlay.add_scatter(
            x=view.time_index,
            y=(view[c] - df[c].mean()) / std,
            name=short,
            line=dict(color=color, width=1.25),
            hovertemplate=f'<b>{short}</b> %{{y:+.2f}} σ<extra></extra>',
        )
    pattern = view.pattern
    if pattern.any():
        for _, group in view[pattern].groupby((pattern != pattern.shift()).cumsum()[pattern]):
            overlay.add_vrect(
                x0=group.time_index.min() - 0.5,
                x1=group.time_index.max() + 0.5,
                fillcolor=theme['overlay_band'],
                line_width=0,
            )
    overlay.update_xaxes(
        title_text='Elapsed seconds',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        showgrid=True,
        gridcolor=theme['grid_x'],
        showline=True,
        linecolor=theme['border'],
    )
    overlay.update_yaxes(
        title_text='Std. deviations (z)',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        showgrid=True,
        gridcolor=theme['grid_y'],
        zeroline=True,
        zerolinecolor=theme['zero'],
        zerolinewidth=1,
        showline=True,
        linecolor=theme['border'],
    )
    apply_chart_theme(overlay, height=340, theme=theme)
    overlay.update_layout(
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0,
            font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            bgcolor='rgba(0,0,0,0)',
        ),
        margin=dict(l=54, r=24, t=42, b=46),
    )
    return overlay


def build_driver_figure(z_df: pd.DataFrame, theme: dict) -> go.Figure:
    ordered = z_df.iloc[::-1]
    colors = [theme['crimson'] if z >= 0 else theme['accent'] for z in ordered['z_score']]
    fig = go.Figure(
        go.Bar(
            x=ordered['z_score'],
            y=ordered['signal'],
            orientation='h',
            marker=dict(color=colors, line=dict(width=0)),
            text=[f'{z:+.2f} σ' for z in ordered['z_score']],
            textposition='outside',
            cliponaxis=False,
            textfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            customdata=ordered[['value', 'case_mean', 'delta']].to_numpy(),
            hovertemplate=(
                '<b>%{y}</b><br>'
                'Deviation: %{x:+.2f} σ<br>'
                'Value: %{customdata[0]:.2f} (case mean %{customdata[1]:.2f})<br>'
                'Δ vs t−1 s: %{customdata[2]:+.2f}<extra></extra>'
            ),
        )
    )
    max_abs = max(1.8, float(ordered['abs_z'].max()) * 1.54)
    fig.update_xaxes(
        title_text='Signed z-score vs full-case baseline',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        range=[-max_abs, max_abs],
        showgrid=True,
        gridcolor=theme['grid_y'],
        zeroline=True,
        zerolinecolor=theme['zero'],
        zerolinewidth=1.2,
    )
    fig.update_yaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=320, theme=theme)
    fig.update_layout(margin=dict(l=72, r=46, t=22, b=46), hovermode='y')
    return fig


def build_agreement_figure(ag: dict[str, float | int], theme: dict) -> go.Figure:
    labels = ['Hybrid', 'Sequence', 'One-Class SVM', 'Isolation Forest']
    values = [ag['hybrid_flags'], ag['sequence_flags'], ag['svm_flags'], ag['forest_flags']]
    colors = [theme['crimson'], theme['ochre'], theme['pine'], theme['accent']]
    fig = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation='h',
            marker=dict(color=colors),
            text=[f'{int(v):,}' for v in values],
            textposition='outside',
            textfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            hovertemplate='<b>%{y}</b>: %{x:,} flagged s<extra></extra>',
        )
    )
    fig.update_xaxes(
        title_text='Flagged seconds across case',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        showgrid=True,
        gridcolor=theme['grid_y'],
        zeroline=False,
        range=[0, max(10, max(values) * 1.24)],
    )
    fig.update_yaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=250, theme=theme)
    fig.update_layout(margin=dict(l=118, r=36, t=18, b=42), hovermode='y')
    return fig


def build_quality_figure(qual_df: pd.DataFrame, theme: dict) -> go.Figure:
    ordered = qual_df.iloc[::-1]
    fig = go.Figure()
    if ordered['Observed %'].notna().any():
        fig.add_bar(
            y=ordered['Signal'],
            x=ordered['Observed %'].fillna(0),
            orientation='h',
            name='Raw observed %',
            marker_color=theme['accent'],
            hovertemplate='<b>%{y}</b> observed: %{x:.1f}%<extra></extra>',
        )
    fig.add_bar(
        y=ordered['Signal'],
        x=ordered['Flatline %'],
        orientation='h',
        name='Flatline % (repeated)',
        marker_color=theme['slate'],
        opacity=0.68,
        hovertemplate='<b>%{y}</b> flatline: %{x:.1f}%<extra></extra>',
    )
    fig.add_bar(
        y=ordered['Signal'],
        x=ordered['Artifact %'],
        orientation='h',
        name='Out-of-range %',
        marker_color=theme['crimson'],
        hovertemplate='<b>%{y}</b> out-of-range: %{x:.2f}%<extra></extra>',
    )
    fig.update_xaxes(
        title_text='Percentage of elapsed seconds (%)',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        range=[0, 105],
        showgrid=True,
        gridcolor=theme['grid_y'],
    )
    fig.update_yaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=380, theme=theme)
    fig.update_layout(
        barmode='group',
        hovermode='y unified',
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0,
            font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            bgcolor='rgba(0,0,0,0)',
        ),
        margin=dict(l=72, r=24, t=42, b=46),
    )
    return fig


def build_episode_context_figure(
    df: pd.DataFrame,
    start_s: int,
    end_s: int,
    peak_s: int,
    flag: pd.Series,
    focus_signals: list[str],
    theme: dict,
) -> go.Figure:
    sub = df[df['time_index'].between(start_s - 60, end_s + 60)]
    hits = sub[flag.loc[sub.index]]
    n = len(focus_signals)
    spacing = min(0.08, 0.3 / max(n, 1)) if n > 1 else 0.04
    fig = make_subplots(rows=n, cols=1, shared_xaxes=True, vertical_spacing=spacing)
    for i, c in enumerate(focus_signals, 1):
        short = signal_short(c)
        unit = SIGNAL_UNITS.get(short, '')
        fig.add_vrect(
            x0=start_s - 0.5,
            x1=end_s + 0.5,
            fillcolor=theme['overlay_band'],
            line_width=0,
            row=i,
            col=1,
        )
        fig.add_vline(
            x=peak_s,
            line=dict(color=theme['crimson'], width=1, dash='dot'),
            row=i,
            col=1,
        )
        fig.add_scatter(
            x=sub['time_index'],
            y=sub[c],
            name=short,
            line=dict(color=theme['accent'], width=1.45),
            hovertemplate=f'<b>{short}</b> %{{y:.2f}} {unit}<extra></extra>',
            row=i,
            col=1,
        )
        if len(hits):
            fig.add_scatter(
                x=hits['time_index'],
                y=hits[c],
                name=f'{short} flag',
                mode='markers',
                marker=dict(color=theme['crimson'], size=6, line=dict(color=theme['flag_ring'], width=1)),
                hovertemplate=f'<b>Flag</b> %{{y:.2f}} {unit}<extra></extra>',
                row=i,
                col=1,
            )
        fig.update_yaxes(
            title_text=f'{short} ({unit})' if unit else short,
            title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            showgrid=True,
            gridcolor=theme['grid_y'],
            showline=True,
            linecolor=theme['border'],
            row=i,
            col=1,
        )
        fig.update_xaxes(
            showgrid=True,
            gridcolor=theme['grid_x'],
            showline=True,
            linecolor=theme['border'],
            tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
            row=i,
            col=1,
        )
    fig.update_xaxes(
        title_text='Elapsed seconds (±60 s context around episode)',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        row=n,
        col=1,
    )
    apply_chart_theme(fig, height=max(260, 165 * n), theme=theme)
    fig.update_layout(showlegend=False, margin=dict(l=64, r=24, t=18, b=44))
    return fig


def build_device_figure(dev_df: pd.DataFrame, theme: dict) -> go.Figure:
    ordered = dev_df.iloc[::-1]
    fig = go.Figure()
    fig.add_bar(
        y=ordered['Device'],
        x=ordered['Numeric'],
        orientation='h',
        name='Numeric',
        marker_color=theme['accent'],
        hovertemplate='<b>%{y}</b> numeric: %{x}<extra></extra>',
    )
    fig.add_bar(
        y=ordered['Device'],
        x=ordered['Waveform'],
        orientation='h',
        name='Waveform (raw)',
        marker_color=theme['ochre'],
        hovertemplate='<b>%{y}</b> waveform: %{x}<extra></extra>',
    )
    fig.update_xaxes(
        title_text='Parameters in VitalDB catalog',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        showgrid=True,
        gridcolor=theme['grid_y'],
    )
    fig.update_yaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=340, theme=theme)
    fig.update_layout(
        barmode='stack',
        hovermode='y unified',
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0,
            font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            bgcolor='rgba(0,0,0,0)',
        ),
        margin=dict(l=88, r=24, t=42, b=44),
    )
    return fig


@st.cache_data(show_spinner=False)
def cached_catalog(ext_mtime: float) -> pd.DataFrame:
    _ = ext_mtime
    return load_catalog()


def build_metrics_figure(metrics_df: pd.DataFrame, theme: dict) -> go.Figure:
    metric_cols = ['Precision', 'Recall', 'F1', 'ROC AUC', 'PR AUC']
    palette = [theme['accent'], theme['pine'], theme['crimson']]
    fig = go.Figure()
    for idx, (_, row) in enumerate(metrics_df.iterrows()):
        vals = [0.0 if pd.isna(row[m]) else float(row[m]) for m in metric_cols]
        fig.add_bar(
            x=metric_cols,
            y=vals,
            name=str(row['Model']),
            marker_color=palette[idx % len(palette)],
            text=[f'{v:.2f}' if pd.notna(row[m]) else '—' for v, m in zip(vals, metric_cols)],
            textposition='outside',
            textfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink_secondary']),
            hovertemplate=f"<b>{row['Model']}</b> %{{x}}: %{{y:.3f}}<extra></extra>",
        )
    fig.update_yaxes(
        range=[0, 1.15],
        title_text='Score (0–1)',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        showgrid=True,
        gridcolor=theme['grid_y'],
    )
    fig.update_xaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=310, theme=theme)
    fig.update_layout(
        barmode='group',
        hovermode='x unified',
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0,
            font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            bgcolor='rgba(0,0,0,0)',
        ),
        margin=dict(l=54, r=24, t=42, b=42),
    )
    return fig


def build_ablation_figure(ab_df: pd.DataFrame, theme: dict) -> go.Figure:
    hybrid = ab_df[ab_df['Model'] == 'Hybrid'].copy()
    labels = [str(c).replace(' · ', '<br>') for c in hybrid['Config']]
    fig = go.Figure()
    for col, color in [
        ('Precision', theme['pine']),
        ('Recall', theme['ochre']),
        ('F1', theme['crimson']),
        ('ROC AUC', theme['accent']),
    ]:
        fig.add_bar(
            x=labels,
            y=hybrid[col],
            name=col,
            marker_color=color,
            text=[f'{v:.2f}' if pd.notna(v) else '—' for v in hybrid[col]],
            textposition='outside',
            textfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink_secondary']),
            hovertemplate=f'<b>{col}</b>: %{{y:.3f}}<extra>%{{x}}</extra>',
        )
    fig.update_yaxes(
        range=[0, 1.15],
        title_text='Hybrid score (0–1)',
        title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
        tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
        showgrid=True,
        gridcolor=theme['grid_y'],
    )
    fig.update_xaxes(
        tickfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink']),
        showgrid=False,
    )
    apply_chart_theme(fig, height=340, theme=theme)
    fig.update_layout(
        barmode='group',
        hovermode='x unified',
        legend=dict(
            orientation='h',
            yanchor='bottom',
            y=1.02,
            xanchor='left',
            x=0,
            font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
            bgcolor='rgba(0,0,0,0)',
        ),
        margin=dict(l=54, r=24, t=42, b=58),
    )
    return fig


def build_corr_heatmap(corr_df: pd.DataFrame, theme: dict) -> go.Figure:
    colorscale = [
        [0.0, theme['accent']],
        [0.5, theme['surface_subtle']],
        [1.0, theme['crimson']],
    ]
    z = corr_df.to_numpy(dtype=float)
    text = [[f'{v:.2f}' for v in row] for row in z]
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=list(corr_df.columns),
            y=list(corr_df.index),
            zmin=-1.0,
            zmax=1.0,
            colorscale=colorscale,
            text=text,
            texttemplate='%{text}',
            textfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink']),
            hovertemplate='<b>%{x} ↔ %{y}</b><br>Pearson r = %{z:.3f}<extra></extra>',
            colorbar=dict(
                thickness=12,
                tickfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink_muted']),
                outlinewidth=0,
            ),
        )
    )
    fig.update_xaxes(tickfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink']), side='bottom')
    fig.update_yaxes(tickfont=dict(family='IBM Plex Mono, monospace', size=9, color=theme['ink']), autorange='reversed')
    apply_chart_theme(fig, height=390, theme=theme)
    fig.update_layout(margin=dict(l=72, r=28, t=20, b=64), hovermode='closest')
    return fig


st.set_page_config(
    page_title='Vital Observatory | Patient monitoring',
    layout='wide',
    initial_sidebar_state='expanded',
)

with st.sidebar:
    st.html(
        """
        <div class="sb-brand">
          <div class="sb-brand-name">Vital Observatory</div>
          <div class="sb-brand-sub">SIGNALS · PATTERNS · INSIGHT</div>
        </div>
        """
    )
    dark_mode = st.toggle('Dark mode', value=False, key='dark_mode')
    st.html('<div class="sb-rule"></div>')
    mode = st.radio('Data source', ['Kafka replay', 'Incremental evaluation'])
    st.html('<div class="sb-rule"></div>')
    auto_refresh = st.toggle('Auto-update view',value=False)
    st.button('Refresh readings now')
    st.caption('Streaming continues in the background. Auto-update redraws the view every 15 seconds.')
    method = st.selectbox('Detector', ['Hybrid', 'Isolation Forest', 'One-Class SVM', 'Sequence'])
    signals = st.multiselect(
        'Vital signs',
        VITALS,
        default=[VITALS[i] for i in (0, 1, 2, 4, 5, 8)],
        format_func=signal_short,
    )
    st.html(
        """
        <div class="sb-note">
          <div class="sb-note-title">Methodology &amp; caveats</div>
          <p><strong>Research prototype only.</strong> Flags represent unsupervised model outputs on recorded surgical telemetry, not clinical diagnoses.</p>
          <p>Imputed gaps (forward/backward fill) may mask missing-sensor intervals or produce constant segments. <strong>Case 32</strong> contains sparse arterial pressure readings (5.2% observed).</p>
          <p>Identifiers use VitalDB de-identified <strong>subjectid</strong> (patient) and <strong>caseid</strong> (procedure).</p>
        </div>
        """
    )

theme = THEMES['dark' if dark_mode else 'light']
st.html(STYLES + (DARK_OVERRIDES if dark_mode else '') + Path('premium.css').read_text())

live = mode == 'Kafka replay'


@st.fragment(run_every=15 if live and auto_refresh else None)
def review() -> None:
    ids = patient_ids()
    coverage_map = load_coverage()

    def select_case(options: list[int]) -> int:
        return st.selectbox('Patient and procedure', options, format_func=lambda c: identity(ids, c))

    folder = None
    status_text = 'Offline evaluation'
    status_class = 'done'
    replay_label = ''
    pending = 0
    masthead_slot = st.empty()

    if live:
        files = sorted(
            (p for p in Path('outputs/live').glob('*/*/*.parquet') if p.stem.isdigit()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not files:
            st.html(
                """
                <div class="masthead">
                  <div class="masthead-left"><strong>PATIENT VITALS</strong><span class="masthead-sep">/</span><span>Anomaly Detection</span></div>
                  <div class="masthead-right"><span class="status-badge wait"><span class="status-dot"></span>Waiting for stream</span><span>Research only</span></div>
                </div>
                <div class="empty-state">
                  <div class="empty-state-title">Waiting for the first Spark micro-batch</div>
                  <div class="empty-state-sub">Start the Kafka broker, Spark consumer, and replay producer to inspect incoming vital-sign telemetry.</div>
                </div>
                """
            )
            return
        runs = list(dict.fromkeys(p.parent for p in files))
        col_r, col_c = st.columns([1, 2.1], gap='medium')
        with col_r:
            pick = st.selectbox(
                'Replay',
                ['Most recent'] + runs,
                format_func=lambda p: p if isinstance(p, str) else p.name[:12],
            )
        folder = runs[0] if isinstance(pick, str) else pick
        cases = sorted({int(p.stem) for p in files if p.parent == folder})
        with col_c:
            cid = select_case(cases)
        parquet_path = folder / f'{cid}.parquet'
        df = pd.read_parquet(parquet_path)
        pending = int((~df.finalized).sum())
        age = time.time() - parquet_path.stat().st_mtime
        if not pending:
            status_text = 'Replay finished'
            status_class = 'done'
        elif age < 12:
            status_text = 'Live · receiving readings'
            status_class = 'live'
        else:
            status_text = 'Waiting for readings'
            status_class = 'wait'
        replay_label = folder.name[:12]
        right_meta = (
            f'<span class="status-badge {status_class}"><span class="status-dot"></span>{escape(status_text)}</span>'
            f'<span class="header-detail">Replay ID <code>{escape(replay_label)}</code></span>'
            f'<span class="header-detail">{str(pending) + " predictions pending" if pending else "All predictions finalized"}</span>'
            '<span class="header-detail">View refresh controlled in sidebar</span>'
        )
    else:
        inc_path = Path('outputs/incremental/predictions.csv')
        if not inc_path.exists():
            st.html(
                """
                <div class="empty-state">
                  <div class="empty-state-title">No incremental evaluation found</div>
                  <div class="empty-state-sub">Run incremental.py to generate held-out case predictions before opening this view.</div>
                </div>
                """
            )
            return
        data = pd.read_csv(inc_path)
        cid = select_case(sorted(int(x) for x in data.caseid.unique()))
        df = data[data.caseid == cid].reset_index(drop=True)
        right_meta = (
            '<span class="status-badge done"><span class="status-dot"></span>Offline evaluation</span>'
            '<span>Held-out case</span>'
            '<span>Research only</span>'
        )

    if live and folder is not None:
        st.subheader('All patients · Live overview')
        sync(folder, ids, method)
        records = history(folder, method)
        outstanding = records[records.acknowledged.isna()]
        pending_alerts = outstanding.groupby('caseid').size().to_dict()
        st.caption('Red cards stay red until you mark the concern as addressed. New alerts turn them red again. Amber marks recent vital changes.')
        ordered_cases = sorted(ids, key=lambda case: (
            case not in pending_alerts,
            -pending_alerts.get(case, 0),
            case,
        ))
        ordered_ids = {case: ids[case] for case in ordered_cases}
        board_html = render_board(folder, ordered_ids, method, pending_alerts)
        cards = re.findall(r'<article.*?</article>', board_html, flags=re.S)
        columns = st.columns(2)
        for index, (patient_case, _) in enumerate(ordered_ids.items()):
            with columns[index % 2]:
                with st.container(border=True):
                    st.html(cards[index])
                    if st.button('✓ Concern addressed', key=f'feedback_{folder.name}_{method}_{patient_case}',
                                 disabled=patient_case not in pending_alerts, width='stretch'):
                        acknowledge(folder, patient_case, method)
                        st.session_state.concern_addressed = f'{identity(ids,patient_case)} · Concern marked as addressed.'
                        st.rerun()
        if 'concern_addressed' in st.session_state:
            st.success(st.session_state.pop('concern_addressed'))
        with st.expander('Patient alert history',expanded=False):
            st.caption('Saved locally across refreshes and restarts. Each row groups a confirmed incident. At least three finalized flags within ten seconds are required. A new incident requires over 60 seconds without a flag.')
            if records.empty:
                st.info('No recorded alerts in this replay.')
            else:
                display = records.rename(columns={'patient':'Patient ID','caseid':'Case ID',
                    'detector':'Detector','second':'Elapsed seconds','vitals':'Changed vitals',
                    'detected':'First recorded (UTC)','acknowledged':'Addressed (UTC)'}).drop(columns='replay')
                display['Status'] = display['Addressed (UTC)'].notna().map({True:'Concern addressed',False:'Needs attention'})
                st.dataframe(display,hide_index=True,width='stretch')
                st.download_button('Download alert history',display.to_csv(index=False),'alert-history.csv')
        st.divider()
        st.caption('Selected patient · Detailed review')

    label = identity(ids, cid)
    pid_raw = ids.get(cid, 'unavailable')
    pid_display = escape(str(pid_raw))

    masthead_slot.html(
        f"""
        <div class="masthead">
          <div class="masthead-left">
            <strong>Patient monitoring</strong>
            <span class="header-subtitle">Anomaly detection · Powered by Spark and Kafka</span>
          </div>
          <div class="masthead-right">{right_meta}</div>
        </div>
        """
    )
    st.html(
        f"""
        <div class="case-header">
          <div>
            <div class="case-eyebrow">De-identified patient record · subjectid {pid_display} · caseid {cid}</div>
            <h1 class="case-title">{escape(label)}</h1>
            <div class="case-meta">
              Solar8000 nine-channel telemetry · 1 Hz resolution · Active detector: <code>{escape(method)}</code>
              {' · <code>' + str(pending) + '</code> provisional decisions pending sequence closure' if live and pending else ''}
            </div>
          </div>
        </div>
        """
    )

    a, b = df.forest_score, df.svm_score
    norm = 2 * (b - b.min()) / (b.max() - b.min()) - 1 if b.max() > b.min() else b
    flag, score = {
        'Hybrid': (df.anomaly, df.score),
        'Isolation Forest': (a < 0, a),
        'One-Class SVM': (b < 0, norm),
        'Sequence': (df.pattern, df.pattern.astype(int)),
    }[method]
    alert = bool((a < 0).mean() > 0.3 or (b < 0).mean() > 0.3 or df.pattern.mean() > 0.2)
    changed = changes(df)
    differences = changed.any(axis=1)
    alerts = df.index[flag]
    ticks = df.index[differences]
    episodes = group_episodes(df, flag, score, max_gap=5, live=live)
    agreement = detector_agreement(df)
    case_cov = coverage_map.get(cid, {})
    qual_df = signal_quality(df, case_cov)

    if live and folder is not None:
        context = (str(folder), method)
        baselines = st.session_state.setdefault('notification_baselines', {})
        notified = st.session_state.setdefault('notified_incidents', set())
        first_visit = context not in baselines
        if first_visit:
            baselines[context] = {
                int(p.stem): int(pd.read_parquet(p, columns=['time_index']).time_index.max())
                for p in folder.glob('*.parquet') if p.stem.isascii() and p.stem.isdecimal()
            }
        for row in records.itertuples():
            token = (row.replay, row.caseid, row.detector, row.second)
            after_open = row.second > baselines[context].get(row.caseid, -1)
            if not first_visit and after_open and token not in notified and pd.isna(row.acknowledged):
                st.toast(f'{identity(ids,row.caseid)} · Confirmed incident · {row.second} s · {row.vitals}',
                         icon='🚨',duration=10)
            notified.add(token)

    flag_count = int(flag.sum())
    flag_rate = float(flag.mean())
    ledger_cols_cls = 'kpi-ledger'
    provisional_cell = ''

    metrics_column, status_column = st.columns([4, 1.5]) if live else (st.container(), None)
    with metrics_column:
        st.html(
            f"""
            <div class="{ledger_cols_cls}">
              <div class="kpi-cell">
                <div class="kpi-label">Elapsed seconds</div>
                <div class="kpi-value">{len(df):,}</div>
                <div class="kpi-sub">0 to {int(df.time_index.iloc[-1]):,} s</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Flagged seconds</div>
                <div class="kpi-value {'crimson' if flag_count else 'pine'}">{flag_count:,}</div>
                <div class="kpi-sub">{len(episodes)} episode(s) · {escape(method)}</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Flag rate</div>
                <div class="kpi-value">{flag_rate:.2%}</div>
                <div class="kpi-sub">IF/SVM Jaccard {agreement['jaccard_if_svm']:.2f}</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Case threshold</div>
                <div class="kpi-value {'ochre' if alert else 'pine'}">{'Exceeded' if alert else 'Below'}</div>
                <div class="kpi-sub">&gt;30% model or &gt;20% seq.</div>
              </div>
              {provisional_cell}
            </div>
            """
        )
    
    if live:
        with status_column:
            with st.container(border=True, key='provisional_concern_box'):
                st.caption('PROVISIONAL')
                st.metric('Predictions awaiting finalization', f'{pending:,}',label_visibility='collapsed')
                st.caption('Awaiting the sequence window. Addressing a concern does not finalize predictions.')

    tab_overview, tab_episodes, tab_quality, tab_catalog, tab_thesis = st.tabs(
        ['Overview', 'Episodes & drivers', 'Data quality & cohort', 'Parameter catalog (196)', 'Thesis benchmark'],
        key='review_tabs', on_change='rerun',
    )

    with tab_overview:
        if len(alerts):
            i = alerts[-1]
            decision_status = 'provisional' if live and not df.finalized.iat[i] else 'final'
            left_card = f"""
            <div class="incident-card alert">
              <div class="incident-kicker">
                <span>Anomaly alert · {escape(method)}</span>
                <span class="incident-tag">{escape(decision_status)}</span>
              </div>
              <div class="incident-headline">{escape(label)}</div>
              <div class="incident-detail">Latest flag at {int(df.time_index.iat[i]):,} s &nbsp;·&nbsp; score {float(score.iat[i]):.4f}</div>
              <div class="delta-row">{render_delta_chips(describe(df, changed, i))}</div>
            </div>
            """
        else:
            left_card = f"""
            <div class="incident-card clear">
              <div class="incident-kicker">
                <span>Detector status · {escape(method)}</span>
                <span class="incident-tag">clear</span>
              </div>
              <div class="incident-headline">No {escape(method)} flags recorded</div>
              <div class="incident-detail">{escape(label)} &nbsp;·&nbsp; {len(df):,} seconds evaluated so far.</div>
            </div>
            """

        if len(ticks):
            i = ticks[-1]
            right_card = f"""
            <div class="incident-card change">
              <div class="incident-kicker">
                <span>Latest reading change</span>
                <span class="incident-tag">{int(df.time_index.iat[i]):,} s</span>
              </div>
              <div class="incident-headline">Signal delta from previous second</div>
              <div class="incident-detail">Comparing all nine Solar8000 channels against t − 1 s.</div>
              <div class="delta-row">{render_delta_chips(describe(df, changed, i))}</div>
            </div>
            """
        else:
            right_card = """
            <div class="incident-card change">
              <div class="incident-kicker">
                <span>Latest reading change</span>
                <span class="incident-tag">baseline</span>
              </div>
              <div class="incident-headline">No changes since the first reading</div>
              <div class="incident-detail">Subsequent readings repeat the initial baseline values.</div>
            </div>
            """

        threshold_banner = (
            f"""
            <div class="threshold-note">
              <strong>Case alert · {escape(label)}</strong> — Sustained flags exceeded the case threshold
              (&gt;30% Isolation Forest or One-Class SVM, or &gt;20% sequence coverage across the full case so far).
            </div>
            """
            if alert
            else ''
        )

        mode_note = 'Research replay only.' if live else 'Offline evaluation only.'
        st.html(
            f"""
            <div class="incident-grid">{left_card}{right_card}</div>
            {threshold_banner}
            <div class="micro-caption">
              Changes compare all nine signals with the previous second and do not alone establish an anomaly.
              Case threshold uses the full case so far, independent of the selected point detector. {mode_note}
            </div>
            """
        )

        with st.expander('Review changes and alerts'):
            log_type = st.radio('Events', ['Detector flags', 'All changes'], horizontal=True)
            indices = alerts if log_type == 'Detector flags' else ticks
            count = len(indices)
            if count:
                pages = (count + 49) // 50
                page = st.number_input('Page, newest first', 1, pages, 1, disabled=pages == 1)
                page = min(page, pages)
                chosen = indices[::-1][(page - 1) * 50 : page * 50]
                st.caption(f'{count:,} events · page {page} of {pages}')
                rows = [
                    {
                        'Patient ID': ids.get(cid, 'unavailable'),
                        'Case ID': cid,
                        'Second': int(df.time_index.iat[j]),
                        'Flag': bool(flag.iat[j]),
                        'Status': 'Provisional' if live and not df.finalized.iat[j] else 'Final',
                        'Before → after': describe(df, changed, j),
                    }
                    for j in chosen
                ]
                st.html(
                    render_editorial_table(
                        pd.DataFrame(rows),
                        status_col='Status',
                        wrap_cols={'Before → after'},
                        max_height=360,
                    )
                )
            else:
                st.caption('No matching events yet.')

        if not signals:
            st.html(
                """
                <div class="empty-state">
                  <div class="empty-state-title">No vital signs selected</div>
                  <div class="empty-state-sub">Choose one or more Solar8000 channels from the sidebar to render waveforms.</div>
                </div>
                """
            )
        else:
            pills_html = []
            for c in signals:
                short = signal_short(c)
                unit = SIGNAL_UNITS.get(short, '')
                latest_val = format_value(df[c].iloc[-1], short)
                cov_pct = case_cov.get(c)
                is_sparse = cov_pct is not None and cov_pct < 15.0
                cov_text = f'{cov_pct:.1f}% obs.' if cov_pct is not None else 'n/a'
                pill_cls = 'channel-pill sparse' if is_sparse else 'channel-pill'
                pills_html.append(
                    f'<div class="{pill_cls}" title="{escape(SIGNAL_LABELS.get(short, short))}">'
                    f'<div class="channel-pill-top">'
                    f'<span class="channel-name">{escape(short)}</span>'
                    f'<span class="channel-cov">{escape(cov_text)}</span>'
                    f'</div>'
                    f'<div class="channel-val">{escape(latest_val)}'
                    f'<span class="channel-unit">{escape(unit)}</span></div>'
                    f'</div>'
                )
            st.html(
                f"""
                <div class="section-head">
                  <h2 class="section-title">Waveforms</h2>
                  <div class="legend-inline">
                    <span class="leg-item"><span class="leg-line"></span>Measurement</span>
                    <span class="leg-item"><span class="leg-dot"></span>Flagged second</span>
                    <span class="leg-item"><span class="leg-dash"></span>Score (right axis)</span>
                  </div>
                </div>
                <div class="channel-strip">{''.join(pills_html)}</div>
                """
            )

            col_w, col_f = st.columns([2.2, 1], gap='medium')
            with col_w:
                window = st.radio('View', ['Latest 300 seconds', 'Entire case', 'Around a flag'], horizontal=True)
            view = df
            with col_f:
                if window == 'Latest 300 seconds':
                    view = df.tail(300)
                elif window == 'Around a flag' and flag.any():
                    center = st.selectbox('Flagged second', df.time_index[flag].tolist()[::-1])
                    view = df[df.time_index.between(center - 100, center + 100)]
                elif window == 'Around a flag':
                    st.caption('No flags from this detector.')

            hits = view[flag.loc[view.index]]
            fig = build_waveform_figure(view, hits, score, signals, method, theme)
            st.plotly_chart(fig, key=f'waveforms-{cid}-{folder}', width='stretch', config=PLOTLY_CONFIG)
            st.html(
                '<div class="micro-caption">'
                'Latest channel readout pills display the final value in the loaded window alongside raw source observation coverage prior to gap filling. '
                'SVM display scores are normalized per case to [−1, 1].'
                '</div>'
            )

            st.html(
                f"""
                <div class="section-head">
                  <h2 class="section-title">Multivariate patterns</h2>
                  <div class="legend-inline">
                    <span class="leg-item"><span style="width:12px;height:10px;background:{theme['overlay_swatch_bg']};border:1px solid {theme['overlay_swatch_border']};display:inline-block;"></span>Sequence window (≥60 / 100 s)</span>
                  </div>
                </div>
                <p class="section-sub">Standardized z-score overlay across selected channels relative to the full case mean and standard deviation.</p>
                """
            )
            overlay = build_overlay_figure(df, view, signals, theme)
            st.plotly_chart(overlay, key=f'overlay-{cid}-{folder}', width='stretch', config=PLOTLY_CONFIG)
            pattern_in_view = bool(view.pattern.any())
            st.html(
                f'<div class="micro-caption">'
                f'{"Shaded bands mark 100-second windows with at least 60 suspicious readings." if pattern_in_view else "No qualifying sequence window appears in the current view."}'
                f'</div>'
            )

    with tab_episodes:
        st.html(
            '<div class="section-head" style="border-top:none;margin-top:0;padding-top:0;">'
            '<h2 class="section-title">Ensemble agreement</h2></div>'
            '<p class="section-sub">Overlap between Isolation Forest and One-Class SVM flags across the full case so far.</p>'
        )
        st.html(
            f"""
            <div class="kpi-ledger">
              <div class="kpi-cell">
                <div class="kpi-label">Both IF &amp; SVM</div>
                <div class="kpi-value crimson">{agreement['both_if_svm']:,}</div>
                <div class="kpi-sub">Cross-model consensus</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Forest only</div>
                <div class="kpi-value">{agreement['forest_only']:,}</div>
                <div class="kpi-sub">Tree-isolation flags</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">SVM only</div>
                <div class="kpi-value">{agreement['svm_only']:,}</div>
                <div class="kpi-sub">Kernel-boundary flags</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">IF / SVM Jaccard</div>
                <div class="kpi-value">{agreement['jaccard_if_svm']:.2f}</div>
                <div class="kpi-sub">Intersection ÷ union</div>
              </div>
            </div>
            """
        )
        st.plotly_chart(build_agreement_figure(agreement, theme), width='stretch', config=PLOTLY_CONFIG)

        st.html(
            '<div class="section-head">'
            f'<h2 class="section-title">Grouped anomaly episodes ({len(episodes)})</h2></div>'
            '<p class="section-sub">Adjacent flagged seconds (gaps ≤ 5 s bridged) clustered into reviewable clinical episodes.</p>'
        )
        if not episodes:
            st.html(
                """
                <div class="empty-state">
                  <div class="empty-state-title">No episodes detected</div>
                  <div class="empty-state-sub">Switch detectors in the sidebar or inspect another case to review flagged intervals.</div>
                </div>
                """
            )
        else:
            ep_rows = [
                {
                    'Episode': ep.episode_id,
                    'Start (s)': ep.start_s,
                    'End (s)': ep.end_s,
                    'Duration (s)': ep.duration_s,
                    'Flagged (s)': ep.flagged_seconds,
                    'Peak (s)': ep.peak_second,
                    'Peak score': round(ep.peak_score, 4),
                    'IF & SVM %': round(ep.agreement_rate * 100.0, 0),
                    'Top deviations': ep.top_drivers,
                    'Status': ep.status,
                }
                for ep in episodes
            ]
            st.html(
                render_editorial_table(
                    pd.DataFrame(ep_rows),
                    status_col='Status',
                    wrap_cols={'Top deviations'},
                    max_height=340,
                )
            )

            ep_choice = st.selectbox(
                'Inspect episode',
                episodes,
                format_func=lambda e: (
                    f'Episode {e.episode_id} · {e.start_s:,}–{e.end_s:,} s '
                    f'({e.flagged_seconds} flagged s · peak {e.peak_second:,} s · {e.top_drivers})'
                ),
            )
            peak_matches = df.index[df['time_index'] == ep_choice.peak_second]
            peak_pos = int(peak_matches[0]) if len(peak_matches) else 0
            z_df = channel_zscores(df, peak_pos)

            st.html(
                '<div class="section-head">'
                f'<h2 class="section-title">Episode {ep_choice.episode_id} · peak at {ep_choice.peak_second:,} s</h2></div>'
                '<p class="section-sub">Signed deviation context relative to the full-case baseline. Deviations are descriptive and do not establish model causation.</p>'
            )
            col_drv, col_ctx = st.columns([1.05, 1.35], gap='medium')
            with col_drv:
                st.plotly_chart(build_driver_figure(z_df, theme), width='stretch', config=PLOTLY_CONFIG)
            with col_ctx:
                focus_cols = z_df['column'].head(3).tolist()
                st.plotly_chart(
                    build_episode_context_figure(
                        df,
                        ep_choice.start_s,
                        ep_choice.end_s,
                        ep_choice.peak_second,
                        flag,
                        focus_cols,
                        theme,
                    ),
                    width='stretch',
                    config=PLOTLY_CONFIG,
                )

    with tab_quality:
        sparse_n = int((qual_df['Status'] == 'Sparse source').sum())
        artifact_n = int(qual_df['Out-of-range s'].sum())
        mean_obs = float(qual_df['Observed %'].dropna().mean()) if qual_df['Observed %'].notna().any() else None
        st.html(
            '<div class="section-head" style="border-top:none;margin-top:0;padding-top:0;">'
            '<h2 class="section-title">Signal quality &amp; artifact audit</h2></div>'
            '<p class="section-sub">Source observation coverage prior to forward/backward fill, flatline repetition, and readings outside broad physiological bounds (e.g., line flushes at −20 mmHg).</p>'
        )
        st.html(
            f"""
            <div class="kpi-ledger">
              <div class="kpi-cell">
                <div class="kpi-label">Mean raw coverage</div>
                <div class="kpi-value">{f'{mean_obs:.1f}%' if mean_obs is not None else 'n/a'}</div>
                <div class="kpi-sub">Before gap filling</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Sparse channels</div>
                <div class="kpi-value {'ochre' if sparse_n else 'pine'}">{sparse_n}</div>
                <div class="kpi-sub">&lt;15% raw observations</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Out-of-range total</div>
                <div class="kpi-value {'crimson' if artifact_n else 'pine'}">{artifact_n:,}</div>
                <div class="kpi-sub">Channel-seconds outside bounds</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Channels checked</div>
                <div class="kpi-value">{len(VITALS)}</div>
                <div class="kpi-sub">Solar8000 telemetry</div>
              </div>
            </div>
            """
        )
        st.plotly_chart(build_quality_figure(qual_df, theme), width='stretch', config=PLOTLY_CONFIG)
        st.html(render_editorial_table(qual_df, status_col='Status', max_height=420))

        st.html(
            '<div class="section-head">'
            '<h2 class="section-title">Held-out cohort comparison</h2></div>'
            '<p class="section-sub">Side-by-side summary across all cases available in the current data source.</p>'
        )
        if live and folder is not None:
            cohort_frames = [
                pd.read_parquet(p)
                for p in sorted(
                    (x for x in folder.glob('*.parquet') if x.stem.isdigit()),
                    key=lambda x: int(x.stem),
                )
            ]
            cohort_df = pd.concat(cohort_frames, ignore_index=True) if cohort_frames else df
        else:
            cohort_df = data
        st.html(render_editorial_table(cohort_summary(cohort_df, ids, coverage_map), max_height=320))

    with tab_catalog:
        ext_path = Path('data/extended_data.csv')
        ext_mtime = ext_path.stat().st_mtime if ext_path.exists() else 0.0
        cat_df = cached_catalog(ext_mtime)
        if cat_df.empty:
            st.html(
                """
                <div class="empty-state">
                  <div class="empty-state-title">No local VitalDB track catalog found</div>
                  <div class="empty-state-sub">Run download.py to cache data/raw/trks.csv and inspect all 196 intraoperative parameters.</div>
                </div>
                """
            )
        else:
            dev_df = device_summary(cat_df)
            total_p = len(cat_df)
            numeric_p = int((cat_df['Type'] == 'Numeric').sum())
            wave_p = int((cat_df['Type'] == 'Waveform').sum())
            active_p = int(cat_df['Status'].str.startswith('Active').sum())
            cohort_ready_p = int((cat_df['cohort_count'] > 0).sum())
            st.html(
                '<div class="section-head" style="border-top:none;margin-top:0;padding-top:0;">'
                '<h2 class="section-title">VitalDB intraoperative parameter catalog</h2></div>'
                '<p class="section-sub">Complete inventory of all parameters in the cached VitalDB track catalog across 6,388 surgical cases, mapped against your 10-case sample.</p>'
            )
            st.html(
                f"""
                <div class="kpi-ledger cols-5">
                  <div class="kpi-cell">
                    <div class="kpi-label">Total parameters</div>
                    <div class="kpi-value">{total_p}</div>
                    <div class="kpi-sub">Across {len(dev_df)} devices</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Numeric channels</div>
                    <div class="kpi-value">{numeric_p}</div>
                    <div class="kpi-sub">Tabular 1 Hz-ready</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Raw waveforms</div>
                    <div class="kpi-value ochre">{wave_p}</div>
                    <div class="kpi-sub">62.5–500 Hz signals</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">In 10-case sample</div>
                    <div class="kpi-value">{cohort_ready_p}</div>
                    <div class="kpi-sub">Present in ≥1 case</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Active in pipeline</div>
                    <div class="kpi-value pine">{active_p}</div>
                    <div class="kpi-sub">Core 9 + extended</div>
                  </div>
                </div>
                """
            )
            st.plotly_chart(build_device_figure(dev_df, theme), width='stretch', config=PLOTLY_CONFIG)

            if ext_path.exists():
                ext_df = pd.read_csv(ext_path)
                ext_case = ext_df[ext_df['caseid'] == cid].sort_values('time_index')
                ext_cols = [c for c in ext_df.columns if c not in ('caseid', 'time_index')]
                if not ext_case.empty and ext_cols:
                    st.html(
                        '<div class="section-head">'
                        f'<h2 class="section-title">Extended multi-device signals ({len(ext_cols)} active)</h2></div>'
                        '<p class="section-sub">Inspect any downloaded VitalDB numeric parameter for the active case alongside the Core 9 replay.</p>'
                    )
                    pick_ext = st.multiselect(
                        'Extended parameters to plot',
                        ext_cols,
                        default=[c for c in ('Solar8000/PLETH_SPO2', 'BIS/BIS', 'Primus/MAC', 'Orchestra/RFTN20_RATE') if c in ext_cols][:3] or ext_cols[:2],
                    )
                    if pick_ext:
                        ext_view = ext_case.tail(600)
                        n_ext = len(pick_ext)
                        ext_fig = make_subplots(rows=n_ext, cols=1, shared_xaxes=True, vertical_spacing=min(0.06, 0.34 / max(n_ext, 1)) if n_ext > 1 else 0.04)
                        for idx_e, col_e in enumerate(pick_ext, 1):
                            ext_fig.add_trace(
                                go.Scattergl(
                                    x=ext_view['time_index'],
                                    y=ext_view[col_e],
                                    name=col_e,
                                    line=dict(color=theme['accent'], width=1.35),
                                    hovertemplate=f'<b>{col_e}</b> %{{y:.2f}}<extra></extra>',
                                ),
                                idx_e,
                                1,
                            )
                            ext_fig.update_yaxes(
                                title_text=col_e.split('/')[-1],
                                title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
                                tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
                                showgrid=True,
                                gridcolor=theme['grid_y'],
                                row=idx_e,
                                col=1,
                            )
                            ext_fig.update_xaxes(
                                showgrid=True,
                                gridcolor=theme['grid_x'],
                                tickfont=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_muted']),
                                row=idx_e,
                                col=1,
                            )
                        ext_fig.update_xaxes(
                            title_text='Elapsed seconds (latest 600 s)',
                            title_font=dict(family='IBM Plex Mono, monospace', size=10, color=theme['ink_secondary']),
                            row=n_ext,
                            col=1,
                        )
                        apply_chart_theme(ext_fig, height=max(240, 185 * n_ext), theme=theme)
                        ext_fig.update_layout(showlegend=False)
                        st.plotly_chart(ext_fig, width='stretch', config=PLOTLY_CONFIG)
            else:
                st.html(
                    """
                    <div class="threshold-note">
                      <strong>Extended numeric tracks not downloaded yet</strong> — Run
                      <code>make extend</code> (or <code>.venv/bin/python extend.py --preset cohort77</code>)
                      to download all 77 numeric parameters present in your 10-case sample
                      (including <code>PLETH_SPO2</code>, <code>BIS</code>, <code>MAC</code>,
                      <code>SEVO</code>, <code>PEEP</code>, <code>RFTN20_RATE</code>, and more)
                      directly into <code>data/extended_data.csv</code>.
                    </div>
                    """
                )

            col_d, col_s, col_q = st.columns([1.05, 1.15, 1.4], gap='medium')
            with col_d:
                dev_filter = st.selectbox('Device family', ['All devices'] + dev_df['Device'].tolist())
            with col_s:
                status_filter = st.selectbox(
                    'Status',
                    [
                        'All statuses',
                        'Active · Core 9',
                        'Active · Extended',
                        'Ready · Universal',
                        'Ready · Partial',
                        'Waveform (raw)',
                        'Cohort absent',
                    ],
                )
            with col_q:
                query = st.text_input('Search parameter', placeholder='e.g. SPO2, BIS, SEVO, PEEP')

            filtered = cat_df.copy()
            if dev_filter != 'All devices':
                filtered = filtered[filtered['Device'] == dev_filter]
            if status_filter != 'All statuses':
                filtered = filtered[filtered['Status'] == status_filter]
            if query.strip():
                q_low = query.strip().lower()
                filtered = filtered[
                    filtered['Parameter'].str.lower().str.contains(q_low, na=False)
                    | filtered['Domain'].str.lower().str.contains(q_low, na=False)
                ]

            display_cols = ['Parameter', 'Device', 'Type', 'Domain', 'Dataset cases', 'Dataset %', 'Cohort cases', 'Status']
            st.caption(f'Showing {len(filtered)} of {total_p} VitalDB intraoperative parameters')
            st.html(render_editorial_table(filtered[display_cols], status_col='Status', max_height=460))

    with tab_thesis:
        st.html(
            '<div class="section-head" style="border-top:none;margin-top:0;padding-top:0;">'
            '<h2 class="section-title">Thesis benchmark &amp; audit</h2></div>'
            '<p class="section-sub">'
            '<strong>Real-Time Anomaly Detection in Patient Vitals on Big Data Using Apache Spark</strong> '
            '· Research methodology and implementation comparison.'
            '</p>'
        )

        scope_df = df if live else data
        scope_label = f'Active replay · {label}' if live else 'All held-out cases (4, 10, 32)'
        live_metrics, rule_df, eval_sum = evaluate_models(scope_df)
        best_roc = f"{live_metrics['ROC AUC'].dropna().max():.3f}" if live_metrics['ROC AUC'].notna().any() else '—'
        st.html(
            f"""
            <div class="kpi-ledger">
              <div class="kpi-cell">
                <div class="kpi-label">Evaluated rows</div>
                <div class="kpi-value">{eval_sum['rows']:,}</div>
                <div class="kpi-sub">{escape(scope_label)}</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Rule-positive s</div>
                <div class="kpi-value crimson">{eval_sum['rule_positive']:,}</div>
                <div class="kpi-sub">Reference rule threshold</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Best live Precision</div>
                <div class="kpi-value pine">{live_metrics['Precision'].max():.3f}</div>
                <div class="kpi-sub">vs 0.950 thesis Table 4.1</div>
              </div>
              <div class="kpi-cell">
                <div class="kpi-label">Best live ROC AUC</div>
                <div class="kpi-value">{best_roc}</div>
                <div class="kpi-sub">vs 0.950 thesis Table 4.1</div>
              </div>
            </div>
            """
        )

        st.caption('Live computed metrics (transparent rule-based reference labels — not clinician ground truth)')
        st.html(render_editorial_table(live_metrics, max_height=220))
        st.caption('Thesis-reported Table 4.1 (p. 48 · original Rule-Based_Anomaly_Labels.csv absent locally)')
        st.html(render_editorial_table(pd.DataFrame(THESIS_TABLE_4_1), max_height=220))

        st.plotly_chart(build_metrics_figure(live_metrics, theme), width='stretch', config=PLOTLY_CONFIG)
        st.html(
            '<div class="micro-caption">'
            'Why is live Recall lower than Thesis Table 4.1? The saved models use conservative unsupervised thresholds '
            '(<code>contamination=0.01</code>, <code>nu=0.005</code>), achieving high precision by flagging only the most extreme ~0.5–1.8% of seconds '
            'rather than every mild sustained rule violation.'
            '</div>'
        )
        with st.expander('Reference clinical rule thresholds breakdown'):
            st.html(render_editorial_table(rule_df, max_height=280))

        st.html(
            '<div class="section-head">'
            '<h2 class="section-title">Correlation matrix &amp; redundancy audit (Section 3.5.1)</h2></div>'
            '<p class="section-sub">Pearson correlation across active Core 9 signals (plus <code>Solar8000/INCO2</code> from extended data when present), flagging pairs with |r| &gt; 0.8.</p>'
        )
        corr_input = scope_df.copy()
        corr_cols = list(VITALS)
        ext_path = Path('data/extended_data.csv')
        if ext_path.exists():
            try:
                ext_sub = pd.read_csv(ext_path, usecols=['caseid', 'time_index', 'Solar8000/INCO2'])
                corr_input = corr_input.merge(ext_sub, on=['caseid', 'time_index'], how='left')
                if corr_input['Solar8000/INCO2'].notna().any():
                    corr_input['Solar8000/INCO2'] = corr_input['Solar8000/INCO2'].ffill().bfill()
                    corr_cols.append('Solar8000/INCO2')
            except Exception:
                pass
        corr_df, high_pairs = correlation_audit(corr_input, corr_cols, threshold=0.8)
        col_c1, col_c2 = st.columns([1.35, 1], gap='medium')
        with col_c1:
            if not corr_df.empty:
                st.plotly_chart(build_corr_heatmap(corr_df, theme), width='stretch', config=PLOTLY_CONFIG)
        with col_c2:
            st.caption(f'Pairs exceeding |r| > 0.8 ({len(high_pairs)})')
            if high_pairs.empty:
                st.caption('No pairs exceed |r| > 0.8 in this scope.')
            else:
                st.html(render_editorial_table(high_pairs, max_height=340))

        st.html(
            '<div class="section-head">'
            f'<h2 class="section-title">Table 3.1 features &amp; fallback audit · Case ID {cid}</h2></div>'
            '<p class="section-sub">All 10 thesis-selected features, importance scores, primary raw coverage, and best downloaded alternate channel.</p>'
        )
        fb_df = fallback_audit(cid)
        if not fb_df.empty:
            st.html(render_editorial_table(fb_df, status_col='Status', max_height=420))
        else:
            st.caption('Coverage files unavailable for this case.')

        st.html(
            '<div class="section-head">'
            '<h2 class="section-title">V2 pipeline ablation study</h2></div>'
            '<p class="section-sub">Controlled progression from Core 9 baseline through <code>INCO2</code> + Table 3.1 fallback, artifact filtering, calibrated thresholds, and Clinical 21 channels—evaluated on the exact same held-out cases (4, 10, 32) and reference labels.</p>'
        )
        ab_path = Path('outputs/v2/ablation_summary.csv')
        fb_log_path = Path('outputs/v2/fallback_log.json')
        if ab_path.exists() and fb_log_path.exists():
            ab_df = pd.read_csv(ab_path)
            ab_meta = json.loads(fb_log_path.read_text())
            v1_h = ab_df[(ab_df['Config'].str.startswith('V1')) & (ab_df['Model'] == 'Hybrid')].iloc[0]
            best_h = ab_df[ab_df['Model'] == 'Hybrid'].sort_values('F1', ascending=False).iloc[0]
            f1_mult = (float(best_h['F1']) / float(v1_h['F1'])) if float(v1_h['F1']) > 0 else 0.0
            rec_mult = (float(best_h['Recall']) / float(v1_h['Recall'])) if float(v1_h['Recall']) > 0 else 0.0
            st.html(
                f"""
                <div class="kpi-ledger">
                  <div class="kpi-cell">
                    <div class="kpi-label">Best Hybrid F1</div>
                    <div class="kpi-value pine">{best_h['F1']:.3f}</div>
                    <div class="kpi-sub">vs {v1_h['F1']:.3f} V1 ({f1_mult:.1f}×)</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Best Hybrid Recall</div>
                    <div class="kpi-value">{best_h['Recall']:.3f}</div>
                    <div class="kpi-sub">vs {v1_h['Recall']:.3f} V1 ({rec_mult:.1f}×)</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Artifacts cleaned</div>
                    <div class="kpi-value crimson">{int(ab_meta['artifacts_replaced_10ch']):,}</div>
                    <div class="kpi-sub">Channel-s across 10 features</div>
                  </div>
                  <div class="kpi-cell">
                    <div class="kpi-label">Fallbacks applied</div>
                    <div class="kpi-value">{len(ab_meta['fallbacks'])}</div>
                    <div class="kpi-sub">Case 32 ART → NIBP (+37%)</div>
                  </div>
                </div>
                """
            )
            st.plotly_chart(build_ablation_figure(ab_df, theme), width='stretch', config=PLOTLY_CONFIG)
            st.html(render_editorial_table(ab_df, max_height=430))
            if ab_meta['fallbacks']:
                st.caption('Table 3.1 alternate-channel substitutions applied automatically across the cohort')
                st.html(render_editorial_table(pd.DataFrame(ab_meta['fallbacks']), max_height=220))
            st.html(
                '<div class="micro-caption">'
                'Note: V1 Isolation Forest shows higher ROC AUC (0.894) on unmodified rule labels partly because Case 32’s sparse ART channel (5.2%) stays stuck in the same out-of-range zone used by those rules. '
                'Replacing it with clean NIBP (42.2%) and filtering flushes removes that circularity, and V2b’s artifact filter then lifts IF ROC AUC from 0.755 → 0.781. '
                'At calibrated operating points (V2c–V2e), the Hybrid ensemble outperforms both individual detectors in F1.'
                '</div>'
            )
        else:
            st.caption('Run `make ablation` to generate outputs/v2/ablation_summary.csv.')

        st.html(
            '<div class="section-head">'
            '<h2 class="section-title">Thesis-vs-implementation audit &amp; errata</h2></div>'
            '<p class="section-sub">Key algorithmic differences, missing artifacts, and minor text/security items identified while reviewing the report.</p>'
        )
        st.html(
            render_editorial_table(
                pd.DataFrame(THESIS_AUDIT_NOTES),
                status_col='Status',
                wrap_cols={'Detail'},
                max_height=420,
            )
        )

    exported = df.assign(subjectid=ids.get(cid, pd.NA))
    diagnostic_payload = json.dumps(
        {
            'subjectid': None if pd.isna(ids.get(cid, pd.NA)) else int(ids[cid]),
            'caseid': int(cid),
            'source': 'kafka_replay' if live else 'incremental_evaluation',
            'detector': method,
            'seconds': len(df),
            'agreement': agreement,
            'episodes': [ep.__dict__ for ep in episodes],
            'signal_quality': qual_df.to_dict(orient='records'),
        },
        indent=2,
    )
    st.html('<div class="footer-divider"></div>')
    col_foot_l, col_foot_j, col_foot_r = st.columns([2.6, 1, 1], vertical_alignment='center')
    with col_foot_l:
        st.html(
            '<div class="footer-caption">'
            'VitalDB Open Dataset · <em>Scientific Data</em> (2022) · '
            'Local research prototype — not validated for clinical alerting.'
            '</div>'
        )
    with col_foot_j:
        st.download_button(
            'Export report JSON',
            diagnostic_payload,
            f'patient-{ids.get(cid, "unknown")}-case-{cid}-diagnostics.json',
            width='stretch',
        )
    with col_foot_r:
        st.download_button(
            'Export case CSV',
            exported.to_csv(index=False),
            f'patient-{ids.get(cid, "unknown")}-case-{cid}.csv',
            width='stretch',
        )


review()
