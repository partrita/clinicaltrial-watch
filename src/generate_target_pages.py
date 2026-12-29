"""Generate Quarto dashboard pages for clinical trial monitoring.

The website is bilingual: English is the default site at the repository root
(``index.qmd``, ``targets/``, ``trials/``, ``_quarto.yml``) and Korean is an
optional second site under ``ko/`` (``ko/index.qmd``, ``ko/targets/``,
``ko/trials/``, ``ko/_quarto.yml``). Both sites are rebuilt from the same data
on every run so scheduled updates stay in sync.
"""

import json
import os
import re
from typing import Any

import yaml

try:
    from utils import (
        DEFAULT_LANG,
        atomic_write,
        check_file_size,
        escape_html,
        load_target_status_summary,
        normalize_lang,
        render_trial_history_body,
        sanitize_id,
    )
except ImportError:
    from src.utils import (
        DEFAULT_LANG,
        atomic_write,
        check_file_size,
        escape_html,
        load_target_status_summary,
        normalize_lang,
        render_trial_history_body,
        sanitize_id,
    )

STATUS_COLORS = {
    "RECRUITING": "#198754",
    "ACTIVE_NOT_RECRUITING": "#0dcaf0",
    "ENROLLING_BY_INVITATION": "#20c997",
    "NOT_YET_RECRUITING": "#ffc107",
    "COMPLETED": "#6c757d",
    "SUSPENDED": "#dc3545",
    "TERMINATED": "#dc3545",
    "WITHDRAWN": "#dc3545",
    "NO_LONGER_AVAILABLE": "#adb5bd",
    "AVAILABLE": "#adb5bd",
    "UNKNOWN": "#ced4da",
}

STATUS_LABELS = {
    "en": {
        "RECRUITING": "Recruiting",
        "ACTIVE_NOT_RECRUITING": "Active, not recruiting",
        "ENROLLING_BY_INVITATION": "Enrolling by invitation",
        "NOT_YET_RECRUITING": "Not yet recruiting",
        "COMPLETED": "Completed",
        "SUSPENDED": "Suspended",
        "TERMINATED": "Terminated",
        "WITHDRAWN": "Withdrawn",
        "NO_LONGER_AVAILABLE": "No longer available",
        "AVAILABLE": "Available",
        "UNKNOWN": "Unknown",
    },
    "ko": {
        "RECRUITING": "모집 중",
        "ACTIVE_NOT_RECRUITING": "진행 중(비모집)",
        "ENROLLING_BY_INVITATION": "초청 모집",
        "NOT_YET_RECRUITING": "모집 예정",
        "COMPLETED": "완료",
        "SUSPENDED": "중단",
        "TERMINATED": "조기종료",
        "WITHDRAWN": "철회",
        "NO_LONGER_AVAILABLE": "더 이상 이용 불가",
        "AVAILABLE": "이용 가능",
        "UNKNOWN": "알 수 없음",
    },
}

ACTIVE_STATUSES = {
    "RECRUITING",
    "ACTIVE_NOT_RECRUITING",
    "NOT_YET_RECRUITING",
    "ENROLLING_BY_INVITATION",
}

STATUS_PRIORITY = {
    "RECRUITING": 0,
    "NOT_YET_RECRUITING": 1,
    "ENROLLING_BY_INVITATION": 2,
    "ACTIVE_NOT_RECRUITING": 3,
}

# ---------------------------------------------------------------------------
# UI strings for every generated page, per language.
# ---------------------------------------------------------------------------

UI_INDEX: dict[str, dict[str, str]] = {
    "en": {
        "intro": "Track clinical trial status and changes for each target in one place.",
        "kpi_targets": "Tracked targets",
        "kpi_total": "Total trials",
        "kpi_recruiting": "🟢 Recruiting",
        "kpi_changes": "⚡ Changes detected",
        "changed_badge": "Changed {n}",
        "stat_total": "Trials",
        "stat_recruiting": "Recruiting",
        "stat_ongoing": "Active",
        "recent_heading": "## 🕘 Recent changes",
        "no_changes": "_No changes recorded yet._",
    },
    "ko": {
        "intro": "한 곳에서 타겟별 임상시험 현황과 변경사항을 확인하세요.",
        "kpi_targets": "추적 타겟",
        "kpi_total": "총 임상",
        "kpi_recruiting": "🟢 모집 중",
        "kpi_changes": "⚡ 변경 감지",
        "changed_badge": "변경 {n}",
        "stat_total": "총 임상",
        "stat_recruiting": "모집 중",
        "stat_ongoing": "진행 중",
        "recent_heading": "## 🕘 최근 변경사항",
        "no_changes": "_아직 기록된 변경사항이 없습니다._",
    },
}

