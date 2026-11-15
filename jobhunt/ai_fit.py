"""DeepSeek fit checks with exact evidence and conservative output validation."""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SURPLUS_CONFIG = Path.home() / ".claude" / "surplus.json"


SYSTEM = ("Return one JSON object only. Judge essential job requirements against the supplied CV. "
          "Never infer experience, work authorization, degrees, or skills absent from the CV. "
          "Use exact short substrings from both documents as evidence. "
          "Schema: {\"eligible\": boolean, \"must_have_evidence\": "
          "[{\"requirement\": string, \"cv_quote\": string}], "
          "\"missing_requirements\": [string], \"short_answers\": {}, \"reason\": string}. "
          "Set eligible=false if a must-have is missing or unclear. Leave short_answers empty at this stage.")
def _validate(result, job_text: str, cv_facts: str) -> dict:
    if not isinstance(result, dict) or not isinstance(result.get("eligible"), bool):
        raise ValueError("invalid AI fit response")
    evidence = result.get("must_have_evidence")
    missing = result.get("missing_requirements")
    answers = result.get("short_answers")
    reason = result.get("reason")
    if not isinstance(evidence, list) or not isinstance(missing, list) or not isinstance(answers, dict) or not isinstance(reason, str):
        raise ValueError("incomplete AI fit response")
    if any(not isinstance(x, str) or not x.strip() for x in missing) or not reason.strip():
        raise ValueError("invalid AI fit explanation")
    for item in evidence:
        if not isinstance(item, dict) or not isinstance(item.get("requirement"), str) or not isinstance(item.get("cv_quote"), str):
            raise ValueError("invalid AI evidence")
        if not item["requirement"].strip() or item["requirement"].lower() not in job_text.lower():
            raise ValueError("AI requirement is absent from job")
        if not item["cv_quote"].strip() or item["cv_quote"].lower() not in cv_facts.lower():
            raise ValueError("AI CV evidence is absent from resume")
    if result["eligible"] and (missing or not evidence):
        raise ValueError("AI marked unsupported requirements eligible")
    required_years = [int(value) for value in re.findall(r"\b(\d{1,2})\s*\+?\s*years?\b", job_text, re.I)]
    cv_years = [int(value) for value in re.findall(r"\b(\d{1,2})\s*\+?\s*years?\b", cv_facts, re.I)]
    if result["eligible"] and required_years and max(required_years) > max(cv_years or [0]):
        raise ValueError("AI marked an unsupported experience requirement eligible")
    if answers:
        raise ValueError("fit response cannot supply form answers")
    return result


def assess(job_text: str, cv_facts: str, request_json) -> dict:
    if not job_text.strip() or not cv_facts.strip():
        raise ValueError("job and CV text are required")
    response = request_json(SYSTEM, "Job posting:\n" + job_text[:20000] + "\n\nCV facts:\n" + cv_facts[:12000])
    return _validate(response, job_text, cv_facts)


def draft_answer(question: str, job_text: str, cv_facts: str, request_json) -> str:
    if re.search(r"\b(?:why|motivation|cover letter)\b", question, re.I):
        raise ValueError("a personalized motivation answer needs review")
    system = ("Return one JSON object with only cv_quotes: one or two complete, exact sentences or bullets "
              "from the CV that directly answer the question. Do not write new prose or combine fragments. "
              "If the CV cannot answer the question, return an empty cv_quotes list.")
    response = request_json(system, "Question: " + question + "\nJob:\n" + job_text[:12000] + "\nCV:\n" + cv_facts[:12000])
    if not isinstance(response, dict) or set(response) != {"cv_quotes"} or not isinstance(response["cv_quotes"], list):
        raise ValueError("invalid AI answer response")
    quotes = response["cv_quotes"]
    if not quotes or len(quotes) > 2:
        raise ValueError("AI could not ground the answer")
    for quote in quotes:
        if not isinstance(quote, str) or len(quote.strip()) < 20 or quote.lower() not in cv_facts.lower():
            raise ValueError("AI answer evidence is absent")
    return "\n\n".join(quote.strip().lstrip("-• ") for quote in quotes)


def provider_settings():
    """Use the private Surplus credential with its OpenAI-compatible endpoint."""
    if SURPLUS_CONFIG.exists():
        try:
            env = json.loads(SURPLUS_CONFIG.read_text(encoding="utf-8"))["env"]
            base = urllib.parse.urlsplit(env["ANTHROPIC_BASE_URL"])
            key = env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_API_KEY")
            model = env["ANTHROPIC_MODEL"]
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("Surplus config is invalid") from exc
        if (base.scheme != "https" or base.netloc != "api.surplusintelligence.ai"
                or base.path.rstrip("/") not in {"/anthropic", "/v1"} or base.query or base.fragment
                or not isinstance(key, str) or not key.strip() or not isinstance(model, str) or not model.strip()):
            raise ValueError("Surplus config has an invalid endpoint, token, or model")
        return "https://api.surplusintelligence.ai/v1/chat/completions", key.strip(), model.strip()
    key = os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return "https://api.deepseek.com/chat/completions", key, os.environ.get("DEEPSEEK_MODEL", "deepseek-flash")
    raise ValueError("Surplus config or DEEPSEEK_API_KEY is required")


def deepseek_json(system: str, user: str) -> dict:
    endpoint, key, model = provider_settings()
    body = json.dumps({"model": model,
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                       "response_format": {"type": "json_object"}, "max_tokens": 1400}).encode()
    request = urllib.request.Request(endpoint, body,
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=75) as response:
            data = json.load(response)
        choice = data["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError("AI response was incomplete")
        content = choice["message"]["content"]
        if not content or not content.strip():
            raise ValueError("AI returned an empty response")
        return json.loads(content)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"AI provider returned HTTP {exc.code}") from None
    except (KeyError, IndexError, json.JSONDecodeError, OSError) as exc:
        raise ValueError("AI provider request or response failed") from exc
