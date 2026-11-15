"""DeepSeek fit checks with exact evidence and conservative output validation."""

import json
import os
import re
import urllib.request


SYSTEM = ("Return one JSON object only. Judge essential job requirements against the supplied CV. "
          "Never infer experience, work authorization, degrees, or skills absent from the CV. "
          "Use exact short substrings from both documents as evidence. "
          "Schema: {\"eligible\": boolean, \"must_have_evidence\": "
          "[{\"requirement\": string, \"cv_quote\": string}], "
          "\"missing_requirements\": [string], \"short_answers\": {}, \"reason\": string}. "
          "Set eligible=false if a must-have is missing or unclear. Leave short_answers empty at this stage.")
SENSITIVE_SKILLS = ("go", "golang", "kubernetes", "pytorch", "tensorflow", "machine learning", "mlops", "aws", "azure")


def _word_in(text: str, term: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I) is not None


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
    for question, answer in answers.items():
        if not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError("invalid AI answer")
        for skill in SENSITIVE_SKILLS:
            if _word_in(answer, skill) and not _word_in(cv_facts, skill):
                raise ValueError("AI answer claims a skill absent from CV")
        if re.search(r"\b\d+\s*(?:\+\s*)?years?\b", answer, re.I) and not re.search(r"\b\d+\s*(?:\+\s*)?years?\b", cv_facts, re.I):
            raise ValueError("AI answer claims unverified experience duration")
    return result


def assess(job_text: str, cv_facts: str, request_json) -> dict:
    if not job_text.strip() or not cv_facts.strip():
        raise ValueError("job and CV text are required")
    response = request_json(SYSTEM, "Job posting:\n" + job_text[:20000] + "\n\nCV facts:\n" + cv_facts[:12000])
    return _validate(response, job_text, cv_facts)


def draft_answer(question: str, job_text: str, cv_facts: str, request_json) -> str:
    system = ("Return one JSON object with keys answer (a concise natural first-person answer) and cv_quotes "
              "(one or two exact substrings from the CV used as factual support). Include at least one quote "
              "verbatim in the answer. Do not add facts, skills, years, seniority, or achievements absent from the CV. "
              "If the question cannot be answered from the CV and posting, return an empty answer and quotes.")
    response = request_json(system, "Question: " + question + "\nJob:\n" + job_text[:12000] + "\nCV:\n" + cv_facts[:12000])
    if not isinstance(response, dict) or not isinstance(response.get("answer"), str) or not isinstance(response.get("cv_quotes"), list):
        raise ValueError("invalid AI answer response")
    answer = response["answer"].strip()
    quotes = response["cv_quotes"]
    if not answer or len(answer) > 1000 or not quotes or len(quotes) > 2:
        raise ValueError("AI could not ground the answer")
    for quote in quotes:
        if not isinstance(quote, str) or len(quote.strip()) < 8 or quote.lower() not in cv_facts.lower() or quote.lower() not in answer.lower():
            raise ValueError("AI answer evidence is absent")
    for skill in SENSITIVE_SKILLS:
        if _word_in(answer, skill) and not _word_in(cv_facts, skill):
            raise ValueError("AI answer claims a skill absent from CV")
    if re.search(r"\b\d+\s*(?:\+\s*)?years?\b", answer, re.I) and not re.search(r"\b\d+\s*(?:\+\s*)?years?\b", cv_facts, re.I):
        raise ValueError("AI answer claims unverified experience duration")
    if re.search(r"\b(?:led|managed|supervised)\s+(?:a\s+)?team\b", answer, re.I) and not re.search(r"\b(?:led|managed|supervised)\s+(?:a\s+)?team\b", cv_facts, re.I):
        raise ValueError("AI answer claims unverified leadership")
    if re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", answer):
        raise ValueError("AI answer contains contact details")
    return answer


def deepseek_json(system: str, user: str) -> dict:
    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise ValueError("DEEPSEEK_API_KEY is not configured")
    body = json.dumps({"model": os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"),
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                       "response_format": {"type": "json_object"}, "max_tokens": 1400}).encode()
    request = urllib.request.Request("https://api.deepseek.com/chat/completions", body,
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
    except (KeyError, IndexError, json.JSONDecodeError, OSError) as exc:
        raise ValueError("DeepSeek request or response failed") from exc