UI_TARGET: dict[str, dict[str, str]] = {
    "en": {
        "kpi_total": "Registered trials",
        "kpi_recruiting": "🟢 Recruiting",
        "kpi_other_active": "🔵 Active (not recruiting)",
        "kpi_done": "⚪ Completed / stopped",
        "kpi_changed": "⚡ Changed recently",
        "heading_active": "## 🟢 Currently active trials ({n})",
        "table_active_header": "| Trial ID | Status | Phase | Sponsor | Start | Est. completion | Enrollment |",
        "no_active": "_No active trials are currently tracked._",
        "heading_changed": "## ⚡ Recently detected changes",
        "changed_summary": "_Changes were detected in **{n}** trials in the latest monitoring run. Click a trial to see its before/after details._",
        "table_changed_header": "| Trial ID | Detected | Status | Phase | Sponsor | Last update |",
        "no_changed": "_No changed trials were detected. New changes will appear in this section._",
        "tab_daily_log": "### Daily change log",
        "no_daily_log": "_No daily change log has been recorded yet._",
        "tab_trial_history": "### Per-trial change details",
        "no_trial_history": "_No per-trial change details have been recorded since the initial collection yet._",
        "heading_all": "## 📋 All trials ({n})",
        "table_all_header": "| Trial ID | Update | Status | Phase | Sponsor | Conditions | Start | Est. completion | Enrollment |",
        "heading_dist": "## 📊 Distribution",
        "tab_status": "### Recruitment status",
        "tab_phase": "### Development phase",
        "tab_sponsor": "### Top sponsors",
        "chart_status_title": "Recruitment status distribution",
        "chart_phase_title": "Clinical phase distribution",
        "chart_sponsor_title": "Top 10 sponsors",
        "btn_all_csv": "📥 Download all trial data (CSV)",
        "btn_summary_csv": "📥 Download summary data (CSV)",
    },
    "ko": {
        "kpi_total": "총 등록 임상",
        "kpi_recruiting": "🟢 모집 중",
        "kpi_other_active": "🔵 진행 중(비모집)",
        "kpi_done": "⚪ 완료/중단",
        "kpi_changed": "⚡ 최근 변경 감지",
        "heading_active": "## 🟢 현재 진행 중인 임상 ({n}개)",
        "table_active_header": "| Trial ID | 상태 | 단계 | Sponsor | 시작일 | 종료 예정 | 인원 |",
        "no_active": "_현재 진행 중인 임상이 없습니다._",
        "heading_changed": "## ⚡ 최근 변경 감지",
        "changed_summary": "_최근 모니터링 실행에서 **{n}개** 임상의 변동이 감지되었습니다. 클릭하면 상세 변경 내역(Before/After)을 볼 수 있습니다._",
        "table_changed_header": "| Trial ID | 감지일 | 상태 | 단계 | Sponsor | 최근 업데이트 |",
        "no_changed": "_변경이 감지된 임상이 없습니다. 새로운 변동이 감지되면 이 섹션에 표시됩니다._",
        "tab_daily_log": "### 일별 변경 로그",
        "no_daily_log": "_기록된 일별 변경 로그가 없습니다._",
        "tab_trial_history": "### 임상별 상세 변경내역",
        "no_trial_history": "_아직 초기 수집 이후의 개별 임상 변경내역이 없습니다._",
        "heading_all": "## 📋 전체 임상 목록 ({n}개)",
        "table_all_header": "| Trial ID | Update | Status | Phases | Sponsor | Conditions | 시작일 | 종료 예정 | 인원 |",
        "heading_dist": "## 📊 현황 분포",
        "tab_status": "### 모집 상태",
        "tab_phase": "### 개발 단계",
        "tab_sponsor": "### 주요 스폰서",
        "chart_status_title": "모집 상태 분포",
        "chart_phase_title": "임상 단계 분포",
        "chart_sponsor_title": "주요 스폰서 TOP 10",
        "btn_all_csv": "📥 전체 데이터 다운로드 (CSV)",
        "btn_summary_csv": "📥 요약 데이터 다운로드 (CSV)",
    },
}

UI_TRIAL: dict[str, dict[str, str]] = {
    "en": {
        "title": "{trial_id} change history",
        "enrollment": "Enrollment",
        "period": "Period",
        "view_on_ctgov": "View on ClinicalTrials.gov",
    },
    "ko": {
        "title": "{trial_id} 변경 이력",
        "enrollment": "모집 인원",
        "period": "기간",
        "view_on_ctgov": "ClinicalTrials.gov에서 보기",
    },
}

# Navbar and project configuration per language.
NAV_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "home": "Home",
        "targets": "Targets",
        "switch": "한국어",
        "switch_href": "ko/index.html",
    },
    "ko": {
        "home": "홈",
        "targets": "타겟",
        "switch": "English",
        "switch_href": "../index.html",
    },
}

# Output locations of each language's generated site (relative to repo root).
SITE_PATHS: dict[str, dict[str, str]] = {
    "en": {
        "index": "index.qmd",
        "targets_dir": "targets",
        "trials_dir": "trials",
        "quarto": "_quarto.yml",
        "output_dir": "docs",
        "data_prefix": "../data/targets/",
    },
    "ko": {
        "index": "ko/index.qmd",
        "targets_dir": "ko/targets",
        "trials_dir": "ko/trials",
        "quarto": "ko/_quarto.yml",
        "output_dir": "../docs/ko",
        "data_prefix": "../../data/targets/",
    },
}

_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")

# Makes Korean pages, which are rendered from the ko/ Quarto project, run with
# the repository root as working directory (same as the English project).
_KO_ROOT_SETUP = (
    "import os as _os\n"
    "import sys as _sys\n"
    "if _os.path.basename(_os.path.abspath(_os.getcwd())) == \"ko\":\n"
    "    _os.chdir(\"..\")\n"
    "    if _os.getcwd() not in _sys.path:\n"
    "        _sys.path.insert(0, _os.getcwd())\n"
)


