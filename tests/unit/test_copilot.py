import pytest

from abx.copilot.config import RenderError, render_agent_toml

TEMPLATE = (
    'space_id = "{{space:NovaClean Commercial Analyst}}"\n'
    'function = "{{catalog}}.{{schema}}.policy_search"\n'
)


def test_render_resolves_spaces_and_names():
    out = render_agent_toml(TEMPLATE, {"catalog": "c", "schema": "s"}, lambda t: "a" * 32)
    assert 'space_id = "' + "a" * 32 + '"' in out
    assert 'function = "c.s.policy_search"' in out


def test_missing_space_or_name_raises():
    with pytest.raises(RenderError, match="no Genie Agent titled"):
        render_agent_toml(TEMPLATE, {"catalog": "c", "schema": "s"}, lambda t: None)
    with pytest.raises(RenderError, match="schema"):
        render_agent_toml(TEMPLATE, {"catalog": "c"}, lambda t: "x")


def test_repo_template_renders(repo_root):
    template = (repo_root / "agents" / "nc-copilot" / "agent.template.toml").read_text()
    out = render_agent_toml(template, {"catalog": "c", "schema": "s"}, lambda t: "f" * 32)
    assert "{{" not in out
    assert out.count('auth = "app"') == 4 and out.count('auth = "user"') == 2
