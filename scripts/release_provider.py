"""Explicit Messages/Responses client settings for a Harbor 0.28.0 trial."""

from __future__ import annotations
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from agent_clients import VERSIONS
from provider_config import parse_dotenv


@dataclass(frozen=True)
class Profile:
    agent: str
    model: str
    base_url: str
    effort: str | None
    credentials: dict[str, str] = field(repr=False)

    codex_config: dict[str, int] = field(default_factory=dict)

    compact_window: int | None = None

    @property
    def claude_env(self):
        opts = {"CLAUDE_CODE_SIMPLE": "1"}
        # Harbor 0.28 inherits this setting from the host environment. Record
        # the explicit value in the trial lock too, without recording secrets.
        if limit := self.credentials.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"):
            opts["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = limit
        if self.compact_window is not None:
            opts["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] = str(self.compact_window)
        return opts

    @property
    def client_settings(self):
        # Only persist explicit, non-secret options. Null means client default.
        if self.agent == "claude":
            limit = self.credentials.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS")
            opts = {"bare": True, "max_output_tokens": int(limit) if limit else None}
            if self.compact_window is not None:
                opts["auto_compact_window"] = self.compact_window
            return opts
        return {"unified_exec": True, **self.codex_config}

    def arguments(self):
        kwargs = ("skip_install=true", "disable_web_search=true", "version=" + VERSIONS[self.agent])
        args = [
            "-a",
            "claude-code" if self.agent == "claude" else "codex",
            "-m",
            self.model,
            "--base-url",
            self.base_url,
        ]
        if self.effort:
            args.extend(("--effort", self.effort))
        if self.agent == "claude":
            # Supported equivalent of the original CLI's --bare.
            for name, value in self.claude_env.items():
                args.extend(("--ae", f"{name}={value}"))
        elif self.codex_config:
            args.extend(
                ("--agent-kwarg", "config=" + json.dumps(self.codex_config, separators=(",", ":")))
            )
        for value in kwargs:
            args.extend(("--agent-kwarg", value))
        return args


def profile(agent, *, model=None, base_url=None, effort=None, env_file=None, environ=None):
    # Authorizing a different endpoint must not silently forward a default
    # account credential. A dotenv file is a self-contained provider profile.
    source = (
        parse_dotenv(env_file)
        if env_file is not None
        else (os.environ if environ is None else environ)
    )

    def first(*keys, default=None):
        return next((source[key].strip() for key in keys if source.get(key, "").strip()), default)

    declared = first("AGENT", default=agent)
    if declared != agent and (agent, declared) != ("claude", "claude-code"):
        raise ValueError("AGENT and --agent differ")
    config = {}
    compact_window = None
    if agent == "claude":
        provider = "anthropic"
        protocol = first("CLAUDE_PROVIDER_MODE", "CLAUDE_API_PROTOCOL", default="anthropic")
        if protocol not in ("anthropic", "messages", "anthropic-messages", "anthropic_messages"):
            raise ValueError("Use Anthropic Messages with this release of Claude Code")
        host = first("CLAUDE_BASE_URL", "ANTHROPIC_BASE_URL", default="https://api.anthropic.com")
        version = first("CLAUDE_CODE_VERSION")
        key = first("CLAUDE_API_KEY", "ANTHROPIC_API_KEY")
        token = first("CLAUDE_AUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")
        if key and token:
            raise ValueError("Choose a single Claude credential")
        secrets = {"ANTHROPIC_AUTH_TOKEN": token} if token else {"ANTHROPIC_API_KEY": key}
        limit = first("CLAUDE_CODE_MAX_OUTPUT_TOKENS")
        if limit:
            if not re.fullmatch("[1-9][0-9]*", limit):
                raise ValueError("Expected a positive CLAUDE_CODE_MAX_OUTPUT_TOKENS")
            secrets["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = limit
        window = first("CLAUDE_CODE_AUTO_COMPACT_WINDOW")
        if window:
            if not re.fullmatch("[1-9][0-9]*", window) or int(window) < 100000:
                raise ValueError(
                    "CLAUDE_CODE_AUTO_COMPACT_WINDOW requires an integer of at least 100000"
                )
            compact_window = int(window)
        effort = effort or first(
            "CLAUDE_REASONING_EFFORT", "REASONING_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL"
        )
    elif agent == "codex":
        provider = "openai"
        if first("CODEX_WIRE_API", default="responses") not in (
            "responses",
            "openai-responses",
            "openai_responses",
        ):
            raise ValueError("Use OpenAI Responses with this release of Codex")
        host = first("CODEX_BASE_URL", "OPENAI_BASE_URL", default="https://api.openai.com/v1")
        version = first("CODEX_VERSION")
        secrets = {"OPENAI_API_KEY": first("CODEX_API_KEY", "OPENAI_API_KEY")}
        for key, option in (
            ("CODEX_CONTEXT_WINDOW", "model_context_window"),
            ("CODEX_AUTO_COMPACT_TOKEN_LIMIT", "model_auto_compact_token_limit"),
        ):
            raw = first(key)
            if raw:
                if not re.fullmatch("[1-9][0-9]*", raw):
                    raise ValueError(f"Expected a positive {key}")
                config[option] = int(raw)
        if (
            len(config) == 2
            and config["model_auto_compact_token_limit"] >= config["model_context_window"]
        ):
            raise ValueError("CODEX_AUTO_COMPACT_TOKEN_LIMIT must be below CODEX_CONTEXT_WINDOW")
        effort = effort or first("CODEX_REASONING_EFFORT", "REASONING_EFFORT")
    else:
        raise ValueError("Choose claude or codex")
    if version and version != VERSIONS[agent]:
        raise ValueError("Client version differs from the pinned release")
    if not all(secrets.values()):
        raise ValueError(f"Missing credential for {agent}")
    if base_url and host.rstrip("/") != base_url.rstrip("/"):
        raise ValueError("Set the endpoint and credential together in the same provider profile")
    url = host.rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("https", "http")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"https?://[a-zA-Z0-9.:\[\]_-]+(?:/[a-zA-Z0-9./_~-]*)?", url)
        or parsed.port == 0
    ):
        raise ValueError("Use a bare HTTP(S) endpoint without credentials, query or fragment")
    model = model or first("MODEL")
    if not model or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]*", model) or ".." in model:
        raise ValueError("Specify a model ID using --model or MODEL")
    if not model.startswith(provider + "/"):
        model = provider + "/" + model
    if effort and not re.fullmatch("[a-zA-Z0-9_-]+", effort):
        raise ValueError("Invalid reasoning effort")
    return Profile(agent, model, url, effort, secrets, config, compact_window)


def environment(home: Path, settings: Profile | None = None):
    # Keep each Harbor process independent of local CLI state and unrelated API keys.
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "DOCKER_HOST",
            "DOCKER_CONFIG",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
            "DOCKER_BUILDKIT",
            "XDG_RUNTIME_DIR",
            "TMPDIR",
            "USER",
            "SSL_CERT_FILE",
            "REQUESTS_CA_BUNDLE",
        )
        if k in os.environ
    }
    env.update(
        HOME=str(home),
        LANG="C.UTF-8",
        LC_ALL="C.UTF-8",
        PYTHONNOUSERSITE="1",
        HARBOR_DISABLE_TELEMETRY="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        HF_HUB_OFFLINE="1",
        DO_NOT_TRACK="1",
        LITELLM_TELEMETRY="False",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if settings is not None:
        env.update(settings.credentials)
    return env