def describe_target(name: str, description: str | None, lang: str = DEFAULT_LANG) -> str:
    """Return a target description written in the requested language.

    ``trials.yaml`` descriptions may be written in either language; when the
    stored text is not in the requested language a default sentence is used.
    """
    language = normalize_lang(lang)
    text = (description or "").strip()
    has_hangul = bool(_HANGUL_RE.search(text))
    if language == "ko":
        return text if (text and has_hangul) else f"{name} 타겟 임상시험 모니터링"
    if text and not has_hangul:
        return text
    return f"Monitoring clinical trials that target {name}."


def load_trials_yaml(path: str = "trials.yaml") -> list[dict[str, Any]]:
    """Load trials configuration from YAML file."""
    if not os.path.exists(path):
        return []

    # Security enhancement: Check file size before loading to prevent DoS (CWE-400)
    check_file_size(path)

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        return []
    except (yaml.YAMLError, OSError) as e:
        print(f"Error: Failed to load trials YAML {path}: {e}")
        raise

    if data is None:
        return []

    if not isinstance(data, dict):
        print(f"Error: {path} is not a valid YAML dictionary.")
        raise TypeError(f"{path} must be a dictionary")

    if "targets" in data and isinstance(data["targets"], list):
        return data["targets"]

    return []


def discover_all_targets() -> list[dict[str, Any]]:
    """Discover all targets from trials.yaml and data/targets directory."""
    targets_dict = {}
    MAX_TARGETS = 100

    # 1. Load from trials.yaml
    for t in load_trials_yaml():
        # Security enhancement: Limit total number of targets to prevent DoS (CWE-400)
        if len(targets_dict) >= MAX_TARGETS:
            break

        if not isinstance(t, dict):
            continue
        name = t.get("name")
        if not name:
            continue

        # Security enhancement: Use sanitized ID as key to prevent path collisions
        target_id = sanitize_id(name).lower()
        if target_id in targets_dict:
            continue

        targets_dict[target_id] = {
            "name": name,
            "description": t.get("description", ""),
        }

    # 2. Discover from data/targets directory
    targets_dir = "data/targets"
    if os.path.exists(targets_dir):
        try:
            entries = sorted(os.listdir(targets_dir))
        except OSError:
            entries = []

        for entry in entries:
            if len(targets_dict) >= MAX_TARGETS:
                break

            target_path = os.path.join(targets_dir, entry)
            if not os.path.isdir(target_path):
                continue

            dir_sanitized_id = sanitize_id(entry).lower()
            if dir_sanitized_id in targets_dict:
                continue

            summary_file = os.path.join(target_path, "status_summary.json")
            target_name = entry
            if os.path.exists(summary_file):
                try:
                    check_file_size(summary_file)
                    with open(summary_file, "r", encoding="utf-8") as f:
                        summary_data = json.load(f)
                    if isinstance(summary_data, list) and summary_data:
                        first_item = summary_data[0]
                        if isinstance(first_item, dict) and "target" in first_item:
                            raw_name = first_item["target"]
                            if raw_name:
                                target_name = raw_name[:255]
                except (OSError, json.JSONDecodeError, ValueError):
                    pass

            target_id = sanitize_id(target_name).lower()
            if target_id in targets_dict or dir_sanitized_id in targets_dict:
                continue

            targets_dict[target_id] = {
                "name": target_name,
                "description": "",
            }

    return list(targets_dict.values())


def _build_mini_bar(
    dist: dict[str, int], total: int, lang: str = DEFAULT_LANG
) -> str:
    """Build an inline stacked status distribution bar (HTML)."""
    if total <= 0:
        return ""
    language = normalize_lang(lang)
    status_labels = STATUS_LABELS[language]
    order = sorted(dist.items(), key=lambda kv: -kv[1])
    segments = []
    legend = []
    for status, count in order:
        pct = round(count / total * 100, 1)
        color = STATUS_COLORS.get(status, "#ced4da")
        label = status_labels.get(status, status.title())
        if language == "ko":
            title = f"{escape_html(label)} {count}개 ({pct}%)"
            legend_text = f"{escape_html(label)} {count}"
        else:
            title = f"{escape_html(label)}: {count} ({pct}%)"
            legend_text = f"{escape_html(label)} {count}"
        segments.append(
            f'<div style="width:{pct}%;background:{color}" title="{title}"></div>'
        )
        legend.append(
            f'<span><span class="legend-dot" style="background:{color}"></span>'
            f"{legend_text}</span>"
        )
    return (
        '<div class="status-mini-bar">' + "".join(segments) + "</div>"
        '<div class="mini-bar-legend">' + "".join(legend) + "</div>"
    )


