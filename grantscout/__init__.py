"""GrantScout — match Korean government support programs to a founder profile.

Pipeline:
    Apify (korea-support-programs actor)
      -> Nebius Token Factory (structured eligibility analysis, live mode)
      -> Tavily Search/Extract (official-source + deadline verification, live mode)
      -> HTML/JSON report

Offline demo mode uses a transparent, deterministic rule engine instead of an LLM
and never fabricates LLM output or web citations.
"""

__version__ = "0.1.0"
