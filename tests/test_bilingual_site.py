"""Tests for the bilingual (English default + Korean option) site generator."""

import re

import yaml

from src.generate_target_pages import (
    describe_target,
    generate_index_qmd,
    generate_target_qmd,
    update_quarto_yml,
)

HANGUL = re.compile(r"[\uac00-\ud7a3]")
KO_DESCRIPTION = "CCR8 타겟 임상시험 모니터링"


def test_describe_target_language_selection():
    # Korean stored description -> English default sentence on the English site
    assert (
        describe_target("CCR8", KO_DESCRIPTION)
        == "Monitoring clinical trials that target CCR8."
    )
    # Korean site keeps the stored Korean description
    assert describe_target("CCR8", KO_DESCRIPTION, lang="ko") == KO_DESCRIPTION
    # English stored description is used as-is on the English site
    assert (
        describe_target("CCR8", "Custom English description")
        == "Custom English description"
    )
    # ...and falls back to the Korean default sentence on the Korean site
    assert (
        describe_target("CCR8", "Custom English description", lang="ko")
        == KO_DESCRIPTION
    )
    assert describe_target("CCR8", "", lang="ko") == KO_DESCRIPTION


def test_english_target_page_has_no_korean(tmp_path):
    qmd = generate_target_qmd("CCR8", KO_DESCRIPTION, output_dir=str(tmp_path))
    content = open(qmd, encoding="utf-8").read()

    assert 'LANG = "en"' in content
    assert "Currently active trials" in content
    assert "Download all trial data (CSV)" in content
    assert "../data/targets/ccr8/all_trials_raw.csv" in content
    assert not HANGUL.search(content)


def test_korean_target_page(tmp_path):
    qmd = generate_target_qmd(
        "CCR8", KO_DESCRIPTION, output_dir=str(tmp_path), lang="ko"
    )
    content = open(qmd, encoding="utf-8").read()

    assert 'LANG = "ko"' in content
    assert "현재 진행 중인 임상" in content
    assert "../../data/targets/ccr8/all_trials_raw.csv" in content
    # Korean pages are rendered by the ko/ project and must chdir to the repo root
    assert 'if _os.path.basename(_os.path.abspath(_os.getcwd())) == "ko":' in content


def test_english_index_is_default(tmp_path):
    out = tmp_path / "index.qmd"
    generate_index_qmd(str(out))
    content = out.read_text(encoding="utf-8")

    assert 'LANG = "en"' in content
    assert "Track clinical trial status and changes for each target in one place." in content
    assert "🕘 Recent changes" in content
    assert not HANGUL.search(content)


def test_korean_index(tmp_path):
    out = tmp_path / "ko" / "index.qmd"
    generate_index_qmd(str(out), lang="ko")
    content = out.read_text(encoding="utf-8")

    assert 'LANG = "ko"' in content
    assert "한 곳에서 타겟별 임상시험 현황과 변경사항을 확인하세요." in content
    assert "🕘 최근 변경사항" in content


def test_quarto_configs_for_both_languages(tmp_path):
    targets = [{"name": "CCR8"}, {"name": "TIGIT"}]

    en_path = tmp_path / "_quarto.yml"
    update_quarto_yml(targets, str(en_path))
    en_cfg = yaml.safe_load(en_path.read_text(encoding="utf-8"))
    assert en_cfg["lang"] == "en"
    assert en_cfg["project"]["output-dir"] == "docs"
    assert "!ko/" in en_cfg["project"]["render"]
    assert en_cfg["website"]["navbar"]["right"][0]["href"] == "ko/index.html"
    assert en_cfg["website"]["navbar"]["left"][0]["text"] == "Home"

    ko_path = tmp_path / "ko" / "_quarto.yml"
    update_quarto_yml(targets, str(ko_path), lang="ko")
    ko_cfg = yaml.safe_load(ko_path.read_text(encoding="utf-8"))
    assert ko_cfg["lang"] == "ko"
    assert ko_cfg["project"]["output-dir"] == "../docs/ko"
    assert ko_cfg["website"]["navbar"]["right"][0]["href"] == "../index.html"
    assert ko_cfg["website"]["navbar"]["left"][0]["text"] == "홈"