_TARGET_PAGE_TEMPLATE = (
    r"""
```{python}
#| echo: false
#| output: asis
__ROOT_SETUP__
import json
import os
from collections import Counter

from src.utils import (
    check_file_size,
    escape_html,
    format_enrollment,
    format_truncated_with_tooltip,
    get_phase_badge,
    get_status_badge,
    get_update_badge,
    load_target_status_summary,
    sanitize_id,
)

LANG = "__LANG__"
MSG = __MSG__
target_id = "__TARGET_ID__"

STATUS_COLORS = __STATUS_COLORS__
ACTIVE_STATUSES = __ACTIVE_STATUSES__
PRIORITY = __PRIORITY__

def _upper(v):
    return str(v or "").strip().upper()

rows = load_target_status_summary(target_id)

active_rows = sorted(
    [r for r in rows if _upper(r.get("status")) in ACTIVE_STATUSES],
    key=lambda r: (PRIORITY.get(_upper(r.get("status")), 9), str(r.get("last_updated", "")), r["id"]),
)
done_rows = [r for r in rows if _upper(r.get("status")) in {"COMPLETED", "TERMINATED", "WITHDRAWN", "SUSPENDED"}]
changed_rows = sorted(
    [r for r in rows if r.get("monitor_status") == "Changed"],
    key=lambda r: str(r.get("last_monitored_change", "")),
    reverse=True,
)

n_total = len(rows)
n_recruiting = sum(1 for r in rows if _upper(r.get("status")) == "RECRUITING")
n_active = len(active_rows)
n_other_active = n_active - n_recruiting
n_done = len(done_rows)

kpis = [
    (n_total, MSG["kpi_total"], "#212529"),
    (n_recruiting, MSG["kpi_recruiting"], "#198754"),
    (n_other_active, MSG["kpi_other_active"], "#0aa2c0"),
    (n_done, MSG["kpi_done"], "#6c757d"),
    (len(changed_rows), MSG["kpi_changed"], "#dc3545"),
]
print('<div class="kpi-row">')
for val, label, color in kpis:
    print(
        f'<div class="kpi-card"><div class="kpi-value" style="color:{color}">{val}</div>'
        f'<div class="kpi-label">{label}</div></div>'
    )
print("</div>")
print("")
print(MSG["heading_active"].format(n=n_active))
print("")
```

```{python}
#| echo: false
#| output: asis
print("")
if active_rows:
    print(MSG["table_active_header"])
    print("| --- | --- | --- | --- | --- | --- | ---:|")
    for item in active_rows:
        tid = sanitize_id(item["id"])
        etid = escape_html(item["id"])
        print(
            f"| [{etid}](https://clinicaltrials.gov/study/{tid}) "
            f"| {get_status_badge(item.get('status', 'N/A'))} "
            f"| {get_phase_badge(item.get('phases', 'N/A'))} "
            f"| {format_truncated_with_tooltip(item.get('sponsor', 'N/A'), 26)} "
            f"| {escape_html(item.get('study_start', '-'))} "
            f"| {escape_html(item.get('study_end', '-'))} "
            f"| {format_enrollment(item.get('enrollment', 'N/A'))} |"
        )
else:
    print(MSG["no_active"])
print("")
```

__HEADING_CHANGED__

```{python}
#| echo: false
#| output: asis
print("")
if changed_rows:
    print(MSG["changed_summary"].format(n=len(changed_rows)))
    print("")
    print(MSG["table_changed_header"])
    print("| --- | --- | --- | --- | --- | --- |")
    for item in changed_rows[:50]:
        tid = sanitize_id(item["id"])
        etid = escape_html(item["id"])
        print(
            f"| [{etid}](../trials/{tid}.qmd) "
            f"| {escape_html(item.get('last_monitored_change', '-'))} "
            f"| {get_status_badge(item.get('status', 'N/A'))} "
            f"| {get_phase_badge(item.get('phases', 'N/A'))} "
            f"| {format_truncated_with_tooltip(item.get('sponsor', 'N/A'), 24)} "
            f"| {escape_html(item.get('last_updated', '-'))} |"
        )
else:
    print(MSG["no_changed"])
print("")
```

::: {.panel-tabset}

__TAB_DAILY_LOG__

```{python}
#| echo: false
#| output: asis
import re

from src.utils import humanize_feed_event

target_h_file = f"data/history/target_{target_id}.json"
history = []
if os.path.exists(target_h_file):
    try:
        check_file_size(target_h_file)
        with open(target_h_file, "r", encoding="utf-8") as f:
            history = json.load(f)
    except Exception:
        history = []

if not isinstance(history, list):
    history = []
history = [r for r in history if isinstance(r, dict)]

print("")
if history:
    print('<div class="change-feed">')
    for record in reversed(history[-12:]):
        ts = escape_html(str(record.get("timestamp", "N/A"))[:16])
        event_str = escape_html(humanize_feed_event(str(record.get("event", "N/A")), LANG))
        event_str = re.sub(
            r"(NCT\d+)",
            lambda m: f'<a href="../trials/{m.group(1)}.html">{m.group(1)}</a>',
            event_str,
        )
        print(f'<div class="change-feed-item"><span class="change-feed-time">{ts}</span><br>{event_str}</div>')
    print("</div>")
else:
    print(MSG["no_daily_log"])
print("")
```

__TAB_TRIAL_HISTORY__

```{python}
#| echo: false
#| output: asis
from src.utils import (
    check_file_size,
    escape_html,
    render_history_sections,
    sanitize_id,
)

trial_ids = [item["id"] for item in rows]
history_found = False
print("")
for trial_id in trial_ids:
    h_file = f"data/history/{trial_id}_history.json"
    if not os.path.exists(h_file):
        continue
    try:
        check_file_size(h_file)
        with open(h_file, "r", encoding="utf-8") as f:
            hist = json.load(f)
    except Exception:
        continue

    sections = render_history_sections(hist, max_events=5, heading_level=None, lang=LANG)
    if sections:
        history_found = True
        print(
            f"#### [{escape_html(trial_id)}]"
            f"(https://clinicaltrials.gov/study/{sanitize_id(trial_id)})"
        )
        print("")
        print(sections)

if not history_found:
    print(MSG["no_trial_history"])
print("")
```

:::

```{python}
#| echo: false
#| output: asis
print(MSG["heading_all"].format(n=n_total))
print("")
```

```{python}
#| echo: false
#| output: asis
all_rows = sorted(
    rows,
    key=lambda r: (PRIORITY.get(_upper(r.get("status")), 9), str(r.get("last_updated", ""))),
)
print("")
print('<div style="font-size: 0.82em">')
print("")
print(MSG["table_all_header"])
print("| --- | --- | --- | --- | --- | --- | --- | --- | ---:|")
for item in all_rows:
    tid = sanitize_id(item["id"])
    etid = escape_html(item["id"])
    print(
        f"| [{etid}](https://clinicaltrials.gov/study/{tid}) "
        f"| {get_update_badge(item.get('monitor_status', 'No Change'), item.get('last_monitored_change'))} "
        f"| {get_status_badge(item.get('status', 'N/A'))} "
        f"| {get_phase_badge(item.get('phases', 'N/A'))} "
        f"| {format_truncated_with_tooltip(item.get('sponsor', 'N/A'), 22)} "
        f"| {format_truncated_with_tooltip(item.get('conditions', 'N/A'), 26)} "
        f"| {escape_html(item.get('study_start', '-'))} "
        f"| {escape_html(item.get('study_end', '-'))} "
        f"| {format_enrollment(item.get('enrollment', 'N/A'))} |"
    )
print("")
print("</div>")
print("")
```

__HEADING_DIST__

::: {.panel-tabset}

__TAB_STATUS__

```{python}
#| echo: false
#| warning: false
import pandas as pd
import plotly.express as px

if rows:
    df = pd.DataFrame(rows)
    if "status" in df.columns:
        sc = (
            df["status"].fillna("UNKNOWN").astype(str).str.upper().value_counts().reset_index()
        )
        sc.columns = ["Status", "Count"]
        fig = px.pie(
            sc, names="Status", values="Count", hole=0.45,
            color="Status", color_discrete_map=STATUS_COLORS,
            title=MSG["chart_status_title"],
            template="plotly_white",
        )
        fig.show()
```

__TAB_PHASE__

```{python}
#| echo: false
#| warning: false
if rows:
    df = pd.DataFrame(rows)
    if "phases" in df.columns:
        phase_df = df["phases"].dropna().astype(str).str.split(", ").explode()
        pc = phase_df.value_counts().reset_index()
        pc.columns = ["Phase", "Count"]
        fig = px.bar(
            pc, x="Phase", y="Count", color="Phase",
            title=MSG["chart_phase_title"], template="plotly_white",
        )
        fig.update_layout(showlegend=False)
        fig.show()
```

__TAB_SPONSOR__

```{python}
#| echo: false
#| warning: false
if rows:
    df = pd.DataFrame(rows)
    if "sponsor" in df.columns:
        spc = df["sponsor"].fillna("(Unknown)").value_counts().head(10).reset_index()
        spc.columns = ["Sponsor", "Count"]
        fig = px.bar(
            spc, x="Count", y="Sponsor", orientation="h", color="Sponsor",
            title=MSG["chart_sponsor_title"], template="plotly_white",
        )
        fig.update_layout(yaxis={"categoryorder": "total ascending"}, showlegend=False)
        fig.show()
```

:::

---

<a href="__DATA_PREFIX____TARGET_ID__/all_trials_raw.csv" class="btn btn-primary" role="button" aria-label="Download all raw trial data CSV">__BTN_ALL_CSV__</a>
<a href="__DATA_PREFIX____TARGET_ID__/status_summary.csv" class="btn btn-outline-secondary" role="button" aria-label="Download status summary CSV">__BTN_SUMMARY_CSV__</a>
"""
)


