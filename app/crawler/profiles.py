from __future__ import annotations

import secrets
from dataclasses import dataclass

from app.config import env

# Locale and timezone per target country, so pages see a local visitor.
COUNTRY_PROFILES: dict[str, tuple[str, str]] = {
    "BR": ("pt-BR", "America/Sao_Paulo"),
    "AR": ("es-AR", "America/Argentina/Buenos_Aires"),
    "AT": ("de-AT", "Europe/Vienna"),
    "BE": ("nl-BE", "Europe/Brussels"),
    "BG": ("bg-BG", "Europe/Sofia"),
    "CZ": ("cs-CZ", "Europe/Prague"),
    "DE": ("de-DE", "Europe/Berlin"),
    "DK": ("da-DK", "Europe/Copenhagen"),
    "ES": ("es-ES", "Europe/Madrid"),
    "FI": ("fi-FI", "Europe/Helsinki"),
    "FR": ("fr-FR", "Europe/Paris"),
    "GR": ("el-GR", "Europe/Athens"),
    "HR": ("hr-HR", "Europe/Zagreb"),
    "HU": ("hu-HU", "Europe/Budapest"),
    "IE": ("en-IE", "Europe/Dublin"),
    "IT": ("it-IT", "Europe/Rome"),
    "NL": ("nl-NL", "Europe/Amsterdam"),
    "PL": ("pl-PL", "Europe/Warsaw"),
    "PT": ("pt-PT", "Europe/Lisbon"),
    "RO": ("ro-RO", "Europe/Bucharest"),
    "SE": ("sv-SE", "Europe/Stockholm"),
    "SK": ("sk-SK", "Europe/Bratislava"),
    "SI": ("sl-SI", "Europe/Ljubljana"),
    "GB": ("en-GB", "Europe/London"),
}
DEFAULT_PROFILE = ("en-US", "UTC")
DEFAULT_DEVICE = "Pixel 7"


@dataclass(frozen=True)
class CountryProfile:
    country: str | None
    locale: str
    timezone_id: str
    device: str


def normalize_country(value: str | None) -> str | None:
    country = (value or "").strip().upper()
    if not country or country in {"ANYWHERE", "ANY", "ALL", "GLOBAL", "WORLDWIDE"}:
        return None
    if country == "UK":
        country = "GB"
    return country


def profile_for(country: str | None, device: str | None = None) -> CountryProfile:
    code = normalize_country(country)
    locale, timezone_id = COUNTRY_PROFILES.get(code or "", DEFAULT_PROFILE)
    return CountryProfile(
        country=code,
        locale=locale,
        timezone_id=timezone_id,
        device=device or env("PI_CRAWL_DEVICE", DEFAULT_DEVICE) or DEFAULT_DEVICE,
    )


@dataclass(frozen=True)
class ProxySettings:
    server: str
    username: str | None
    password: str | None

    def for_playwright(self) -> dict[str, str]:
        settings = {"server": self.server}
        if self.username:
            settings["username"] = self.username
        if self.password:
            settings["password"] = self.password
        return settings


def proxy_for(country: str | None, *, session: str | None = None) -> ProxySettings | None:
    """Build residential proxy settings for one landing-page visit.

    Configure with environment variables:
      PI_PROXY_SERVER             e.g. http://gate.example-provider.com:7000
      PI_PROXY_USERNAME           account username
      PI_PROXY_PASSWORD           account password
      PI_PROXY_USERNAME_TEMPLATE  how the provider wants country targeting written
                                  into the username. Placeholders: {username},
                                  {country} (lowercase), {COUNTRY} (uppercase),
                                  {session}. Copy the exact format from your
                                  provider's dashboard. Default: "{username}".

    A fresh {session} per visit keeps the redirect chain and the page on one IP.
    Returns None when no proxy server is configured.
    """
    server = (env("PI_PROXY_SERVER") or "").strip()
    if not server:
        return None
    username = (env("PI_PROXY_USERNAME") or "").strip()
    template = (env("PI_PROXY_USERNAME_TEMPLATE") or "{username}").strip() or "{username}"
    code = normalize_country(country)
    filled = template.format(
        username=username,
        country=(code or "").lower(),
        COUNTRY=code or "",
        session=session or secrets.token_hex(6),
    )
    # A template with country placeholders but no country: fall back to the bare username.
    if code is None and ("{country}" in template or "{COUNTRY}" in template):
        filled = username
    return ProxySettings(server=server, username=filled or None, password=env("PI_PROXY_PASSWORD") or None)