def generate_target_qmd(
    target_name: str,
    description: str,
    output_dir: str = "targets",
    lang: str = DEFAULT_LANG,
) -> str:
    """Generate a dashboard QMD page for a target in the requested language."""
    language = normalize_lang(lang)
    os.makedirs(output_dir, exist_ok=True)

    target_id = sanitize_id(target_name).lower()
    qmd_path = os.path.join(output_dir, f"{target_id}.qmd")

    # Use yaml.safe_dump for frontmatter to prevent YAML injection
    safe_name = escape_html(target_name)
    frontmatter = {"title": safe_name}
    yaml_header = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)

    safe_description = escape_html(describe_target(target_name, description, language))
    header = (
        f"---\n{yaml_header}---\n\n::: {{.callout-note appearance=\"simple\"}}\n"
        f"{safe_description}\n:::\n\n"
    )

    ui = UI_TARGET[language]
    body = (
        _TARGET_PAGE_TEMPLATE.replace("__ROOT_SETUP__", _KO_ROOT_SETUP if language == "ko" else "")
        .replace("__LANG__", language)
        .replace("__MSG__", repr(ui))
        .replace("__TARGET_ID__", target_id)
        .replace("__STATUS_COLORS__", repr(STATUS_COLORS))
        .replace("__ACTIVE_STATUSES__", repr(sorted(ACTIVE_STATUSES)))
        .replace("__PRIORITY__", repr(STATUS_PRIORITY))
        .replace("__HEADING_CHANGED__", ui["heading_changed"])
        .replace("__TAB_DAILY_LOG__", ui["tab_daily_log"])
        .replace("__TAB_TRIAL_HISTORY__", ui["tab_trial_history"])
        .replace("__HEADING_DIST__", ui["heading_dist"])
        .replace("__TAB_STATUS__", ui["tab_status"])
        .replace("__TAB_PHASE__", ui["tab_phase"])
        .replace("__TAB_SPONSOR__", ui["tab_sponsor"])
        .replace("__DATA_PREFIX__", SITE_PATHS[language]["data_prefix"])
        .replace("__BTN_ALL_CSV__", ui["btn_all_csv"])
        .replace("__BTN_SUMMARY_CSV__", ui["btn_summary_csv"])
    )

    # Security enhancement: Use atomic write to prevent data corruption (CWE-459)
    with atomic_write(qmd_path, encoding="utf-8") as f:
        f.write(header + body)

    print(f"Generated: {qmd_path}")
    return qmd_path


_INDEX_PAGE_TEMPLATE = r"""---
title: "Clinical Trial Watch"
---

__INTRO__

```{python}
#| echo: false
#| output: asis
__ROOT_SETUP__
import json
import os
import re
from collections import Counter

import yaml

from src.generate_target_pages import _build_mini_bar
from src.utils import (
    check_file_size,
    escape_html,
    humanize_feed_event,
    load_target_status_summary,
    sanitize_id,
)

LANG = "__LANG__"
MSG = __MSG__
ACTIVE_STATUSES = __ACTIVE_STATUSES__
STATUS_COLORS = __STATUS_COLORS__

valid_targets = []
valid_ids = {}
try:
    with open("trials.yaml", "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
        for t in config.get("targets", []):
            if isinstance(t, dict) and t.get("name"):
                sid = sanitize_id(t["name"]).lower()
                valid_ids[sid] = t["name"]
                valid_targets.append(t)
except Exception:
    pass

targets_data = []
seen_ids = set()

for t in valid_targets:
    tname = t["name"]
    tid = sanitize_id(tname).lower()
    seen_ids.add(tid)
    rows = load_target_status_summary(tid, target_trials=t.get("trials", []))
    if not rows:
        continue
    dist = Counter(str(r.get("status", "")).strip().upper() for r in rows if r.get("status"))
    changed = sum(1 for r in rows if r.get("monitor_status") == "Changed")
    targets_data.append({
        "id": tid,
        "name": tname,
        "total": len(rows),
        "recruiting": dist.get("RECRUITING", 0),
        "ongoing": sum(cnt for s, cnt in dist.items() if s in set(ACTIVE_STATUSES)),
        "changed": changed,
        "dist": dist,
    })

targets_dir = "data/targets"
if os.path.isdir(targets_dir):
    for d in sorted(os.listdir(targets_dir)):
        if d.lower() in seen_ids:
            continue
        rows = load_target_status_summary(d.lower())
        if not rows:
            continue
        dist = Counter(str(r.get("status", "")).strip().upper() for r in rows if r.get("status"))
        changed = sum(1 for r in rows if r.get("monitor_status") == "Changed")
        name = (rows[0].get("target") if rows else None) or valid_ids.get(d.lower()) or d
        targets_data.append({
            "id": d.lower(),
            "name": name,
            "total": len(rows),
            "recruiting": dist.get("RECRUITING", 0),
            "ongoing": sum(cnt for s, cnt in dist.items() if s in set(ACTIVE_STATUSES)),
            "changed": changed,
            "dist": dist,
        })

targets_data.sort(key=lambda x: x["name"])

grand_total = sum(t["total"] for t in targets_data)
grand_recruiting = sum(t["recruiting"] for t in targets_data)
grand_changed = sum(t["changed"] for t in targets_data)

print('<div class="kpi-row">')
for val, label, color in [
    (len(targets_data), MSG["kpi_targets"], "#212529"),
    (grand_total, MSG["kpi_total"], "#212529"),
    (grand_recruiting, MSG["kpi_recruiting"], "#198754"),
    (grand_changed, MSG["kpi_changes"], "#dc3545"),
]:
    print(
        f'<div class="kpi-card"><div class="kpi-value" style="color:{color}">{val}</div>'
        f'<div class="kpi-label">{label}</div></div>'
    )
print("</div>")
print("")

print('<div class="target-grid">')
for t in targets_data:
    badge = f' <span class="badge text-bg-danger">{MSG["changed_badge"].format(n=t["changed"])}</span>' if t["changed"] else ""
    bar = _build_mini_bar(dict(t["dist"]), t["total"], LANG)
    print("<div class='target-card'>")
    print(f'<h3><a href="targets/{t["id"]}.html">{escape_html(t["name"])}</a>{badge}</h3>')
    print(
        f'<div class="target-stats">'
        f'<span class="target-stat"><b>{t["total"]}</b><small>{MSG["stat_total"]}</small></span>'
        f'<span class="target-stat"><b style="color:#198754">{t["recruiting"]}</b><small>{MSG["stat_recruiting"]}</small></span>'
        f'<span class="target-stat"><b style="color:#0aa2c0">{t["ongoing"]}</b><small>{MSG["stat_ongoing"]}</small></span>'
        f"</div>"
    )
    print(bar)
    print("</div>")
print("</div>")
print("")

# Merged recent changes feed across all targets
feed = []
hist_dir = "data/history"
if os.path.isdir(hist_dir):
    for fn in sorted(os.listdir(hist_dir)):
        if not (fn.startswith("target_") and fn.endswith(".json")):
            continue
        tid = fn[len("target_"):-len(".json")]
        tname = valid_ids.get(tid) or tid.upper()
        fpath = os.path.join(hist_dir, fn)
        try:
            check_file_size(fpath)
            with open(fpath, "r", encoding="utf-8") as f:
                records = json.load(f)
        except Exception:
            continue
        if isinstance(records, list):
            for r in records:
                if isinstance(r, dict):
                    feed.append((str(r.get("timestamp", "")), tname, tid, str(r.get("event", ""))))

feed.sort(key=lambda x: x[0], reverse=True)
print(MSG["recent_heading"])
print("")
if feed:
    print('<div class="change-feed">')
    for ts, tname, tid, event in feed[:15]:
        ev = escape_html(humanize_feed_event(event, LANG))
        ev = re.sub(
            r"(NCT\d+)",
            lambda m: f'<a href="trials/{m.group(1)}.html">{m.group(1)}</a>',
            ev,
        )
        print(
            f'<div class="change-feed-item">'
            f'<span class="badge text-bg-secondary">{escape_html(tname)}</span> '
            f'<span class="change-feed-time">{escape_html(ts[:16])}</span><br>{ev}</div>'
        )
    print("</div>")
else:
    print(MSG["no_changes"])
```
"""


def generate_index_qmd(
    output_path: str = "index.qmd", lang: str = DEFAULT_LANG
) -> None:
    """Generate the dashboard home page with per-target overview cards."""
    language = normalize_lang(lang)
    ui = UI_INDEX[language]

    content = (
        _INDEX_PAGE_TEMPLATE.replace(
            "__ROOT_SETUP__", _KO_ROOT_SETUP if language == "ko" else ""
        )
        .replace("__INTRO__", ui["intro"])
        .replace("__LANG__", language)
        .replace("__MSG__", repr(ui))
        .replace("__STATUS_COLORS__", repr(STATUS_COLORS))
        .replace("__ACTIVE_STATUSES__", repr(sorted(ACTIVE_STATUSES)))
    )

    # Security enhancement: Use atomic write to prevent data corruption (CWE-459)
    with atomic_write(output_path, encoding="utf-8") as f:
        f.write(content)

    print(f"Generated: {output_path}")


def update_quarto_yml(
    targets: list[dict[str, Any]],
    quarto_path: str = "_quarto.yml",
    lang: str = DEFAULT_LANG,
) -> None:
    """Update a Quarto project config file with the navbar for all targets."""
    language = normalize_lang(lang)
    nav = NAV_LABELS[language]
    paths = SITE_PATHS[language]

    # Build navbar menu items safely
    menu = []
    for target in targets:
        if not isinstance(target, dict):
            continue
        target_name = target.get("name")
        if not target_name:
            continue
        target_id = sanitize_id(target_name).lower()
        menu.append(
            {"href": f"targets/{target_id}.qmd", "text": escape_html(target_name)}
        )

    config = {
        "project": {
            "type": "website",
            "output-dir": paths["output_dir"],
            "execute-dir": "project",
            "render": (
                ["*.qmd", "targets/*.qmd", "trials/*.qmd", "!ko/"]
                if language == "en"
                else ["*.qmd", "targets/*.qmd", "trials/*.qmd"]
            ),
        },
        "website": {
            "title": "Clinical Trial Watch",
            "navbar": {
                "left": [
                    {"href": "index.qmd", "text": nav["home"]},
                    {"text": nav["targets"], "menu": menu},
                    "about.qmd",
                ],
                "right": [
                    {"text": nav["switch"], "href": nav["switch_href"]},
                ],
            },
        },
        "lang": language,
        "format": {
            "html": {
                "link-external-icon": True,
                "link-external-newwindow": True,
                "theme": ["cosmo", "brand"],
                "css": "../styles.css" if language == "ko" else "styles.css",
                "toc": True,
            }
        },
        "execute": {"freeze": "auto"},
    }

    # Security enhancement: Use atomic write to prevent data corruption (CWE-459)
    with atomic_write(quarto_path, encoding="utf-8") as f:
        yaml.safe_dump(
            config, f, default_flow_style=False, sort_keys=False, allow_unicode=True
        )

    print(f"Updated: {quarto_path}")


def generate_all_trial_pages(
    history_dir: str = "data/history",
    output_dir: str = "trials",
    lang: str = DEFAULT_LANG,
) -> None:
    """Generate a QMD file for each trial's history with a current-status header."""
    language = normalize_lang(lang)
    ui = UI_TRIAL[language]

    if not os.path.exists(history_dir):
        return

    os.makedirs(output_dir, exist_ok=True)

    # Build a lookup of current trial info from all target summaries
    current_info: dict[str, dict[str, Any]] = {}
    for target in load_trials_yaml():
        tname = target.get("name")
        if not tname:
            continue
        tid = sanitize_id(tname).lower()
        rows = load_target_status_summary(tid, target_trials=target.get("trials", []))
        for r in rows:
            if isinstance(r, dict) and r.get("id") and r["id"] not in current_info:
                current_info[r["id"]] = r

    targets_dir = "data/targets"
    if os.path.isdir(targets_dir):
        for entry in sorted(os.listdir(targets_dir)):
            spath = os.path.join(targets_dir, entry, "status_summary.json")
            if not os.path.exists(spath):
                continue
            try:
                check_file_size(spath)
                with open(spath, "r", encoding="utf-8") as f:
                    rows = json.load(f)
                if isinstance(rows, list):
                    for r in rows:
                        if isinstance(r, dict) and r.get("id") and r["id"] not in current_info:
                            current_info[r["id"]] = r
            except (OSError, json.JSONDecodeError, ValueError):
                continue

    # Security enhancement: Explicitly sort directory listing for deterministic behavior
    try:
        items = sorted(os.listdir(history_dir))
    except OSError:
        items = []

    count = 0
    for filename in items:
        if filename.startswith("NCT") and filename.endswith("_history.json"):
            trial_id = filename.replace("_history.json", "")
            qmd_path = os.path.join(output_dir, f"{trial_id}.qmd")
            history_file = os.path.join(history_dir, filename)

            title = escape_html(ui["title"].format(trial_id=trial_id))
            header = f'---\ntitle: "{title}"\n---\n\n'

            # Current status header
            info = current_info.get(trial_id)
            if info:
                try:
                    from utils import (
                        format_enrollment,
                        get_phase_badge,
                        get_status_badge,
                        get_update_badge,
                    )
                except ImportError:
                    from src.utils import (
                        format_enrollment,
                        get_phase_badge,
                        get_status_badge,
                        get_update_badge,
                    )

                gov_link = f"https://clinicaltrials.gov/study/{trial_id}"
                header += (
                    f"{get_status_badge(info.get('status', 'N/A'))} "
                    f"{get_phase_badge(info.get('phases', 'N/A'))} "
                    f"{get_update_badge(info.get('monitor_status', 'No Change'), info.get('last_monitored_change'))}\n\n"
                    f"**Sponsor**: {escape_html(info.get('sponsor', 'N/A'))} · "
                    f"**{ui['enrollment']}**: {format_enrollment(info.get('enrollment', 'N/A'))} · "
                    f"**{ui['period']}**: {escape_html(info.get('study_start', '-'))} ~ {escape_html(info.get('study_end', '-'))}\n\n"
                    f"[{ui['view_on_ctgov']}]({gov_link}){{.btn .btn-outline-primary .btn-sm}}\n\n"
                )

            body = ""
            if os.path.exists(history_file):
                try:
                    check_file_size(history_file)
                    with open(history_file, "r", encoding="utf-8") as f:
                        history = json.load(f)
                except (OSError, json.JSONDecodeError, ValueError) as e:
                    body = f"Error loading history: {e}"
                    history = []

                body = render_trial_history_body(history, trial_id, lang=language)
            else:
                body = f"No history file found for {trial_id}."

            # Security enhancement: Use atomic write to prevent data corruption (CWE-459)
            with atomic_write(qmd_path, encoding="utf-8") as f:
                f.write(header + body + "\n")

            count += 1

    print(f"Generated {count} trial history pages in {output_dir}/")


def _remove_obsolete_pages(output_dir: str, valid_ids: set[str]) -> None:
    """Remove generated QMD pages whose target no longer exists."""
    if not os.path.exists(output_dir):
        return
    for f in os.listdir(output_dir):
        if f.endswith(".qmd"):
            tid = f[:-4]
            if tid not in valid_ids:
                print(f"Removing obsolete page: {output_dir}/{f}")
                try:
                    os.remove(os.path.join(output_dir, f))
                except OSError as e:
                    print(f"Error removing {f}: {e}")


def main() -> None:
    # Discover all targets from trials.yaml
    targets = discover_all_targets()

    if not targets:
        print("No targets found in trials.yaml")
        return

    print(f"Found {len(targets)} targets")

    # Get valid target IDs
    valid_ids = {sanitize_id(t["name"]).lower() for t in targets}

    for lang in ("en", "ko"):
        paths = SITE_PATHS[lang]
        _remove_obsolete_pages(paths["targets_dir"], valid_ids)

        # Generate QMD pages for all targets
        for target in targets:
            generate_target_qmd(
                target["name"],
                target.get("description", ""),
                output_dir=paths["targets_dir"],
                lang=lang,
            )

        # Update the home page (uses dynamic discovery internally)
        generate_index_qmd(output_path=paths["index"], lang=lang)

        # Update the project config with all discovered targets
        update_quarto_yml(targets, quarto_path=paths["quarto"], lang=lang)

        # Generate individual trial pages
        generate_all_trial_pages(output_dir=paths["trials_dir"], lang=lang)

    print(
        f"\n✓ Generated/Updated {len(targets)} targets x 2 languages: "
        "English site at / and Korean site under ko/"
    )


if __name__ == "__main__":
    main()
